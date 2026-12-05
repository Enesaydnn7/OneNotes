(() => {
  // Arka plan, canlı kopya yoksa bu betiği açık sekmeye yeniden enjekte eder.
  // Eklenti yenilenince Chrome eski ve yeni kopyayı AYNI ortamda çalıştırıyor:
  // "zaten yüklendim" bayrağı yeni kopyayı engelliyor, eski kopya ise durmuş
  // oluyordu ve hiçbir kopya aktarım yoklamıyordu. Artık her kopya kendi
  // jetonunu yazar; en son gelen çalışır, eskiler bunu görünce kendini durdurur.
  const INSTANCE_TOKEN = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  // Jeton sayfaya yazılır: yenilenen eklentinin kopyası ayrı JS dünyasında çalışır.
  document.documentElement.dataset.onenotesBridge = INSTANCE_TOKEN;
  const isCurrentInstance = () => document.documentElement.dataset.onenotesBridge === INSTANCE_TOKEN;
  const HEARTBEAT_ATTR = "data-onenotes-content-beat";
  // Some COMED cards are opened before a clinical-card id is assigned. Both
  // /patient-clinical-card/ and /patient-clinical-card/<id>/ are valid cards.
  const CARD_RE = /\/hasta-tibbi-karti\/(\d+)\/patient-clinical-card(?:\/(\d+))?\/?/;
  const WORKLIST_RE = /\/medical(?:\/hasta-tibbi-karti)?\/?$/;
  const SELECTED_PATIENT_KEY = "onenotes-comed-selected-patient";
  const ACTIVE_TRANSFER_KEY = "onenotes-comed-active-transfer";
  const SUPPRESS_RELOAD_PROMPT_KEY = "onenotes-comed-suppress-reload-prompt-once";
  const TRACE_SOURCE = "onenotes-comed-trace-v4";
  // Bu sayfanın site kaydı (Yönetim Merkezi > Eklenti ayarları; arka plan
  // sunucudan alıp depoya yazar). API ana makinesi sayfaya yazılır: page_trace.js
  // COMED çağrılarını oraya yapar. Kayıt yoksa ya da kapatıldıysa köprü çalışmaz.
  const COMED_SITES_KEY = "comedSites";
  const API_HOST_ATTR = "data-onenotes-comed-api";
  let comedApiHost = "";

  let activeTransferId = Number(sessionStorage.getItem(ACTIVE_TRANSFER_KEY) || 0) || null;
  let busy = false;
  let routeBusy = false;
  let lastPath = "";
  let lastWorklistSyncAt = 0;
  let lastCardSyncAt = 0;
  let lastIdentityFingerprint = "";
  let dateRangeApplied = false;
  let dateRangeTries = 0;
  let captionTimer = null;
  let identityPanelTried = false;
  let identitySyncTimer = null;
  let openingVisitId = null;
  // COMED istek kaydedici ("kara kutu") VARSAYILAN KAPALI: doktorun COMED'de
  // baktığı her şeyi sunucuya yazıyordu. Yalnız sorun ararken eklenti
  // penceresinden elle açılır. Aktarımın kendisi buna ihtiyaç duymaz.
  let traceEnabled = false;
  let traceFlushTimer = null;
  const traceQueue = [];

  function request(path, options = {}) {
    return new Promise((resolve, reject) => {
      // Bu sekmede COMED'de oturum açan doktor (sekmeye özgü): aynı Chrome'da iki
      // COMED sekmesinde iki doktor açıksa sunucuya doğru doktor bildirilsin.
      chrome.runtime.sendMessage({type: "onenotes-request", path, options, comedUser: comedUserId || ""}, (response) => {
        if (chrome.runtime.lastError) return reject(chrome.runtime.lastError);
        if (!response?.ok) return reject(new Error(response?.error || "Köprü isteği başarısız"));
        resolve(response.data);
      });
    });
  }

  function scheduleTraceFlush(delay = 900) {
    if (traceFlushTimer) return;
    traceFlushTimer = setTimeout(flushTraceQueue, delay);
  }

  async function flushTraceQueue() {
    traceFlushTimer = null;
    // İstek kaydı yalnız test COMED'inde: gerçek hastanenin hasta verisi tarayıcıdan çıkmaz.
    if (!traceEnabled || !traceQueue.length || !/^goztepetest\./.test(location.hostname)) return;
    const events = traceQueue.splice(0, 25);
    try {
      await request("/api/v1/mobile/comed/request-log", {
        method: "POST", body: JSON.stringify({events}),
      });
    } catch (error) {
      try {
        chrome.runtime.sendMessage({type: "onenotes-dev-log", text: `iz gönderilemedi (${events.length}): ${error?.message || error}`},
          () => void chrome.runtime.lastError);
      } catch (_) {
        // Arka plan yoksa sessiz geç.
      }
      traceQueue.unshift(...events);
      if (traceQueue.length > 250) traceQueue.splice(0, traceQueue.length - 250);
      scheduleTraceFlush(10000);
      return;
    }
    if (traceQueue.length) scheduleTraceFlush(300);
  }

  function validTraceEvent(value) {
    if (!value || typeof value !== "object") return false;
    try {
      const url = new URL(value.url);
      return url.protocol === "https:"
        && [location.hostname, comedApiHost].includes(url.hostname)
        && /^(GET|POST|PUT|PATCH|DELETE)$/i.test(value.method || "GET");
    } catch (_) {
      return false;
    }
  }

  // Balondaki işlem günlüğünün sahibi: eklentideki OneNotes hesabı (bkz. bridgeLogs).
  let onenotesUser = "";
  chrome.storage.local.get(["traceEnabled", "token", "username"], (value) => {
    traceEnabled = value.traceEnabled === true;
    onenotesUser = value.token ? String(value.username || "") : "";
    refreshBridgeLogs();
  });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local") return;
    if (changes.token || changes.username) {
      chrome.storage.local.get(["token", "username"], (value) => {
        const next = value.token ? String(value.username || "") : "";
        // Çıkış ya da başka hesap: önceki doktorun hasta bilgisi bu sekmede kalmaz.
        if (next !== onenotesUser) clearPrivateTabState();
        onenotesUser = next;
        refreshBridgeLogs();
      });
    }
    if (!changes.traceEnabled) return;
    traceEnabled = changes.traceEnabled.newValue === true;
    if (traceEnabled && traceQueue.length) scheduleTraceFlush(100);
  });

  /* COMED'de bu sekmede oturum açmış doktorun personel numarası. COMED iş
     listesini yüklerken kendi isteğinde gönderir (getPhysicianTasks.assignedTo).
     Arka plan her OneNotes isteğine ekler; sunucu eklentideki hesapla COMED'deki
     doktor aynı mı diye bakar. 24 Kasım 2026: eklentide Gürkan Bey, COMED'de
     Enes Aydın açıkken iş listesi yanlış hesaba eşitlendi. COMED giriş
     ekranına dönülünce numara silinir (bkz. monitorTick). */
  const COMED_USERS_KEY = "comedSessionUsers";
  const PHYSICIAN_TASKS_RE = /\/api\/json\/medical\/task\/getPhysicianTasks\/?$/i;
  const COMED_AUTH_RE = /\/auth\/?$/i;

  const VISITS_RE = /\/api\/json\/shared\/visit\/getVisits\/?$/i;
  // Bu sekmede COMED'e girilmiş görüldü mü? (COMED oturumu sekmeye özel: yeni
  // sekmenin giriş ekranı, başka sekmede açık oturumu kapatmış sayılmamalı.)
  const COMED_SEEN_KEY = "onenotes-comed-user-seen";
  // Sayfa yenilendiyse (ör. doğrudan hasta kartı) bu sekmenin doktoru bilinir.
  let comedUserId = (() => {
    try { return sessionStorage.getItem(COMED_SEEN_KEY) || ""; } catch (_) { return ""; }
  })();
  let identitySentFor = "";

  function noteComedUser(traced) {
    try {
      if (!traced?.url) return;
      const path = new URL(traced.url).pathname;
      if (PHYSICIAN_TASKS_RE.test(path)) {
        // COMED'in oturum kaydı okunabiliyorsa doktor odur (bkz. syncComedPersonnel).
        const id = String(traced.request_body?.assignedTo ?? "").replace(/\D/g, "");
        if (id && !comedPersonnel().id) storeComedUser(id);
        return;
      }
      // Hasta kartı açılırken COMED ziyaretin doktorunu adıyla getirir. Doktor
      // oturumdaki personelse adı (ve e-postası) budur: OneNotes'taki ad
      // COMED'den gelsin, Microsoft girişine de e-posta ipucu olsun.
      if (VISITS_RE.test(path) && comedUserId) {
        const rows = [].concat(traced.response_body?.data || []);
        const doctor = rows.map((row) => row?.doctor).find((item) => String(item?.id ?? "") === comedUserId);
        if (doctor) noteComedIdentity(doctor);
      }
    } catch (_) {
      // COMED isteğinin biçimi değişirse numara okunmaz; sunucu köprüyü durdurur.
    }
  }

  function noteComedIdentity(doctor) {
    const name = String(doctor.fullName || [doctor.name, doctor.surname].filter(Boolean).join(" "))
      .replace(/\s+/g, " ").trim().slice(0, 120);
    const email = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(doctor.email || "")) ? String(doctor.email).toLowerCase() : "";
    if (!name && !email) return;
    try {
      chrome.storage.local.get([COMED_USERS_KEY], (value) => {
        if (chrome.runtime.lastError) return;
        const users = {...(value?.[COMED_USERS_KEY] || {})};
        const mine = users[location.hostname];
        if (!mine || mine.id !== comedUserId || (mine.name === name && mine.email === email)) return;
        users[location.hostname] = {...mine, name, email};
        chrome.storage.local.set({[COMED_USERS_KEY]: users});
      });
    } catch (_) {
      return;
    }
    // Sunucu adı yalnız bu COMED oturumunun doktoruna bağlı hesaba yazar.
    const key = `${comedUserId}|${name}`;
    if (!name || identitySentFor === key) return;
    identitySentFor = key;
    request("/api/v1/mobile/comed/bridge/identity", {method: "POST", body: JSON.stringify({name})})
      .catch(() => { identitySentFor = ""; });
  }

  /* 2 Aralık 2026: doktor yalnız iş listesi isteğinden okunuyordu; COMED'e başka
     doktorla girilip istek eklenti hazır olmadan geçince yan panel "okunuyor"da
     kalıyor, eşleşmeme uyarısı çıkmıyordu. COMED oturumdaki personeli kendi
     sessionStorage'ında tutar (auth-personnel.id = assignedTo); yalnız numara ve
     ad okunur, ad yalnız yan panelde gösterilir. */
  let personnelSeen = "";
  function comedPersonnel() {
    try {
      const v = JSON.parse(sessionStorage.getItem("auth-personnel") || "null");
      return {id: String(v?.id ?? "").replace(/\D/g, "").slice(0, 20),
        name: String(v?.nameSurname || [v?.name, v?.surname].filter(Boolean).join(" ")).replace(/\s+/g, " ").trim().slice(0, 120)};
    } catch (_) { return {id: "", name: ""}; }
  }
  function syncComedPersonnel() {
    const {id, name} = comedPersonnel();
    if (!id || (id === comedUserId && personnelSeen === `${id}|${name}`)) return;
    // Bu sekmede COMED'e başka doktor girdi: öncekinin günlüğü ve seçili hastası silinir.
    if (comedUserId && id !== comedUserId) clearPrivateTabState();
    personnelSeen = `${id}|${name}`;
    storeComedUser(id, "", name);
  }

  // clearOnlyId: giriş ekranında yalnız BU sekmenin gördüğü doktor silinir;
  // aynı sitede başka sekmede açık başka doktorun kaydı silinmez.
  function storeComedUser(id, clearOnlyId = "", comedName = "") {
    comedUserId = id;
    try {
      if (id) sessionStorage.setItem(COMED_SEEN_KEY, id);
      chrome.storage.local.get([COMED_USERS_KEY], (value) => {
        if (chrome.runtime.lastError) return;
        const users = {...(value?.[COMED_USERS_KEY] || {})};
        const mine = users[location.hostname];
        if ((mine?.id || "") === id && (!comedName || mine.comedName === comedName)) return;
        if (id && mine?.id === id) users[location.hostname] = {...mine, comedName};
        else if (id) users[location.hostname] = {id, at: Date.now(), ...(comedName ? {comedName} : {})};
        else if (clearOnlyId && users[location.hostname]?.id === clearOnlyId) delete users[location.hostname];
        else return;
        chrome.storage.local.set({[COMED_USERS_KEY]: users});
        // Doktor değişti: sunucuya hemen yeniden sorulsun.
        hostCheck.checkedAt = 0;
      });
    } catch (_) {
      // Eklenti yenilendiyse bu kopya sahipsizdir.
    }
  }

  /* COMED giriş ekranı. Bu sekmede daha önce oturum açık görüldüyse doktor
     COMED'den çıktı: eklenti de çıkar (yan panelde kayıt sürüyorsa kayıt
     bitince). Yeni açılmış bir sekmenin giriş ekranı çıkış sayılmaz. */
  function comedAuthScreen() {
    let seen = "";
    try { seen = sessionStorage.getItem(COMED_SEEN_KEY) || ""; } catch (_) { seen = ""; }
    storeComedUser("", seen);
    if (!seen) return;
    clearPrivateTabState();
    try { sessionStorage.removeItem(COMED_SEEN_KEY); } catch (_) { /* yoksay */ }
    try {
      chrome.runtime.sendMessage({type: "onenotes-comed-logout"}, () => void chrome.runtime.lastError);
    } catch (_) {
      // Arka plan yoksa sessiz geç.
    }
  }

  window.addEventListener("message", (event) => {
    if (event.source !== window || event.origin !== location.origin) return;
    if (event.data?.source === TRACE_SOURCE) noteComedUser(event.data.event);
    if (event.data?.source === TRACE_SOURCE && traceEnabled && validTraceEvent(event.data.event)) {
      traceQueue.push(event.data.event);
      if (traceQueue.length > 250) traceQueue.shift();
      scheduleTraceFlush();
      return;
    }
  });

  const BRIDGE_LOG_KEY = "onenotes_comed_bridge_log_v1";

  /* İşlem günlüğü hasta adı taşır (5 Aralık). Her satır sahibini (bu sekmedeki COMED
     doktoru + eklentideki OneNotes hesabı) ve zamanını taşır; balon yalnız şu anki
     doktorun son 12 saatteki satırlarını gösterir. Sahibi bilinmeyen (eski sürüm) ya da
     başkasına ait satırlar silinir. COMED/OneNotes çıkışında ve doktor değişince günlük
     tümden temizlenir (clearPrivateTabState). */
  const BRIDGE_LOG_MAX_AGE_MS = 12 * 60 * 60 * 1000;

  function bridgeLogOwner() {
    const comed = comedUserId || comedPersonnel().id;
    return comed && onenotesUser ? `${comed}|${onenotesUser}` : "";
  }

  function bridgeLogs() {
    const owner = bridgeLogOwner();
    if (!owner) return [];
    let all = [];
    try { all = JSON.parse(sessionStorage.getItem(BRIDGE_LOG_KEY) || "[]"); } catch (_) { all = []; }
    if (!Array.isArray(all)) all = [];
    const since = Date.now() - BRIDGE_LOG_MAX_AGE_MS;
    const mine = all.filter((entry) => entry && entry.owner === owner && Number(entry.at) > since);
    if (mine.length !== all.length) saveBridgeLogs(mine);
    return mine;
  }

  function saveBridgeLogs(logs) {
    // Sahip henüz bilinmiyorsa (sayfa yeni açıldı, hesap okunuyor) yazılmaz, silinmez de.
    const owner = bridgeLogOwner();
    if (!owner) return;
    const now = Date.now();
    const kept = logs.map((entry) => ({...entry, owner, at: entry.at || now})).slice(-120);
    try {
      if (kept.length) sessionStorage.setItem(BRIDGE_LOG_KEY, JSON.stringify(kept));
      else sessionStorage.removeItem(BRIDGE_LOG_KEY);
    } catch (_) { /* yoksay */ }
  }

  function clearPrivateTabState() {
    try {
      sessionStorage.removeItem(BRIDGE_LOG_KEY);
      sessionStorage.removeItem(SELECTED_PATIENT_KEY);
    } catch (_) { /* yoksay */ }
    refreshBridgeLogs();
  }

  // Açık balonun sayacı ve listesi günlükle aynı kalsın (temizlenince boşalır).
  function refreshBridgeLogs() {
    const box = document.getElementById("onenotes-comed-bridge");
    if (!box) return;
    const last = bridgeLogs().at(-1);
    renderBridgeStatus(last ? last.text : "hazır", last ? last.state : "idle");
  }

  function bridgeContext() {
    const body = textOf(document.body).slice(0, 2200);
    const match = location.pathname.match(CARD_RE);
    const patientNo = body.match(/Hasta\s*No[:\s]*(\d+)/i)?.[1] || "";
    const protocol = body.match(/\bV-(\d+)\b/)?.[0] || (match ? `V-${match[1]}` : "");
    // Hasta adi YALNIZCA hasta kartinda okunur. Is listesi sayfasinda sayfa
    // govdesinin basi arac cubugudur ("Is Listesi Havuz Is Listesi Randevular
    // ...") ve bu metin hasta adi sanilip seride basiliyordu.
    const patientName = match
      ? cleanPatientName(
        body.match(/^(.{3,80}?)(?=\s+(?:K|E|\d{1,3}\s*y|Hasta\s*No|V-))/i)?.[1],
      )
      : "";
    return [patientName, patientNo && `Hasta ${patientNo}`, protocol]
      .filter(Boolean).join(" · ");
  }

  function ensureBridgeBox() {
    let box = document.getElementById("onenotes-comed-bridge");
    if (box) return box;
    box = document.createElement("div");
    box.id = "onenotes-comed-bridge";
    // Konum (sağ/sol, yükseklik) ve sürükleme content_ui.js'te; bütün sekmelerde ortak.
    Object.assign(box.style, {
      position: "fixed", right: "20px", top: `${Math.round(innerHeight * .56)}px`,
      zIndex: "2147483647", color: "#fff", font: "600 12px system-ui",
      pointerEvents: "none",
    });
    box.innerHTML = `<style data-onenotes-log-style>
      #onenotes-comed-bridge *{box-sizing:border-box}
      @keyframes onenotes-orb-in{from{opacity:0;transform:translateY(10px) scale(.86)}to{opacity:1;transform:none}}
      @keyframes onenotes-pulse{0%{box-shadow:0 10px 30px #0d0d0d55,0 0 0 0 #c2f26f55}70%{box-shadow:0 10px 30px #0d0d0d55,0 0 0 15px #c2f26f00}100%{box-shadow:0 10px 30px #0d0d0d55,0 0 0 0 #c2f26f00}}
      #onenotes-comed-bridge [data-onenotes-log-shell]{pointer-events:auto;position:relative;display:flex;align-items:center;justify-content:flex-end}
      #onenotes-comed-bridge [data-onenotes-log-orb]{position:relative;height:56px;width:56px;padding:0;border:0;border-radius:28px;background:linear-gradient(135deg,#2b2b29,#0d0d0d);color:#fff;display:flex;align-items:center;overflow:hidden;cursor:grab;box-shadow:0 10px 30px #0d0d0d55;transition:width .26s cubic-bezier(.22,1,.36,1),border-radius .26s ease,background .2s ease,transform .18s ease;touch-action:none;animation:onenotes-orb-in .32s cubic-bezier(.22,1,.36,1)}
      #onenotes-comed-bridge [data-onenotes-log-orb]:active{cursor:grabbing;transform:scale(.96)}
      #onenotes-comed-bridge [data-onenotes-log-orb][data-onenotes-busy="1"]{animation:onenotes-pulse 1.8s ease-out infinite}
      /* TEK balon: hem fare uzerine gelince hem islem sirasinda ayni balon yana
         acilir ve o anki adimi gosterir. Ayri bir durum seridi yok. */
      #onenotes-comed-bridge [data-onenotes-log-orb]:hover,
      #onenotes-comed-bridge [data-onenotes-log-orb]:focus-visible,
      #onenotes-comed-bridge [data-onenotes-log-orb][data-live="1"]{width:max-content;max-width:min(360px,calc(100vw - 60px));border-radius:28px}
      #onenotes-comed-bridge [data-onenotes-log-orb][aria-expanded="true"]{width:56px;max-width:56px}
      #onenotes-comed-bridge [data-onenotes-log-mark]{width:56px;min-width:56px;height:56px;display:grid;place-items:center;font:800 20px system-ui;letter-spacing:.5px}
      #onenotes-comed-bridge [data-onenotes-log-label]{display:flex;flex-direction:column;align-items:flex-start;padding-right:18px;min-width:0;white-space:nowrap;opacity:0;transform:translateX(-10px);transition:opacity .2s ease .04s,transform .26s cubic-bezier(.22,1,.36,1) .04s}
      #onenotes-comed-bridge [data-onenotes-log-label] b{max-width:290px;overflow:hidden;text-overflow:ellipsis;font:800 13px system-ui;line-height:1.2}
      #onenotes-comed-bridge [data-onenotes-log-label] i{max-width:290px;overflow:hidden;text-overflow:ellipsis;font:600 11px system-ui;font-style:normal;opacity:.82;line-height:1.3}
      #onenotes-comed-bridge [data-onenotes-log-orb]:hover [data-onenotes-log-label],
      #onenotes-comed-bridge [data-onenotes-log-orb]:focus-visible [data-onenotes-log-label],
      #onenotes-comed-bridge [data-onenotes-log-orb][data-live="1"] [data-onenotes-log-label]{opacity:1;transform:none}
      #onenotes-comed-bridge [data-onenotes-log-orb][aria-expanded="true"] [data-onenotes-log-label]{opacity:0;transform:translateX(-10px)}
      #onenotes-comed-bridge [data-onenotes-log-count]{position:absolute;right:-3px;top:-5px;display:grid;place-items:center;min-width:22px;height:22px;padding:0 6px;border:2px solid #fff;border-radius:99px;background:#0d0d0d;color:#fff;font:800 10px system-ui;pointer-events:none;box-shadow:0 3px 9px #0d0d0d55}
      @media(max-width:620px){#onenotes-comed-bridge [data-onenotes-log-label]{max-width:180px}}
      #onenotes-comed-bridge [data-onenotes-log-panel]{position:absolute;right:72px;top:50%;width:min(420px,calc(100vw - 112px));max-height:min(520px,calc(100vh - 32px));display:flex;flex-direction:column;overflow:hidden;background:#fff;color:#0d0d0d;border:1px solid #e6e6e2;border-radius:20px;box-shadow:0 22px 56px #0d0d0d33;opacity:0;visibility:hidden;transform:translate(26px,-50%) scale(.94);transform-origin:right center;transition:opacity .24s ease,transform .3s cubic-bezier(.22,1,.36,1),visibility .24s;pointer-events:none}
      #onenotes-comed-bridge [data-onenotes-log-panel][aria-hidden="false"]{opacity:1;visibility:visible;transform:translate(0,-50%) scale(1);pointer-events:auto}
      #onenotes-comed-bridge [data-onenotes-log-header]{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:13px 15px;background:#f5f5f4;border-bottom:1px solid #eeeeea}
      #onenotes-comed-bridge [data-onenotes-log-close]{display:grid;place-items:center;width:30px;height:30px;flex:0 0 auto;border:0;border-radius:10px;background:#efefec;color:#3a3a36;cursor:pointer;transition:background .15s ease,transform .15s ease}
      #onenotes-comed-bridge [data-onenotes-log-close]:hover svg{transform:translateY(1px)}
      #onenotes-comed-bridge [data-onenotes-log-close] svg{transition:transform .15s ease}
      #onenotes-comed-bridge [data-onenotes-log-close]:hover{background:#e2e2de}
      #onenotes-comed-bridge [data-onenotes-log-summary]{padding:11px 15px;background:linear-gradient(135deg,#2b2b29,#0d0d0d);color:#fff}
      #onenotes-comed-bridge [data-onenotes-log-list]{flex:1 1 auto;min-height:0;overflow:auto;padding:5px 11px;overscroll-behavior:contain}
      @media(max-width:620px){#onenotes-comed-bridge [data-onenotes-log-panel]{right:66px;width:calc(100vw - 96px)}}
      #onenotes-comed-bridge [data-onenotes-ctl]{position:absolute;right:4px;bottom:100%;padding-bottom:7px;display:flex;gap:6px;opacity:0;transform:translateY(4px);transition:opacity .15s ease,transform .15s ease;pointer-events:none}
      #onenotes-comed-bridge [data-onenotes-log-shell]:hover [data-onenotes-ctl],#onenotes-comed-bridge [data-onenotes-ctl]:focus-within,#onenotes-comed-bridge[data-menu="1"] [data-onenotes-ctl]{opacity:1;transform:none;pointer-events:auto}
      #onenotes-comed-bridge [data-onenotes-ctl] button{width:24px;height:24px;padding:0;border-radius:50%;border:1px solid #e3e3df;background:#fff;color:#0d0d0d;display:grid;place-items:center;cursor:pointer;box-shadow:0 3px 10px #0d0d0d26;transition:background .15s,color .15s}
      #onenotes-comed-bridge [data-onenotes-ctl] button:hover{background:#0d0d0d;color:#fff}
      #onenotes-comed-bridge [data-onenotes-hide-menu]{position:absolute;right:0;bottom:calc(100% + 36px);width:236px;background:#fff;color:#0d0d0d;border:1px solid #e6e6e2;border-radius:14px;box-shadow:0 18px 44px #0d0d0d33;padding:6px;display:none;font:500 13px system-ui;pointer-events:auto}
      #onenotes-comed-bridge[data-menu="1"] [data-onenotes-hide-menu]{display:block}
      #onenotes-comed-bridge [data-onenotes-hide-menu] button{display:block;width:100%;text-align:left;border:0;background:none;border-radius:9px;padding:9px 10px;font:600 13px system-ui;color:#0d0d0d;cursor:pointer}
      #onenotes-comed-bridge [data-onenotes-hide-menu] button:hover{background:#f2f2ef}
      #onenotes-comed-bridge [data-onenotes-hide-menu] small{display:block;padding:6px 10px 4px;color:#6b6b66;font:500 11.5px system-ui;line-height:1.35}
      #onenotes-comed-bridge[data-mode="mini"]{right:0 !important}
      #onenotes-comed-bridge[data-mode="mini"] [data-onenotes-log-orb]{width:34px !important;max-width:34px !important;height:44px;border-radius:22px 0 0 22px}
      #onenotes-comed-bridge[data-mode="mini"] [data-onenotes-log-mark]{width:34px;min-width:34px;height:44px}
      #onenotes-comed-bridge[data-mode="mini"] [data-onenotes-log-mark] svg{width:22px;height:22px}
      #onenotes-comed-bridge[data-mode="mini"] [data-onenotes-log-label],#onenotes-comed-bridge[data-mode="mini"] [data-onenotes-log-count],#onenotes-comed-bridge[data-mode="mini"] [data-onenotes-min]{display:none}
      #onenotes-comed-bridge[data-mode="hidden"]{display:none !important}
      #onenotes-comed-bridge[data-side="left"] [data-onenotes-log-shell]{justify-content:flex-start}
      #onenotes-comed-bridge[data-side="left"] [data-onenotes-log-panel]{right:auto;left:72px;transform:translate(-26px,-50%) scale(.94);transform-origin:left center}
      #onenotes-comed-bridge[data-side="left"] [data-onenotes-log-panel][aria-hidden="false"]{transform:translate(0,-50%) scale(1)}
      #onenotes-comed-bridge[data-side="left"] [data-onenotes-ctl]{right:auto;left:4px}
      #onenotes-comed-bridge[data-side="left"] [data-onenotes-hide-menu]{right:auto;left:0}
      #onenotes-comed-bridge[data-side="left"][data-mode="mini"]{left:0 !important;right:auto !important}
      #onenotes-comed-bridge[data-side="left"][data-mode="mini"] [data-onenotes-log-orb]{border-radius:0 22px 22px 0}
      #onenotes-comed-bridge[data-dragging="1"] [data-onenotes-log-orb]{cursor:grabbing;transition:none}
    </style><div data-onenotes-log-shell><section data-onenotes-log-panel aria-hidden="true"><div data-onenotes-log-header><span><strong style="display:block;font-size:13px">İşlem günlüğü</strong><small data-onenotes-log-panel-count style="color:#5c5c57;font-weight:600"></small></span><button data-onenotes-log-close type="button" aria-label="İşlem günlüğünü aşağı indir" title="Aşağı indir"><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button></div><div data-onenotes-log-summary><strong data-onenotes-log-title>OneNotes hazır</strong><small data-onenotes-log-context style="display:block;margin-top:3px;opacity:.82;font-weight:500;overflow-wrap:anywhere"></small></div><div data-onenotes-log-list></div></section><button data-onenotes-log-orb type="button" data-live="0" aria-expanded="false" aria-label="OneNotes işlem günlüğünü aç"><span data-onenotes-log-mark aria-hidden="true"><svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><path d="M10 13v6M14 10v12M18 12.5v7M22 14.5v3" stroke="#c2f26f" stroke-width="2.6" stroke-linecap="round" fill="none"/></svg></span><span data-onenotes-log-label aria-live="polite"><b data-onenotes-caption-text>OneNotes</b><i data-onenotes-caption-sub>İşlem günlüğü</i></span></button><span data-onenotes-log-count>0</span><div data-onenotes-ctl><button data-onenotes-min type="button" title="Küçült" aria-label="Balonu küçült"><svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M6 12h12" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg></button><button data-onenotes-hide type="button" title="Gizle" aria-label="Balonu gizle"><svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg></button></div><div data-onenotes-hide-menu role="menu"><button data-onenotes-hide-tab type="button" role="menuitem">Bu sekmede gizle</button><button data-onenotes-hide-all type="button" role="menuitem">Her yerde gizle</button><button data-onenotes-hide-cancel type="button" role="menuitem" style="color:#6b6b66">Vazgeç</button><small>Geri açmak için: eklenti simgesi › ayarlar (⚙) › Balon.</small></div></div>`;
    const shell = box.querySelector("[data-onenotes-log-shell]");
    const orb = box.querySelector("[data-onenotes-log-orb]");
    const panel = box.querySelector("[data-onenotes-log-panel]");
    const setOpen = (open) => {
      panel.setAttribute("aria-hidden", String(!open));
      orb.setAttribute("aria-expanded", String(open));
      orb.setAttribute("aria-label", open ? "OneNotes işlem günlüğünü kapat" : "OneNotes işlem günlüğünü aç");
      // Gunluk acikken canli serit panelin uzerine binmesin.
      // Gunluk acikken balon kucuk kalsin.
      if (open) orb.dataset.live = "0";
    };
    orb.addEventListener("click", () => {
      // Sürüklemeden sonraki tıklamayı content_ui.js yutar; küçük balonu o açar.
      if (box.dataset.mode === "mini") return;
      setOpen(orb.getAttribute("aria-expanded") !== "true");
    });
    box.querySelector("[data-onenotes-log-close]").addEventListener("click", () => setOpen(false));
    document.body.appendChild(box);
    return box;
  }

  function renderBridgeStatus(text, state) {
    const box = ensureBridgeBox();
    // Logonun yeşili; yalnız doktorun bakması gereken durumda kırmızı.
    const theme = state === "bad"
      ? {solid: "#b5322d", grad: "linear-gradient(135deg,#d2514a,#a62b26)", tag: "Kontrol gerekli"}
      : {solid: "#0d0d0d", grad: "linear-gradient(135deg,#2b2b29,#0d0d0d)",
        tag: state === "ok" ? "Tamamlandı" : "İşleniyor"};
    const orb = box.querySelector("[data-onenotes-log-orb]");
    orb.style.background = theme.grad;
    orb.dataset.onenotesBusy = state === "idle" ? "1" : "0";
    box.querySelector("[data-onenotes-log-count]").style.background = theme.solid;
    box.querySelector("[data-onenotes-log-summary]").style.background = theme.grad;
    box.querySelector("[data-onenotes-log-title]").textContent = `OneNotes · ${text}`;
    renderBridgeCaption(box, text, state);
    box.querySelector("[data-onenotes-log-context]").textContent = bridgeContext();
    // Doktorun bakması gerekenler ("Kontrol gerekli") listenin en üstünde durur.
    const logs = bridgeLogs().slice().reverse()
      .sort((a, b) => Number(b.state === "bad") - Number(a.state === "bad"));
    box.querySelector("[data-onenotes-log-count]").textContent = String(logs.length);
    box.querySelector("[data-onenotes-log-panel-count]").textContent = `${logs.length} işlem`;
    const list = box.querySelector("[data-onenotes-log-list]");
    list.replaceChildren(...logs.map((entry) => {
      const row = document.createElement("div");
      row.style.cssText = "display:grid;grid-template-columns:10px minmax(0,1fr) auto;align-items:start;gap:9px;padding:9px 4px;border-bottom:1px solid #efefec;font-weight:500;line-height:1.35";
      const dot = document.createElement("i");
      dot.style.cssText = `width:8px;height:8px;margin-top:4px;border-radius:50%;background:${entry.state === "bad" ? "#c73b34" : entry.state === "ok" ? "#0d0d0d" : "#5976da"}`;
      const copy = document.createElement("div");
      copy.style.cssText = "min-width:0";
      const title = document.createElement("div");
      title.textContent = entry.text;
      title.style.cssText = "color:#0d0d0d;overflow-wrap:anywhere";
      const state = document.createElement("small");
      state.textContent = entry.state === "bad" ? "Kontrol gerekli" : entry.state === "ok" ? "Tamamlandı" : "İşleniyor";
      state.style.cssText = `display:block;margin-top:2px;color:${entry.state === "bad" ? "#b5322d" : entry.state === "ok" ? "#087454" : "#5976da"};font-weight:700`;
      copy.append(title, state);
      if (entry.context) {
        const context = document.createElement("small");
        context.textContent = entry.context;
        context.style.cssText = "display:block;margin-top:3px;color:#5c5c57;font-weight:500;overflow-wrap:anywhere";
        copy.append(context);
      }
      const time = document.createElement("time");
      time.textContent = entry.time;
      time.style.cssText = "color:#7a7a74;font-size:10px;font-weight:600;white-space:nowrap";
      row.append(dot, copy, time);
      return row;
    }));
  }

  /* Panel acmadan, orbun yaninda gorunen canli durum seridi. Doktor aktarim
     sirasinda hangi alanin islendigini anlik gorur; detayli gunluk yine
     balona tiklayinca acilir. Son adimda mesaj kalici kalir. */
  const BRIDGE_FINAL_TEXT = "Aktarım bitti · Genel doktor kontrolü gerekli";
  const API_FINAL_HINT = " · Kartı kontrol edin; kayıt ve imza sizde";

  function renderBridgeCaption(box, text, state) {
    const orb = box.querySelector("[data-onenotes-log-orb]");
    if (!orb) return;
    const panelOpen = box.querySelector("[data-onenotes-log-panel]")
      ?.getAttribute("aria-hidden") === "false";
    // Ekran doldurma yolunun son mesajı BRIDGE_FINAL_TEXT ile, API yolununki
    // "Aktarım bitti · 15 kayıt …" ile başlıyor; ikisi de son mesajdır ve
    // balon açık kalmalı (eskiden API mesajı tanınmayıp 6 sn sonra kapanıyordu).
    const API_HINT = API_FINAL_HINT;
    const isApiFinal = String(text).startsWith("Aktarım bitti") && String(text).includes(API_HINT);
    const isFinal = String(text).startsWith(BRIDGE_FINAL_TEXT) || isApiFinal;
    // Uzun baglam metni tek satirda kalmali.
    const context = bridgeContext() || "COMED aktarımı";
    // Son mesajin sonunda "· 19 sn · 1× hız" olabilir; balonda da gorunsun
    // ki doktor hiz ayarinin etkisini rakamla karsilastirabilsin.
    const olcum = !isFinal ? ""
      : isApiFinal ? String(text).replace(API_HINT, "").slice("Aktarım bitti".length)
      : String(text).slice(BRIDGE_FINAL_TEXT.length);
    orb.querySelector("[data-onenotes-caption-text]").textContent =
      isFinal ? `Aktarım bitti${olcum}` : text;
    orb.querySelector("[data-onenotes-caption-sub]").textContent = isFinal
      ? (isApiFinal ? API_FINAL_HINT.slice(3) : "Lütfen kontrol edip Kaydet ve İmzala")
      : (context.length > 54 ? `${context.slice(0, 53)}…` : context);
    orb.dataset.live = panelOpen ? "0" : "1";

    clearTimeout(captionTimer);
    // Son mesaj doktorun imza adimidir; balon acik kalir.
    if (!isFinal) {
      captionTimer = setTimeout(() => { orb.dataset.live = "0"; }, 6000);
    }
  }

  // Sunucunun kısa kesintisi (background.js TRANSIENT_ERROR): hata sayılmaz.
  const quietError = (error) => /bağlı değil|kısa süre ulaşılamadı/i.test(error?.message || "");

  function bridgeStatus(text, state = "idle") {
    const logs = bridgeLogs();
    const entry = {text: String(text), state, context: bridgeContext(), time: new Date().toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit", second: "2-digit"})};
    if (logs.at(-1)?.text !== entry.text || logs.at(-1)?.context !== entry.context) logs.push(entry);
    saveBridgeLogs(logs);
    renderBridgeStatus(text, state);
  }

  function textOf(root) {
    return (root?.innerText || "").replace(/\s+/g, " ").trim();
  }

  // ``innerText`` yalnızca görünen metni döndürür; gizli paneldeki kimlik
  // alanlarını da okuyabilmek için ham metin içeriğini verir.
  function deepTextOf(root) {
    return (root?.textContent || "").replace(/\s+/g, " ").trim();
  }

  function parsePatientIdentity(doc = document) {
    const identityRoots = [...(doc?.querySelectorAll('[role="dialog"],.co-popover,.co-drawer,.patient-info') || [])];
    // COMED, hasta kimlik alanlar\u0131n\u0131 yaln\u0131zca "Hasta Bilgileri" a\u00e7\u0131l\u0131r panelinde
    // g\u00f6sterir. ``innerText`` sadece g\u00f6r\u00fcnen metni verdi\u011fi i\u00e7in panel kapal\u0131yken
    // TCKN ve do\u011fum tarihi okunam\u0131yor, hasta giri\u015fi de e\u015fle\u015femiyordu. Bu y\u00fczden
    // g\u00f6r\u00fcn\u00fcr metne ek olarak gizli d\u00fc\u011f\u00fcmleri de kapsayan ``textContent`` taran\u0131r.
    const raw = [
      identityRoots.map(textOf).join(" "),
      textOf(doc?.body),
      identityRoots.map(deepTextOf).join(" "),
      deepTextOf(doc?.body),
    ].join(" ").replace(/\u00a0/g, " ");
    const phone = raw.match(/Telefon\s*[:\-]?\s*\(?0?(\d{3})\)?[\s-]*(\d{3})[\s-]*(\d{2})[\s-]*(\d{2})/i);
    const phoneDigits = phone ? phone.slice(1).join("") : "";
    const tckn = raw.match(/\b(?:T\.?\s*C\.?|TC)\s*(?:\/\s*(?:Pasaport|Passport))?\s*(?:No|Numarası|Kimlik\s*No)?\s*[:\-]?\s*(\d{11})\b/i)?.[1] || "";
    const birthDate = raw.match(/Do[ğg]um\s*Tarihi(?:\s*-\s*Ya[şs])?\s*[:\-]?\s*(\d{2}[.\/-]\d{2}[.\/-]\d{4})/i)?.[1]
      ?.replaceAll("/", ".").replaceAll("-", ".") || "";
    return {
      tckn,
      birth_date: birthDate,
      phone_masked: phoneDigits ? `*** ** ${phoneDigits.slice(-2)}` : "",
    };
  }

  function schedulePatientIdentitySync() {
    if (!CARD_RE.test(location.pathname)) return;
    const identity = parsePatientIdentity();
    if (!identity.tckn || !identity.birth_date) return;
    const fingerprint = `${location.pathname}|${identity.tckn}|${identity.birth_date}`;
    if (fingerprint === lastIdentityFingerprint) return;
    lastIdentityFingerprint = fingerprint;
    clearTimeout(identitySyncTimer);
    identitySyncTimer = setTimeout(async () => {
      try {
        await syncCurrentCard();
        lastCardSyncAt = Date.now();
        bridgeStatus("Hasta kimliği randevuyla eşleştirildi", "ok");
      } catch (error) {
        lastIdentityFingerprint = "";
        if (!/bağlı değil/i.test(error.message)) bridgeStatus(`Kimlik eşleştirme hatası: ${error.message}`, "bad");
      }
    }, 350);
  }

  // COMED'in kart basligi ismin hemen ardindan cinsiyet, yas, dogum tarihi ve
  // hasta numarasini bosluksuz ekler: "Sena Nur ... K28yil22.10.1997 Hasta No:1300013".
  // Ilk meta isaretinden itibaren keserek yalnizca ad soyadi birak.
  function cleanPatientName(value) {
    const name = String(value || "")
      .split(
        // Cinsiyet kodu ancak bir harfin ardindan GELMIYORSA meta sayilir; aksi
        // halde "Ayse 45yil" gibi bir metinde ismin son harfi kesilirdi. JS'te
        // \b Turkce harflerde guvenilir olmadigi icin acik lookbehind kullanilir.
        /\s*(?:(?<![A-Za-zÇĞİÖŞÜçğıöşü])[KE]\s*\d{1,3}\s*y[ıi]l|\d{2}[.\/-]\d{2}[.\/-]\d{4}|Hasta\s*No|Merkez\s*Hasta|Protokol|V-\d)/i,
      )[0]
      .replace(/[\s|·,;:-]+$/u, "")
      .trim();
    return name.length >= 3 ? name.slice(0, 80) : "";
  }

  /** Ziyaret kimliginden COMED hasta kartinin adresini uret. */
  function cardUrlForVisit(visitId) {
    const id = String(visitId || "").trim();
    if (!/^\d+$/.test(id)) return "";
    return `${location.origin}/tr-tr/medical/hasta-tibbi-karti/${id}/patient-clinical-card/`;
  }

  function parseRow(row, card = {}) {
    if (!row) return null;
    const cells = [...row.querySelectorAll(":scope > td, :scope > [role=cell]")];
    const raw = textOf(row);
    const protocol = raw.match(/V-(\d+)/)?.[0] || "";
    const visitId = String(card.visitId || protocol.replace("V-", "")).trim();
    if (!visitId) return null;
    const patientCell = cells[0];
    const patientLines = (patientCell?.innerText || "")
      .split(/\r?\n/).map((value) => value.trim()).filter(Boolean);
    const patientNo = patientLines.findLast?.((value) => /^\d{4,}$/.test(value))
      || raw.match(/\b(\d{5,})\b/)?.[1] || "";
    const patientName = cleanPatientName(patientCell?.querySelector("img[alt]")?.alt)
      || cleanPatientName(patientLines[0]) || "COMED hastası";
    const taskText = textOf(cells[6]) || raw;
    const doctorLines = (cells[9]?.innerText || "")
      .split(/\r?\n/).map((value) => value.trim()).filter(Boolean);
    // COMED is listesi satiri dogum tarihini gosteriyor ("28yıl 22.10.1997").
    // TCKN burada YOK -- o yalnizca hasta kartindaki "Hasta Bilgileri"
    // panelinde. Yine de dogum tarihini simdiden gonderiyoruz; hasta
    // eslesmesi icin gereken ikinci parca kart acilinca tamamlanir.
    const birthDate = (patientCell?.innerText || "")
      .match(/\b(\d{2})[.\/-](\d{2})[.\/-](\d{4})\b/);
    return {
      visit_id: visitId,
      clinical_card_id: String(card.cardId || ""),
      patient_id: patientNo,
      patient_name: patientName,
      patient_no: patientNo,
      protocol_no: protocol || `V-${visitId}`,
      department: taskText.replace(/\s*muayenesi.*$/i, "").trim(),
      doctor_name: doctorLines.at(-1) || "",
      task: taskText,
      status: /Bekliyor/i.test(raw) ? "Bekliyor" : "",
      // Is listesi satirinda kartin adresi YOK. Eskiden bos biraktigimiz icin
      // doktor "COMED'e aktar" dediginde panel bos adres gonderiyor, kart
      // acilamiyor ve bos bir sekme kaliyordu. Adres yalnizca doktor o karti
      // bir kez actiginda (syncCurrentCard) doluyordu. Oysa COMED kart
      // adresi visit_id'den uretilebiliyor: klinik kart kimligi henuz
      // atanmamis kartlar da /patient-clinical-card/ ile acilabiliyor.
      clinical_card_url: card.url || cardUrlForVisit(visitId),
      ...(birthDate ? {birth_date: `${birthDate[1]}.${birthDate[2]}.${birthDate[3]}`} : {}),
    };
  }

  function parseWorklist() {
    const seen = new Set();
    return [...document.querySelectorAll("tbody tr, [role=row]")]
      .map((row) => parseRow(row))
      .filter((item) => item && !seen.has(item.visit_id) && seen.add(item.visit_id));
  }

  function rowForVisit(visitId) {
    return [...document.querySelectorAll("tbody tr, [role=row]")]
      .find((row) => parseRow(row)?.visit_id === String(visitId));
  }

  async function openPendingTransferFromWorklist() {
    if (openingVisitId) return;
    const payload = await request("/api/v1/mobile/comed/bridge/transfers");
    const pending = (payload.items || []).find((item) => rowForVisit(item.visit_id));
    if (!pending) return;
    const row = rowForVisit(pending.visit_id);
    const button = [...(row?.querySelectorAll("button") || [])]
      .find((item) => textOf(item) === "Göreve Git");
    if (!button) return;
    const selected = parseRow(row);
    if (selected) sessionStorage.setItem(SELECTED_PATIENT_KEY, JSON.stringify(selected));
    openingVisitId = String(pending.visit_id);
    bridgeStatus(`${selected?.patient_name || "Hasta"} kartı aktarım için açılıyor`);
    button.click();
    setTimeout(() => {
      if (WORKLIST_RE.test(location.pathname)) openingVisitId = null;
    }, 10000);
  }

  /* COMED, TCKN ve dogum tarihini ekranda yalnizca "Hasta Bilgileri" panelinde
     gosterir. Hasta mobil girisi bu iki alanin ozetine dayandigi icin kimlik
     yoksa COMED API'sinden okunur (readIdentityFromApi). Bayrak kart
     degisince sifirlanir. */
  async function ensurePatientIdentityPanel() {
    if (identityPanelTried || !CARD_RE.test(location.pathname)) return null;
    const current = parsePatientIdentity();
    if (current.tckn && current.birth_date) return current;
    identityPanelTried = true;
    const visitId = location.pathname.match(CARD_RE)?.[1];
    return visitId ? readIdentityFromApi(visitId).catch(() => null) : null;
  }

  /* Hasta kimliği COMED'in kendi API'sinden, doktorun açık oturumuyla okunur.
     Eskiden "Hasta Bilgileri" paneli ekranda açılıp sayfadaki İLK "x" düğmesine
     basılarak kapatılıyordu. O "x" çoğu zaman şikâyetin Başlangıç Tarihi
     kutusunun "temizle" düğmesiydi: kayıtlı tarih her açılışta ~7 sn sonra
     siliniyordu (12 Kasım 2026, canlı COMED'de iz kaydıyla bulundu).
     Artık kimlik için ekrana hiç dokunulmaz. */
  async function readIdentityFromApi(visitId) {
    const result = await comedCall("shared/visit/getVisits", {
      model: {id: Number(visitId)}, include: ["Patient"], hasTenantFilter: false,
    });
    if (!result.ok) return null;
    const payload = result.data?.data ?? result.data;
    const visit = Array.isArray(payload) ? payload[0] : (payload?.items?.[0] || payload);
    const patient = visit?.patient || {};
    const tckn = String(patient.identityNumber || "").replace(/\D/g, "");
    const born = String(patient.birthDate || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (tckn.length !== 11 || !born) return null;
    const phone = String(patient.mobilePhone || patient.phone || "").replace(/\D/g, "");
    return {
      tckn,
      birth_date: `${born[3]}.${born[2]}.${born[1]}`,
      phone_masked: phone ? `*** ** ${phone.slice(-2)}` : "",
    };
  }

  /* Kartın COMED'deki doktoru (visit.doctorId). Sunucu, listede olmayan
     hastayı yalnız bu doktor hesabın COMED doktoruysa ekler; meslektaşın
     hastasının kartını açmak onu doktorun listesine sokmaz. */
  async function readVisitDoctor(visitId) {
    try {
      const result = await comedCall("shared/visit/getVisits", {
        model: {id: Number(visitId)}, hasTenantFilter: false,
      });
      if (!result.ok) return "";
      const payload = result.data?.data ?? result.data;
      const visit = Array.isArray(payload) ? payload[0] : (payload?.items?.[0] || payload);
      return String(visit?.doctorId || "");
    } catch (_) {
      return "";
    }
  }

  async function syncCurrentCard() {
    const match = location.pathname.match(CARD_RE);
    if (!match) return;
    // Panel kapandiktan sonra kimlik DOM'dan silindigi icin DONEN deger
    // kullanilir; dogrudan tekrar okumak bos sonuc verirdi.
    const panelIdentity = await ensurePatientIdentityPanel();
    let selected = null;
    try {
      selected = JSON.parse(sessionStorage.getItem(SELECTED_PATIENT_KEY) || "null");
    } catch (_) {}
    const headerText = textOf(document.body).slice(0, 1600);
    const fallback = {
      visit_id: match[1],
      patient_name: cleanPatientName(headerText.match(/^([^|\n]{3,120})/)?.[1]) || "COMED hastası",
      patient_no: headerText.match(/Hasta\s*No[:\s]*(\d+)/i)?.[1] || "",
      protocol_no: `V-${match[1]}`,
      task: "Açık hasta tıbbi kartı",
    };
    const item = {
      ...fallback,
      ...(selected?.visit_id === match[1] ? selected : {}),
      ...(panelIdentity || parsePatientIdentity()),
      visit_id: match[1],
      clinical_card_id: match[2] || selected?.clinical_card_id || "",
      clinical_card_url: location.href,
      comed_doctor_id: await readVisitDoctor(match[1]),
    };
    const result = await request("/api/v1/mobile/comed/worklist/sync", {
      method: "POST", body: JSON.stringify({items: [item], replace: false}),
    });
    sessionStorage.removeItem(SELECTED_PATIENT_KEY);
    if (result?.skipped) bridgeStatus("Bu hasta sizin COMED iş listenizde değil; OneNotes listenize eklenmedi", "idle");
  }

  // COMED is listesi varsayilan olarak yalnizca BUGUNU gosterir. Kartlar
  // genelde gecmis tarihli oldugu icin liste bos gorunur ve koprunun
  // esitleyecek satiri kalmaz. Sayfa her yuklendiginde bir kez "3 Ay" araligi
  // secilir. Doktor sonradan araligi degistirirse tekrar zorlanmaz; bayrak
  // yalnizca sayfa yenilendiginde sifirlanir.
  const RANGE_RE = /(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4})/;

  function rangeValueOf(node) {
    if (!node) return "";
    const raw = String(node.value || "").trim() || textOf(node);
    return (raw.match(RANGE_RE) || [""])[0];
  }

  // Araligin gercekten genisledigini dogrular: iki tarih artik farkli olmali.
  function rangeIsWide(node) {
    const match = rangeValueOf(node).match(RANGE_RE);
    return Boolean(match && match[1] !== match[2]);
  }

  // COMED is listesi varsayilan olarak yalnizca BUGUNU gosterir. Kartlar
  // genelde gecmis tarihli oldugu icin liste bos gorunur ve koprunun
  // esitleyecek satiri kalmaz. Bu yuzden bir kez "3 Ay" araligi secilir.
  // ONEMLI: bayrak yalnizca BASARIDAN SONRA set edilir. Onceki surumde bayrak
  // denemeden once set edildigi icin ilk deneme erken calisip basarisiz
  // oldugunda bir daha hic denenmiyordu.
  async function ensureWorklistDateRange() {
    if (dateRangeApplied || dateRangeTries >= 8) return;
    dateRangeTries += 1;
    try {
      // Tarih kutusu COMED'de ``disabled`` bir input'tur; ona tiklamak hicbir
      // olay tetiklemez. Takvimi yalnizca yanindaki ikon dugmesi acar.
      const picker = await waitFor(
        () => document.querySelector('[data-test="co-date-time-picker"]'), 6000,
      );
      if (!picker) return;
      if (rangeIsWide(picker.querySelector("input"))) {
        dateRangeApplied = true;
        return;
      }

      const opener = picker.querySelector('[data-test="co-button-icon-calendar"]')
        || picker.querySelector("button");
      if (!opener) return;
      activateNode(opener);

      const monthButton = await waitFor(() => [
        ...document.querySelectorAll("button"),
      ].find((element) => element.offsetParent !== null
        && textOf(element) === "3 Ay"), 2500);
      if (!monthButton) return;
      activateNode(monthButton);

      // "3 Ay" secimi araligi aninda uygular ve paneli kapatir; "Tamam" yalnizca
      // acik kalirsa gereklidir.
      await sleep(320);
      const confirm = [...document.querySelectorAll("button")].find(
        (element) => element.offsetParent !== null && textOf(element) === "Tamam",
      );
      if (confirm) activateNode(confirm);
      await waitForDomQuiet(document.body, 260, 3000);

      if (rangeIsWide(picker.querySelector("input"))) {
        dateRangeApplied = true;
        bridgeStatus("İş listesi son 3 aya genişletildi", "ok");
      }
    } catch (_) {
      // COMED arayuzu degisirse koprunun geri kalani calismaya devam etsin.
    }
  }

  async function syncWorklist() {
    await ensureWorklistDateRange();
    const items = parseWorklist();
    try {
      // Boş ayrıştırma neredeyse her zaman "sayfa henüz yüklenmedi" demektir;
      // doktorun gerçekten sıfır hastası olduğu anlamına gelmez. Bu durumda
      // ``replace`` göndermeyiz, aksi halde sunucu mevcut iş listesini ve
      // hastanın kimlik eşleşmesini siler.
      // Liste hangi tarih araligindan okunduysa doktor paneli de onu gostersin.
      const dateRange = rangeValueOf(
        document.querySelector('[data-test="co-date-time-picker"] input'),
      );
      await request("/api/v1/mobile/comed/worklist/sync", {
        method: "POST",
        body: JSON.stringify({items, replace: items.length > 0, date_range: dateRange || null}),
      });
      bridgeStatus(
        items.length ? `${items.length} hasta iş listesine eşitlendi` : "İş listesi okunamadı, mevcut liste korundu",
        items.length ? "ok" : "idle",
      );
    } catch (error) {
      bridgeStatus(error.message, quietError(error) ? "idle" : "bad");
    }
  }

  // Koprunun kendisi asla Kaydet veya Kaydet ve Imzala dugmesine basmaz;
  // COMED'e yazma yalniz sunucunun planladigi API cagrilariyla yapilir
  // (bkz. runApiTransfer). Ekranda yalniz is listesi tarih araligi secilir.
  function activateNode(node) {
    if (!node) return false;
    const target = node.matches("button,label,input,[role=radio],[role=checkbox],.toggle-button__item,.autocomplete__item")
      ? node
      : node.closest("button,label,[role=radio],[role=checkbox],.toggle-button__item,.autocomplete__item") || node;
    if (target.matches("label")) {
      const control = target.control
        || (target.htmlFor ? document.getElementById(target.htmlFor) : null);
      if (control && !control.disabled) {
        control.click();
        return true;
      }
    }
    if (target.disabled) return false;
    target.click();
    return true;
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  async function waitFor(getter, timeoutMs = 4500) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      const value = getter();
      if (value) return value;
      await sleep(120);
    }
    return null;
  }

  /* COMED bir tiklamadan sonra DOM'u parca parca gunceller; sayfa sakinlesene
     kadar beklenir (ust sinirli). */
  function waitForDomQuiet(root = document.body, quietMs = 220, timeoutMs = 2200) {
    if (!root) return Promise.resolve();
    return new Promise((resolve) => {
      const started = Date.now();
      let lastChange = started;
      const observer = new MutationObserver(() => { lastChange = Date.now(); });
      observer.observe(root, {subtree: true, childList: true, attributes: true, characterData: true});
      const timer = setInterval(() => {
        const now = Date.now();
        if (now - lastChange >= quietMs || now - started >= timeoutMs) {
          clearInterval(timer);
          observer.disconnect();
          resolve();
        }
      }, 30);
    });
  }

  async function updateStatus(id, status, error = null, debug = null) {
    return request(`/api/v1/mobile/comed/bridge/transfers/${id}/status`, {
      method: "POST", body: JSON.stringify({status, error, debug}),
    });
  }

  function isMainClinicalSaveButton(button) {
    if (!button || !/^Kaydet(?: ve İmzala)?$/.test(textOf(button))) return false;
    return !button.closest(
      ".co-modal,.co-document-popup,[role=dialog],.document-fill__footer",
    );
  }

  /* ---- v4: COMED API ile aktarım (ekrana tıklama yok) ----
     Sunucu her turda "şu COMED uçlarını şu gövdelerle çağır" listesini
     verir. Çağrıyı page_trace.js'teki yürütücü, COMED sayfasının içinden
     doktorun açık oturumuyla yapar; oturum başlıkları bu betiğe bile gelmez.
     Bu betik yalnız kuryedir: kararların hepsi sunucuda (comed_api.py). */
  const EXEC_SOURCE = "onenotes-comed-exec-v4";
  const EXEC_RESULT_SOURCE = "onenotes-comed-exec-result-v4";
  // Özgeçmiş kalemleri COMED'e tek tek ve sırayla gittiği için tur sayısı
  // kalem sayısıyla artar (demo: 12 tur). Bu yalnız sonsuz döngü sigortası.
  const API_MAX_ROUNDS = 60;

  function comedCall(path, body) {
    return new Promise((resolve) => {
      const id = `x${Date.now()}${Math.random().toString(36).slice(2)}`;
      const timer = setTimeout(() => {
        window.removeEventListener("message", onResult);
        resolve({ok: false, status: null, error: "COMED yürütücüsü 45 saniyede yanıt vermedi"});
      }, 45000);
      function onResult(event) {
        if (event.source !== window || event.data?.source !== EXEC_RESULT_SOURCE
          || event.data.id !== id) return;
        window.removeEventListener("message", onResult);
        clearTimeout(timer);
        const {ok, status, data, error} = event.data;
        resolve({ok: Boolean(ok), status: status ?? null, data: data ?? null, error: error || null});
      }
      window.addEventListener("message", onResult);
      window.postMessage({source: EXEC_SOURCE, id, path, body}, location.origin);
    });
  }

  // Başka bir sekmenin yürüttüğü aktarımlar: tekrar tekrar denenmesin.
  const transfersOwnedElsewhere = new Set();

  const INFLIGHT_TRANSFER_KEY = "onenotes_inflight_transfer_v1";

  async function runApiTransfer(transfer) {
    if (busy || transfersOwnedElsewhere.has(transfer.id)) return;
    busy = true;
    const startedAt = Date.now();
    transferStartedAt = startedAt;
    let interrupted = false;
    try { interrupted = sessionStorage.getItem(INFLIGHT_TRANSFER_KEY) === String(transfer.id); } catch (_) {}
    if (interrupted) {
      try { sessionStorage.removeItem(INFLIGHT_TRANSFER_KEY); } catch (_) {}
      const message = "Aktarım yarıda kaldı (sayfa yenilendi); kartı kontrol edip yeniden aktarın";
      await updateStatus(transfer.id, "failed", message, {
        stage: "api", mode: "comed_api", message, auto_sign: false,
      }).catch(() => {});
      bridgeStatus(message, "bad");
      busy = false;
      return;
    }
    try { sessionStorage.setItem(INFLIGHT_TRANSFER_KEY, String(transfer.id)); } catch (_) {}
    try {
      // Önce sahiplik: ilk adım isteği aktarımı bu sekmeye kilitler.
      let pending = {};
      let step = await request(`/api/v1/mobile/comed/bridge/transfers/${transfer.id}/api-step`, {
        method: "POST", body: JSON.stringify({results: pending, claim: INSTANCE_TOKEN}),
      });
      await updateStatus(transfer.id, "filling", null, {
        started_at: new Date(startedAt).toISOString(), stage: "api", mode: "comed_api",
      });
      bridgeStatus("COMED'e API ile aktarılıyor");
      for (let round = 1; round <= API_MAX_ROUNDS; round += 1) {
        if (round > 1) {
          step = await request(`/api/v1/mobile/comed/bridge/transfers/${transfer.id}/api-step`, {
            method: "POST", body: JSON.stringify({results: pending, claim: INSTANCE_TOKEN}),
          });
        }
        pending = {};
        if (step.done) {
          const seconds = Math.round((Date.now() - startedAt) / 1000);
          const finalText = `${step.message} · ${seconds} sn${API_FINAL_HINT}`;
          const finalState = step.failed ? "bad" : "ok";
          logApiReport(step.report);
          if (!step.failed) {
            sessionStorage.setItem(ACTIVE_TRANSFER_KEY, String(transfer.id));
            activeTransferId = transfer.id;
          }
          bridgeStatus(finalText, finalState);
          scheduleCardRefresh(transfer, finalText, finalState, step.report);
          return;
        }
        bridgeStatus(`${step.message || "COMED'e aktarılıyor"} · ${round}. adım`);
        // Bir turdaki çağrılar birbirinden bağımsızdır; COMED ekranı da
        // isteklerini paralel atıyor.
        const calls = step.calls || [];
        const answers = await Promise.all(calls.map((call) => comedCall(call.path, call.body)));
        calls.forEach((call, index) => { pending[call.id] = answers[index]; });
      }
      throw new Error(`API aktarımı ${API_MAX_ROUNDS} adımda bitmedi`);
    } catch (error) {
      if (/başka bir COMED sekmesi/.test(error.message)) {
        // Aynı hasta başka sekmede de açık ve aktarımı o sekme yürütüyor.
        transfersOwnedElsewhere.add(transfer.id);
        return;
      }
      await updateStatus(transfer.id, "failed", error.message, {
        stage: "api", mode: "comed_api", message: error.message, auto_sign: false,
      }).catch(() => {});
      bridgeStatus(`Aktarım hatası: ${error.message}`, "bad");
    } finally {
      try { sessionStorage.removeItem(INFLIGHT_TRANSFER_KEY); } catch (_) {}
      busy = false;
    }
  }

  /* Aktarım raporu balonun günlüğüne satır satır yazılır: doktor neyin
     eklendiğini, neyin zaten var olduğunu, neyin kendisine bırakıldığını görür. */
  const REPORT_STATES = {
    "eklendi": "ok", "oluşturuldu": "ok", "güncellendi": "ok", "mevcut": "ok",
    "atlandı": "bad", "hata": "bad",
  };
  const REPORT_VERBS = {"mevcut": "zaten vardı", "atlandı": "doktora bırakıldı"};

  function logApiReport(report) {
    const items = Array.isArray(report?.items) ? report.items : [];
    if (!items.length) return;
    const logs = bridgeLogs();
    const time = new Date().toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit", second: "2-digit"});
    const context = bridgeContext();
    for (const item of items) {
      const verb = REPORT_VERBS[item.status] || item.status || "";
      const detail = item.detail ? ` (${String(item.detail).slice(0, 140)})` : "";
      logs.push({
        text: `${item.section}: ${item.item} ${verb}${detail}`,
        state: REPORT_STATES[item.status] || "idle", context, time,
      });
    }
    saveBridgeLogs(logs);
  }

  /* Aktarım COMED'e API ile yazar; açık ekran bunu kendiliğinden göstermez.
     Kart, aktarımın hastasıysa kısa bir bekleyişten sonra yenilenir ve balon
     yenilemeden sonra aynı son mesajı göstermeye devam eder. COMED'in
     "kaydedilmemiş değişiklik" uyarısı yalnız bu tek yenilemede bastırılır. */
  const CARD_REFRESH_NOTE_KEY = "onenotes_card_refresh_note_v1";
  const CARD_REFRESH_DELAY_MS = 1800;
  let transferStartedAt = 0;
  let lastUserInputAt = 0;
  // Yalnız kartta bir alan gerçekten değişirse "doktor yazıyor" (keydown sayılmaz: Ctrl, ok tuşu yenilemeyi engelliyordu).
  const markUserInput = (event) => {
    const t = event.target;
    if (event.isTrusted && t instanceof Element && !t.closest("#onenotes-comed-bridge, #onenotes-ghost")) lastUserInputAt = Date.now();
  };
  document.addEventListener("input", markUserInput, true);
  document.addEventListener("change", markUserInput, true);

  function scheduleCardRefresh(transfer, finalText, finalState, report = null) {
    const match = location.pathname.match(CARD_RE);
    if (!match || String(match[1]) !== String(transfer.visit_id || "")) return;
    bridgeStatus("Kart yenileniyor; aktarılanlar ekranda görünecek", "ok");
    renderBridgeStatus(finalText, finalState);
    // Gölge fare yenilemeden sonra yazılan bölümleri sırayla gösterir.
    const sections = [...new Set((report?.items || [])
      .filter((item) => ["eklendi", "oluşturuldu", "güncellendi"].includes(item.status))
      .map((item) => item.section))];
    sessionStorage.setItem(CARD_REFRESH_NOTE_KEY, JSON.stringify({
      text: finalText, state: finalState, at: Date.now(), sections,
    }));
    const cardPath = location.pathname;
    setTimeout(() => {
      if (location.pathname !== cardPath || lastUserInputAt >= transferStartedAt) {
        sessionStorage.removeItem(CARD_REFRESH_NOTE_KEY);
        bridgeStatus("Kart yenilenmedi: aktarım sırasında kartta yazdığınız var. "
          + "Aktarılanları görmek için kendi değişikliklerinizi kaydedip sayfayı yenileyin.", "idle");
        renderBridgeStatus("Aktarım bitti · kart yenilenmedi: kartta kaydedilmemiş yazınız var. "
          + "Kaydedip sayfayı yenileyin (F5); aktarılanlar o zaman görünür", "bad");
        return;
      }
      sessionStorage.setItem(SUPPRESS_RELOAD_PROMPT_KEY, String(Date.now()));
      // COMED her sayfada koşulsuz window.onbeforeunload kuruyor ("Sayfalar Kapatmak
      // istiyor musunuz"); bu dünyadan kaldırılamaz. Arka plan sayfanın kendi
      // dünyasında (MAIN) onu boşaltıp yeniler; olmazsa eski yol.
      try {
        chrome.runtime.sendMessage({type: "onenotes-reload-tab"}, (reply) => {
          if (chrome.runtime.lastError || !reply?.ok) location.reload();
        });
      } catch (_) {
        location.reload();
      }
    }, CARD_REFRESH_DELAY_MS);
  }

  function finishCardRefresh() {
    let note = null;
    try { note = JSON.parse(sessionStorage.getItem(CARD_REFRESH_NOTE_KEY) || "null"); } catch (_) {}
    sessionStorage.removeItem(CARD_REFRESH_NOTE_KEY);
    if (!note || Date.now() - Number(note.at || 0) > 60000) return false;
    bridgeStatus("Kart yenilendi · COMED'deki son hâl ekranda", "ok");
    renderBridgeStatus(note.text, note.state);
    // Gölge fare (content_ui.js): yazılan bölümleri gösterir, "Kaydet ve İmzala"da bekler.
    if (note.state !== "bad") runGhostTour(note.sections || []);
    return true;
  }


  function runGhostTour(sections, tries = 0) {
    if (typeof globalThis.__onenotesGhostTour === "function") globalThis.__onenotesGhostTour(sections);
    else if (tries < 25) setTimeout(() => runGhostTour(sections, tries + 1), 200);
  }

  /* Doktor aktarılanları COMED'de silip kaydettiyse panel bunu görsün: kart
     arada bir salt-okunur çağrılarla yoklanır, kararı sunucu verir. */
  const CARD_CHECK_MS = 20000;
  let lastCardCheckAt = 0;

  async function checkCardStillHasTransfer() {
    const match = location.pathname.match(CARD_RE);
    if (!match || busy || Date.now() - lastCardCheckAt < CARD_CHECK_MS) return;
    lastCardCheckAt = Date.now();
    const results = {};
    for (let round = 0; round < 3; round += 1) {
      const step = await request("/api/v1/mobile/comed/bridge/card-check", {
        method: "POST", body: JSON.stringify({visit_id: match[1], results}),
      });
      if (step.removed) {
        sessionStorage.removeItem(ACTIVE_TRANSFER_KEY);
        activeTransferId = null;
        bridgeStatus("Aktarılanlar karttan silinmiş; OneNotes'tan yeniden aktarabilirsiniz", "idle");
      }
      if (step.done || !step.calls?.length) return;
      const answers = await Promise.all(step.calls.map((call) => comedCall(call.path, call.body)));
      step.calls.forEach((call, index) => { results[call.id] = answers[index]; });
    }
  }

  async function pollTransfer() {
    const match = location.pathname.match(CARD_RE);
    if (!match || busy) return;
    try {
      const payload = await request(`/api/v1/mobile/comed/bridge/transfers?visit_id=${encodeURIComponent(match[1])}`);
      const next = payload.items?.[0];
      if (next?.bundle?.execution_mode === "comed_api") await runApiTransfer(next);
      else if (next) bridgeStatus("Bu aktarım eski yöntemle hazırlanmış; panelden yeniden aktarın", "bad");
    } catch (error) {
      if (!quietError(error)) bridgeStatus(error.message, "bad");
    }
  }

  /* ---- gorunmez cerceveyle kimlik toplama ----
     COMED is listesinde T.C. kimlik numarasi yok; kimlik yalnizca hasta
     kartinda, HASTA ADINA tiklayinca acilan "Hasta Bilgileri" panelinde
     yaziyor. Hastanin randevusu bu yuzden doktor karti acana kadar
     baglanamiyordu.

     Cozum: kimlik COMED'in kendi API'sinden (shared/visit/getVisits,
     include Patient) doktorun acik oturumuyla okunur. Ekrana, iframe'e ya da
     panele dokunulmaz; yeni sekme acilmaz. */
  /* Ayni hastayi tur tur denemeyelim; ama BASARISIZ bir deneme de kalici
     olmamali. Eskiden visit_id denemeden ONCE isaretleniyordu: kart yavas
     yuklendiyse (30 sn asim) ya da panel acilmadiysa o hasta, doktor sayfayi
     yenileyene kadar bir daha hic denenmiyordu. Simdi deneme sayisi
     tutuluyor -- basarisizlik sinirli sayida tekrarlanir, basari kalici
     olarak kapatir. */
  const IDENTITY_MAX_TRIES = 3;
  const identityTried = new Map();     // visit_id -> deneme sayisi
  let identityBusy = false;

  /** Bir hastanin kimligini COMED API'sinden okuyup sunucuya yolla. */
  async function collectIdentity(item) {
    let identity = null;
    try {
      identity = await readIdentityFromApi(item.visit_id);
    } catch (_) {
      return false;
    }
    if (!identity) return false;
    await request("/api/v1/mobile/comed/worklist/sync", {
      method: "POST",
      body: JSON.stringify({
        items: [{
          visit_id: item.visit_id,
          clinical_card_id: "",
          patient_name: item.patient_name || "COMED hastası",
          patient_no: item.patient_no || "",
          clinical_card_url: item.clinical_card_url || cardUrlForVisit(item.visit_id),
          tckn: identity.tckn,
          birth_date: identity.birth_date,
        }],
        replace: false,
      }),
    });
    return true;
  }

  /** Is listesindeyken kimligi eksik hastalari sessizce tamamla. */
  async function collectMissingIdentities() {
    if (identityBusy) return;
    let bekleyen;
    try {
      bekleyen = await request("/api/v1/mobile/comed/worklist/missing-identity");
    } catch (_) {
      return;                         // sunucu eski surumse sessiz gec
    }
    const hedef = (bekleyen?.items || []).find(
      (item) => item.visit_id
        && (identityTried.get(String(item.visit_id)) || 0) < IDENTITY_MAX_TRIES,
    );
    if (!hedef) return;
    const anahtar = String(hedef.visit_id);
    identityBusy = true;         // ayni anda tek okuma
    try {
      const basarili = await collectIdentity(hedef);
      identityTried.set(anahtar, basarili
        ? IDENTITY_MAX_TRIES                       // oldu, bir daha bakma
        : (identityTried.get(anahtar) || 0) + 1);  // olmadi, tekrar denenebilir
    } finally {
      identityBusy = false;
    }
  }

  /* Hastane–COMED kilidi: bu OneNotes hesabı bu COMED adresinde çalışabilir mi?
     Çalışamıyorsa iş listesi eşitlenmez, aktarım yürütülmez; balon kırmızı
     uyarıyı gösterir. Sunucu da aynı kuralı ayrıca uygular. Aynı yanıt COMED'de
     açık doktorun eklentideki hesapla aynı kişi olup olmadığını da söyler. */
  let hostCheck = {checkedAt: 0, allowed: true, message: "", tone: "bad"};

  async function comedHostAllowed() {
    if (Date.now() - hostCheck.checkedAt < 60000) return hostCheck.allowed;
    try {
      const config = await request("/api/v1/mobile/comed/bridge/config");
      const userState = config.comed_user_state || "ok";
      hostCheck = {
        checkedAt: Date.now(),
        allowed: config.allowed !== false && userState === "ok",
        message: config.allowed === false
          ? `Bu OneNotes hesabı ${config.hospital || "başka bir hastane"} için açıldı; bu COMED'de çalışmaz`
          : config.comed_user_message || "",
        // Numara henüz okunmadıysa (sayfa yükleniyor) uyarı sarı kalır.
        tone: config.allowed !== false && userState === "unknown" ? "idle" : "bad",
      };
    } catch (error) {
      // Hastane/doktor kontrolü yapılamadıysa (ağ, oturum yok) eşitleme ve aktarım
      // durur; 10 sn sonra yeniden sorulur. Kontrolsüz çalışmak yerine beklemek.
      hostCheck = {checkedAt: Date.now() - 50000, allowed: false,
        message: error?.message || "OneNotes'a ulaşılamadı; bağlantı gelince devam edilecek", tone: "idle"};
    }
    if (!hostCheck.allowed) bridgeStatus(hostCheck.message, hostCheck.tone);
    return hostCheck.allowed;
  }

  async function monitorRoute() {
    if (routeBusy) return;
    routeBusy = true;
    try {
      if (!await comedHostAllowed()) return;
      const path = location.pathname;
      const routeChanged = path !== lastPath;
      if (routeChanged) {
        lastPath = path;
        openingVisitId = null;
        lastIdentityFingerprint = "";
        // Yeni kartta kimlik paneli bir kez daha acilabilmeli.
        identityPanelTried = false;
      }
      if (WORKLIST_RE.test(path)) {
        // Tarih araligi her turda (5 sn) denenir; basarili olunca kendini
        // kapatir. Esitleme 60 saniyede bir yapildigi icin burada beklemek
        // ilk denemenin basarisiz olmasi halinde cok gec kalirdi.
        const widened = !dateRangeApplied;
        await ensureWorklistDateRange();
        if (routeChanged || (widened && dateRangeApplied)
          || Date.now() - lastWorklistSyncAt >= 60000) {
          await syncWorklist();
          lastWorklistSyncAt = Date.now();
        }
        await openPendingTransferFromWorklist();
        // Kimligi eksik hastalari arka planda tamamla: hasta, doktor karti
        // acmadan da randevusuna baglanabilsin.
        await collectMissingIdentities();
      } else if (CARD_RE.test(path)) {
        if (routeChanged || Date.now() - lastCardSyncAt >= 15000) {
          await syncCurrentCard();
          lastCardSyncAt = Date.now();
        }
        await pollTransfer();
        if (routeChanged) lastCardCheckAt = Date.now() - CARD_CHECK_MS + 4000;
        await checkCardStillHasTransfer();
      }
    } catch (error) {
      if (!quietError(error)) bridgeStatus(error.message, "bad");
    } finally {
      routeBusy = false;
    }
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button && textOf(button) === "Göreve Git") {
      const selected = parseRow(button.closest("tr,[role=row]"));
      if (selected) sessionStorage.setItem(SELECTED_PATIENT_KEY, JSON.stringify(selected));
    }
    if (!activeTransferId || !isMainClinicalSaveButton(button)) return;
    const id = activeTransferId;
    setTimeout(() => {
      const success = /Kayıt başarılı/i.test(document.body.innerText);
      if (success) {
        updateStatus(id, "completed").catch(() => {});
        bridgeStatus("COMED kaydı tamamlandı", "ok");
        sessionStorage.removeItem(ACTIVE_TRANSFER_KEY);
        activeTransferId = null;
      }
    }, 1800);
  }, true);

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    /* "COMED'e aktar" doktorun acik sekmesini hasta kartina yonlendiriyor.
       COMED'de yarim kalmis bir form varsa tarayici "Siteden cikilsin mi?"
       diye soruyor ve doktor her aktarimda bu kutuyla ugrasiyordu. Bayragi
       kuruyoruz; page_trace.js document_start'ta kurdugu dinleyiciyle bir
       sonraki cikisi sessizce geciriyor. Yonlendirme OneNotes'un kendi
       istegidir, doktor veri kaybetmez: kart zaten ayni hastaya acilir. */
    // Eski (durmuş) kopyalar mesajlara cevap vermez; yalnız güncel kopya.
    if (!isCurrentInstance()) return false;
    if (message?.type === "onenotes-ping") {
      sendResponse({ok: true});
      return false;
    }
    // Yan panelden hasta seçildi: iş listesindeki "Göreve Git"e basılır. Sayfa
    // yeniden yüklenmez, COMED'in "Siteden çıkılsın mı?" sorusu hiç çıkmaz.
    if (message?.type === "onenotes-open-visit") {
      const row = WORKLIST_RE.test(location.pathname) ? rowForVisit(message.visitId) : null;
      const button = [...(row?.querySelectorAll("button") || [])]
        .find((item) => textOf(item) === "Göreve Git");
      if (!button) {
        sendResponse({ok: false});
        return false;
      }
      const selected = parseRow(row);
      if (selected) sessionStorage.setItem(SELECTED_PATIENT_KEY, JSON.stringify(selected));
      button.click();
      sendResponse({ok: true});
      return false;
    }
    if (message?.type === "onenotes-suppress-unload-prompt") {
      try {
        sessionStorage.setItem(SUPPRESS_RELOAD_PROMPT_KEY, String(Date.now()));
        sendResponse({ok: true});
      } catch (_) {
        sendResponse({ok: false});
      }
      return false;
    }
    return false;
  });

  const patientIdentityObserver = new MutationObserver(schedulePatientIdentitySync);
  patientIdentityObserver.observe(document.documentElement, {
    childList: true, subtree: true, characterData: true,
  });

  /* Eklenti yenilenince bu kopya sahipsiz kalır (chrome.runtime gider).
     Sahipsiz kopya çalışmayı sürdürürse yenisiyle aynı aktarımı ikinci kez
     yürütebilir; bu yüzden kendini durdurur. */
  function extensionAlive() {
    try {
      return Boolean(chrome.runtime?.id);
    } catch (_) {
      return false;
    }
  }

  let monitorTimer = null;
  function monitorTick() {
    if (!extensionAlive() || !isCurrentInstance()) {
      clearInterval(monitorTimer);
      patientIdentityObserver.disconnect();
      return;
    }
    // Arka plan bu kalp atışına bakarak sekmede çalışan bir kopya olup
    // olmadığına karar verir (bkz. background.js ensureComedScripts).
    document.documentElement.setAttribute(HEARTBEAT_ATTR, String(Date.now()));
    // COMED giriş ekranı: oturum kapandı, eski doktorun numarası kullanılmasın.
    if (COMED_AUTH_RE.test(location.pathname)) comedAuthScreen();
    else syncComedPersonnel();
    ensureBridgeVisible();
    try {
      chrome.runtime.sendMessage({type: "onenotes-dev-tick"}, () => void chrome.runtime.lastError);
      // Eklenti yalnız OneNotes oturumu açıkken bağlı kalır (arka plan 15 sn'de bir bakar).
      chrome.runtime.sendMessage({type: "onenotes-verify-session"}, () => void chrome.runtime.lastError);
    } catch (_) {
      // Arka plan uykudaysa bir sonraki turda yeniden denenir.
    }
    monitorRoute();
  }

  function devLog(text) {
    try {
      chrome.runtime.sendMessage({type: "onenotes-dev-log", text: String(text)}, () => void chrome.runtime.lastError);
    } catch (_) {
      // Arka plan yoksa sessiz geç.
    }
  }
  devLog(`içerik betiği başladı ${INSTANCE_TOKEN} ${location.pathname}`);
  // Sayfa açılışındaki (bu betikten önce giden) COMED isteklerinin izlerini iste.
  window.postMessage({source: "onenotes-comed-trace-replay-v4"}, location.origin);
  if (!COMED_AUTH_RE.test(location.pathname)) syncComedPersonnel();

  // Balon HER ZAMAN görünür (kullanıcı kuralı). Eskiden yalnız yeni bir durum
  // mesajında çiziliyordu; API aktarımından sonra kart yenilenince hiç
  // görünmüyordu. Yoksa (ilk açılış ya da COMED sayfayı yeniden çizip
  // sildiyse) son durumuyla yeniden çiz; monitorTick her turda bunu çağırır.
  function ensureBridgeVisible() {
    if (document.getElementById("onenotes-comed-bridge") || !document.body) return;
    const last = bridgeLogs().at(-1);
    if (last) renderBridgeStatus(last.text, last.state);
    else ensureBridgeBox();
  }
  if (!finishCardRefresh()) ensureBridgeVisible();

  /* Sayfa açılınca balon birkaç saniye bağlantıyı söyler: doktor eklentinin
     çalıştığını ve hangi OneNotes hesabıyla bağlı olduğunu görür. */
  function announceConnection() {
    try {
      chrome.storage.local.get(["token", "displayName", "username"], (saved) => {
        if (chrome.runtime.lastError || busy) return;
        const box = ensureBridgeBox();
        const orb = box.querySelector("[data-onenotes-log-orb]");
        if (!orb || orb.dataset.live === "1") return;
        const linked = Boolean(saved?.token);
        orb.querySelector("[data-onenotes-caption-text]").textContent =
          linked ? "OneNotes bağlı" : "OneNotes bağlanıyor";
        orb.querySelector("[data-onenotes-caption-sub]").textContent = linked
          ? `${saved.displayName || saved.username || "Doktor"} · iş listesi eşitleniyor`
          : "COMED oturumunuzla eşleşince kendiliğinden bağlanır; olmazsa eklenti simgesine basın";
        orb.style.background = linked
          ? "linear-gradient(135deg,#2b2b29,#0d0d0d)"
          : "linear-gradient(135deg,#d2514a,#a62b26)";
        orb.dataset.live = "1";
        clearTimeout(captionTimer);
        captionTimer = setTimeout(() => { orb.dataset.live = "0"; }, 6000);
      });
    } catch (_) {
      // Eklenti yenilendiyse bu kopya sahipsizdir; yenisi kendi duyurusunu yapar.
    }
  }
  function startBridge() {
    // Eklenti yenilenince bu sekmede daha önce okunan COMED doktoru geri yazılır
    // (yan panel iş listesini yeniden okumayı beklemeden açık oturumu bilsin).
    if (comedUserId && !COMED_AUTH_RE.test(location.pathname)) storeComedUser(comedUserId);
    setTimeout(announceConnection, 800);
    setTimeout(monitorTick, 1500);
    monitorTimer = setInterval(monitorTick, 5000);
  }

  try {
    chrome.storage.local.get([COMED_SITES_KEY], (value) => {
      if (chrome.runtime.lastError || !isCurrentInstance()) return;
      const site = (value?.[COMED_SITES_KEY] || []).find((item) => item.origin === location.origin);
      if (!site) return;
      comedApiHost = site.api_host || "";
      if (comedApiHost) document.documentElement.setAttribute(API_HOST_ATTR, comedApiHost);
      startBridge();
    });
  } catch (_) {
    // Eklenti yenilendiyse bu kopya sahipsizdir; yenisi kendini kurar.
  }
})();
