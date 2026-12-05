import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "comed_bridge_extension"


class ComedExtensionTests(unittest.TestCase):
    def test_extension_is_only_a_courier(self):
        """12 Kasım 2026: ekran doldurma kodu eklentiden çıkarıldı. Eklenti
        yalnız sunucunun planladığı API çağrılarını doktorun açık COMED
        oturumunda yürütür; nasıl doldurduğumuz eklentiden okunamaz."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")
        self.assertIn("async function runApiTransfer", source)
        self.assertIn("comedCall(call.path, call.body)", source)
        for removed in (
            "function setValue", "async function fillFormDraft", "fillOrders",
            "fillDrugRequests", "fillStudyRequests", "fillServiceRequests",
            "scoreDrugOption", "postTransfer", "clearLastOneNotesDraft",
            "onenotes-comed-native-command-v1", "executeNativePosts", "fillSpeed",
        ):
            with self.subTest(removed=removed):
                self.assertNotIn(removed, source)
        # 1430: COMED oturum kaydından doktor okuma (2 Aralık 2026).
        # 1500: balon günlüğünün doktora özel tutulması (5 Aralık 2026).
        self.assertLess(source.count("\n"), 1500)

    def test_comed_doctor_is_checked_everywhere(self):
        """2 Aralık 2026: COMED'de başka doktor açıkken liste görünmez, kart açılmaz."""
        content = (EXTENSION / "content.js").read_text(encoding="utf-8")
        self.assertIn('sessionStorage.getItem("auth-personnel")', content)
        self.assertIn("else syncComedPersonnel();", content)
        background = (EXTENSION / "background.js").read_text(encoding="utf-8")
        self.assertIn("await assertComedOwner(target.hostname, tab?.id);", background)
        panel = (EXTENSION / "sidepanel.js").read_text(encoding="utf-8")
        self.assertIn("const host = page.host || page.comedHost;", panel)
        self.assertIn('id="gate-logout"', panel)

    def test_bridge_reads_identity_from_the_api_not_the_screen(self):
        """Kimlik COMED API'sinden okunur; panel açıp sayfadaki ilk "x"e basmak
        şikâyet Başlangıç Tarihi'ni siliyordu (12 Kasım 2026)."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        self.assertIn("async function ensurePatientIdentityPanel", source)
        self.assertIn("await ensurePatientIdentityPanel();", source)
        self.assertIn("readIdentityFromApi(visitId)", source)
        self.assertNotIn('[data-test="co-button-icon-patient-profile"]', source)
        self.assertNotIn('[data-test="co-button-icon-close"]', source)
        # Yeni kartta yeniden denenebilmeli.
        self.assertIn("identityPanelTried = false;", source)
        # Gizli dugum taramasi da korunur.
        self.assertIn("function deepTextOf", source)
        self.assertIn("deepTextOf(doc?.body)", source)
        # Ayristirici artik bir belge aliyor: ayni etiketli okuma
        # gorunmez cerceve icin de kullaniliyor.
        self.assertIn("function parsePatientIdentity(doc = document)", source)

    def test_patient_name_strips_comed_header_metadata(self):
        """COMED basligi isme cinsiyet/yas/dogum/hasta no yapistiriyor; ad temiz kalmali."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        self.assertIn("function cleanPatientName", source)
        self.assertIn("cleanPatientName(headerText.match", source)
        # Ham 80 karakter kesme yontemi geri gelmemeli.
        self.assertNotIn("headerText.match(/^([^|\\n]{3,80})/)?.[1]?.trim()", source)

    def test_worklist_date_range_uses_the_real_comed_picker(self):
        """Tarih kutusu disabled bir input; takvimi yalnizca ikon dugmesi acar.

        Canli COMED test ortaminda dogrulanan yapi:
          div[data-test=co-date-time-picker]
            button[data-test=co-button-icon-calendar]  <- tetikleyici
            input (disabled, "07.10.2026 - 07.10.2026")
        """
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        self.assertIn('[data-test="co-date-time-picker"]', source)
        self.assertIn('[data-test="co-button-icon-calendar"]', source)
        self.assertIn('textOf(element) === "3 Ay"', source)
        # Basari dogrulanmadan bayrak set edilmemeli; aksi halde tek bir erken
        # deneme ozelligi kalici olarak devre disi birakir.
        self.assertIn("if (rangeIsWide(picker.querySelector(\"input\"))) {", source)
        self.assertIn("function rangeIsWide", source)
        self.assertNotIn("dateRangeApplied = true;\n    try {", source)

    def test_single_bubble_shows_progress_without_opening_the_log(self):
        """TEK balon: hem hover'da hem islem sirasinda yana acilip adimi gosterir."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        self.assertIn("function renderBridgeCaption", source)
        self.assertIn("renderBridgeCaption(box, text, state)", source)
        # Durum metni balonun kendi etiketine yazilir; ayri bir serit yok.
        self.assertIn("data-onenotes-caption-text", source)
        self.assertNotIn("data-onenotes-log-caption", source)
        self.assertIn('orb.dataset.live = panelOpen ? "0" : "1";', source)
        self.assertIn('[data-onenotes-log-orb][data-live="1"]', source)
        # Son adim doktorun imzasidir; balon kendiliginden kapanmamali.
        self.assertIn("Lütfen kontrol edip Kaydet ve İmzala", source)
        self.assertIn("if (!isFinal) {", source)
        # Gunluk acikken balon kucuk kalir.
        self.assertIn('if (open) orb.dataset.live = "0";', source)

    def test_bubble_grows_sideways_to_fit_its_text(self):
        """Balon sabit genislik yerine icerigi kadar yana acilir."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        self.assertIn("width:max-content", source)
        # Sabit 196px genislik metni kesiyordu.
        self.assertNotIn("{width:196px;border-radius:28px}", source)
        self.assertIn("text-overflow:ellipsis", source)

    def test_caption_context_never_shows_toolbar_text_as_patient_name(self):
        """Is listesi sayfasinda sayfa basi arac cubugudur, hasta adi degil."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        # Hasta adi yalnizca kart sayfasinda ve temizleyiciden gecerek okunur.
        self.assertIn("const patientName = match\n      ? cleanPatientName(", source)
        # Uzun baglam metni tek satirda kalacak sekilde kirpilir.
        self.assertIn("context.length > 54", source)

    def test_empty_worklist_never_replaces_stored_patients(self):
        """Boş ayrıştırma sayfa yüklenmemiş demektir; kayıtlı liste silinmemeli."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        self.assertIn("replace: items.length > 0", source)
        self.assertNotIn("JSON.stringify({items, replace: true})", source)

    def test_operation_log_is_a_floating_chat_bubble(self):
        source = (EXTENSION / "content.js").read_text(encoding="utf-8")

        self.assertIn("data-onenotes-log-orb", source)
        # Balon kenara yapışık değil; sohbet görüşmesi gibi ekrandan ayrık durur.
        self.assertIn('right: "20px"', source)
        self.assertIn("border-radius:28px", source)
        self.assertIn("@keyframes onenotes-orb-in", source)
        self.assertIn("@keyframes onenotes-pulse", source)
        self.assertIn('data-onenotes-busy="1"', source)
        self.assertIn('[data-onenotes-log-orb]:hover', source)
        # 25 Kasım 2026: balon her yöne sürüklenir, bırakınca sağ ya da sol kenara
        # yapışır; konum bütün sekmelerde ortak (content_ui.js, bubblePos).
        ui = (EXTENSION / "content_ui.js").read_text(encoding="utf-8")
        self.assertIn("function draggable(box, handle)", ui)
        self.assertIn('side: centerX < innerWidth / 2 ? "left" : "right"', ui)
        self.assertIn('const BUBBLE_POS_KEY = "bubblePos";', ui)
        self.assertIn('#onenotes-comed-bridge[data-side="left"]', source)
        self.assertIn("onenotes_comed_bridge_log_v1", source)
        self.assertIn("İşlem günlüğü", source)
        self.assertIn("data-onenotes-log-panel", source)
        self.assertNotIn("data-onenotes-log-drag", source)
        self.assertIn("data-onenotes-log-panel-count", source)
        self.assertIn("Kontrol gerekli", source)
        self.assertIn("bridgeContext()", source)
        self.assertIn("new MutationObserver(schedulePatientIdentitySync)", source)
        self.assertIn("patient-clinical-card(?:", source)
        # API raporu kalem kalem balona yazılır.
        self.assertIn("function logApiReport(report)", source)
        self.assertIn('"atlandı": "doktora bırakıldı"', source)
        # Doktor Kaydet'e basınca aktarım "tamamlandı" olur; eklenti kendisi basmaz.
        self.assertIn("function isMainClinicalSaveButton", source)
        self.assertIn("sessionStorage.setItem(ACTIVE_TRANSFER_KEY, String(transfer.id));", source)
        self.assertIn("if (!activeTransferId || !isMainClinicalSaveButton(button)) return;", source)
        self.assertNotIn('textOf(button) === "Kaydet ve İmzala"', source)
        self.assertNotIn('textOf(button) === "Kaydet" && button.click', source)

    def test_page_tracer_executes_only_allowlisted_unsigned_calls(self):
        """v4: page_trace sunucunun hazırladığı COMED çağrılarını yürütür.

        Eski şablon-oynatıcı (v2.8.2) kaldırılmıştı; yeni yürütücü yalnız
        adı yazılı kayıt uçlarına ve okuma kalıplarına izin verir, imza/silme
        uçlarını reddeder ve belge kaydında autoSign'ı false'a zorlar.
        """
        source = (EXTENSION / "page_trace.js").read_text(encoding="utf-8")
        self.assertIn('"x-authentication-token"', source)
        for removed in ("NATIVE_ENDPOINTS", "executeNativePosts", "onenotes-comed-native-command-v1"):
            self.assertNotIn(removed, source)
        self.assertIn("const WRITE_ENDPOINTS = new Set([", source)
        self.assertIn("FORBIDDEN_ENDPOINT = /sign|delete|remove|stop|cancel|revert|reject|approve/i", source)
        self.assertIn("item.autoSign = false", source)
        self.assertIn("isOwner()", source)
        self.assertNotIn("signDocumentProcess", source)
        self.assertNotIn("saveAndSign", source)
        self.assertIn("onenotes-comed-suppress-reload-prompt-once", source)
        self.assertIn('window.addEventListener("beforeunload"', source)
        self.assertIn("event.stopImmediatePropagation()", source)
        self.assertIn('data-onenotes-comed-trace-v4', source)
        self.assertNotIn('window.__onenotesComedTraceInstalled', source)
        self.assertNotIn('window.__onenotesComedTraceEvents', source)
        # Oturum başlıkları sayfa kapanışının dışına çıkmaz.
        self.assertNotIn("postMessage({source: EXEC_RESULT_SOURCE, id: message.id, headers", source)

    def test_manifest_declares_current_version(self):
        """Eklenti sürümü uygulama sürümüyle aynı kalmalı (elle senkron tutma)."""
        manifest = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
        app_version = re.search(
            r'APP_VERSION\s*=\s*os\.getenv\(\s*"APP_VERSION"\s*,\s*"v([\d.]+)"',
            (ROOT / "config.py").read_text(encoding="utf-8"),
        )
        self.assertIsNotNone(app_version, "config.py içinde APP_VERSION bulunamadı")
        self.assertEqual(manifest["version"], app_version.group(1))
        self.assertIn("tabs", manifest["permissions"])
        scripts = [item for item in manifest["content_scripts"]
                   if "doctor_bridge.js" in item.get("js", [])]
        self.assertEqual(len(scripts), 1)

    def test_doctor_panel_reuses_comed_tab_and_resumes_after_login(self):
        background = (EXTENSION / "background.js").read_text(encoding="utf-8")
        doctor_bridge = (EXTENSION / "doctor_bridge.js").read_text(encoding="utf-8")
        doctor_panel = (ROOT / "static" / "doctor.js").read_text(encoding="utf-8")

        self.assertIn("chrome.tabs.query({})", background)
        self.assertIn("chrome.tabs.update(tab.id", background)
        self.assertIn("chrome.tabs.onUpdated.addListener", background)
        self.assertIn("pendingComedNavigation", background)
        self.assertIn("isComedAuthUrl(tab.url)", background)
        self.assertIn("onenotes-open-comed", doctor_bridge)
        self.assertIn("onenotes-doctor-comed-open-v1", doctor_panel)
        self.assertIn("openComedWithBridge", doctor_panel)
        self.assertNotIn("const opened=window.open(selectedPatient.clinical_card_url", doctor_panel)

    def test_side_panel_has_no_draft_cleanup(self):
        """Taslak temizleme COMED'den kayıt siliyordu; eklentide artık yok."""
        panel = (EXTENSION / "sidepanel.html").read_text(encoding="utf-8")
        panel_script = (EXTENSION / "sidepanel.js").read_text(encoding="utf-8")
        self.assertNotIn('id="clear-draft"', panel)
        self.assertNotIn("onenotes-clear-last-transfer", panel_script)

class HospitalComedLockTests(unittest.TestCase):
    def test_extension_reports_the_comed_host_and_stops_on_a_foreign_comed(self):
        background = (EXTENSION / "background.js").read_text(encoding="utf-8")
        content = (EXTENSION / "content.js").read_text(encoding="utf-8")
        # Ana makine sekmenin adresinden alınır, içerik betiğinin sözünden değil.
        self.assertIn('"X-OneNotes-Comed-Host": senderUrl.hostname', background)
        self.assertIn('request("/api/v1/mobile/comed/bridge/config")', content)
        self.assertIn("if (!await comedHostAllowed()) return;", content)

if __name__ == "__main__":
    unittest.main()
