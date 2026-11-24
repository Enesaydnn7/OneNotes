/* ======= OneNotes ortak rapor gorunumu =======
   Yonetici (/admin) ve doktor (/doctor) panelleri ayni rapor
   render katmanini kullanir. Saf fonksiyonlar: veri alir, HTML dondurur. */
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const MISS = "belirtilmedi";
const isMiss = (v) => !v || String(v).trim().toLowerCase() === MISS;
// COMED'e yazılamayan kalem ve varsayılan değer işaretleri (sunucu: comed_view.py).
// Satır satır: çok satırlı alanda (fizik muayene + vital bulgular) yalnız ilgili satır boyanır.
const mark = (v) => String(v ?? "").split(/\n/).map(line => {
  const h = esc(line);
  if (line.includes("COMED'e yazılamadı")) return `<span class="comed-fail">${h}</span>`;
  if (line.includes("varsayılan değer")) return `<span class="comed-default">${h}</span>`;
  return h;
}).join("<br>");
const val = (v) => isMiss(v) ? `<span class="val-missing">belirtilmedi</span>` : mark(v);
const fmtNum = (n) => Number(n || 0).toLocaleString("tr-TR");
const fmtUsd = (c) => { c = Number(c || 0); const d = (c > 0 && c < 0.01) ? 6 : 4; return "$" + c.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); };

function comedStatusHTML(status) {
  const labels = {
    queued: ["Aktarım sırasında", "pending"], filling: ["Alanlar dolduruluyor", "pending"],
    ready_for_review: ["Aktarım bitti · genel doktor kontrolü gerekli", "review"],
    completed: ["COMED kaydı tamamlandı", "done"], failed: ["Aktarım başarısız", "failed"]
  };
  const item = labels[status] || ["Henüz aktarılmadı", "idle"];
  return `<small class="comed-inline-status ${item[1]}">${item[0]}</small>`;
}

function prepareAudioTimeline(audio) {
  const repairDuration = () => {
    if (audio.duration !== Infinity) return;
    const resetToStart = () => {
      audio.currentTime = 0;
    };
    audio.addEventListener("timeupdate", resetToStart, { once: true });
    audio.currentTime = Number.MAX_SAFE_INTEGER;
  };
  if (audio.readyState >= 1) repairDuration();
  else audio.addEventListener("loadedmetadata", repairDuration, { once: true });
  audio.load();
}

function bodyHTML(k, sekme) {
  if (sekme === "transkript") return `<div class="det-trans">${esc(k.transkript || "")}</div>`;
  if (sekme === "comed") return comedHTML(k);
  if (sekme === "hasta") return hastaHTML(k.hasta || {});
  if (sekme === "yonetim") return yonetimHTML(k.yonetim || {});
  return doktorHTML(k.doktor || {}, k.comed_sync);
}

/* Epikriz COMED'e giden veriden kurulduğunda üstte gösterilen özet: neyin
   yazılamadığı, neyin görüşmede olmadığı için varsayılanla doldurulduğu. */
function comedSyncHTML(s) {
  if (!s) return "";
  const kaynak = s.kaynak === "aktarım" ? "COMED'e aktarılan" : "COMED'e aktarılacak";
  const box = (cls, title, items) => items.length
    ? `<div class="comed-sync-box ${cls}"><b>${title} (${items.length})</b><ul>${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";
  const fail = (s.yazilamayan || []).map(x => `${x.bolum}: ${x.kalem} — ${x.neden}`);
  return `<div class="sec comed-sync">
    <div class="comed-sync-head"><i class="bi bi-link-45deg"></i> Bu rapor ${kaynak} bilgilerle aynıdır.</div>
    ${box("fail", "COMED'e yazılamayanlar", fail)}
    ${box("default", "Görüşmede geçmediği için varsayılan yazılanlar", s.varsayilan || [])}
    ${box("missing", "COMED'de doktorun tamamlaması gerekenler", s.eksik || [])}
    ${box("note", "COMED notları", s.notlar || [])}
  </div>`;
}

function comedHTML(k) {
  const d = k.comed || {};
  const hasDraft = Object.keys(d).length > 0;
  const patient = (k.metadata || {}).comed_patient || {};
  const transfer = k.comed_transfer || {};
  const debug = transfer.debug || {};
  const followups = transfer.followups || [];
  const required = followups.filter((f) => f.status === "eksik");
  const placeholders = followups.filter((f) => f.status === "yer tutucu");
  const diagnoses = d.diagnoses || [];
  const line = (label, value) => `<div class="comed-field"><span>${label}</span><b>${val(value)}</b></div>`;
  return `<div class="panel-body comed-draft">
    <div class="comed-draft-hero">
      <div><span class="eyebrow">SEÇİLİ HASTA</span><h3>${esc(patient.patient_name || "Hasta seçilmedi")}</h3>
      <p>${esc(patient.protocol_no || patient.visit_id || "")} · ${esc(patient.department || "")}</p></div>
      ${comedStatusHTML(transfer.status)}
    </div>
    ${!hasDraft ? `<div class="comed-warning"><i class="bi bi-info-circle"></i><div><b>COMED taslağı bulunmuyor</b><p>Bu kayıt COMED entegrasyonundan önce hazırlanmış. Yeni görüşmelerde alan taslağı analizle birlikte oluşturulur.</p></div></div>` : required.length ? `<div class="comed-warning"><i class="bi bi-exclamation-triangle"></i><div><b>${required.length} zorunlu alan eksik</b><p>Bu alanlar doktor tarafından COMED'de tamamlanmalıdır: ${required.map((f) => esc(`${f.section}: ${f.item}`)).join(", ")}</p></div></div>` : `<div class="comed-ok"><i class="bi bi-check-circle"></i> Zorunlu taslak alanları hazır.</div>`}
    ${placeholders.length ? `<div class="comed-warning"><i class="bi bi-pencil-square"></i><div><b>Görüşmede olmadığı için yer tutucu yazıldı (${placeholders.length})</b><p>COMED formu boş zorunlu alanla kaydedilemiyor. İmzalamadan önce gerçek değerleri girin: ${placeholders.map((f) => esc(`${f.section}: ${f.item}`)).join(", ")}</p></div></div>` : ""}
    ${comedTableHTML(k.comed_rows || [])}
    ${Object.keys(debug).length ? `<details class="comed-debug-wrap"><summary>Teknik aktarım ayrıntısı</summary>${comedDebugHTML(debug)}</details>` : ""}
    <div class="comed-review-note"><i class="bi bi-shield-check"></i><span>Otomatik imza kapalıdır. Alanlar COMED'e taşındıktan sonra doktor kontrol edip kaydeder.</span></div>
  </div>`;
}

/* Alan tablosu (sunucu: comed_view.rows): görüşmeden ne çıktı, COMED'de nereye
   yazıldı, zorunlu mu, değer görüşmeden mi varsayılan mı, aktarım sonucu ne. */
function comedTableHTML(rows) {
  if (!rows.length) return "";
  const count = (fn) => rows.filter(fn).length;
  const filled = rows.filter(r => r.deger);
  const chip = (cls, text) => `<span class="ct-chip ${cls}">${text}</span>`;
  const kaynak = {"görüşme": "ok", "varsayılan": "default", "eksik": "fail", "boş": "muted"};
  const durum = {"yazıldı": "ok", "zaten vardı": "info", "yazılamadı": "fail", "doktor girmeli": "fail",
                 "boş bırakıldı": "muted", "aktarılmadı": "muted", "rapor yok": "default"};
  const body = rows.map(r => `<tr class="${r.deger || r.kaynak === "eksik" ? "" : "ct-empty"}">
      <td><b>${esc(r.alan)}</b>${r.zorunlu ? ' <span class="ct-req" title="COMED zorunlu alan">zorunlu</span>' : ""}</td>
      <td>${r.deger ? esc(r.deger) : '<span class="val-missing">—</span>'}</td>
      <td>${chip(kaynak[r.kaynak] || "muted", esc(r.kaynak))}</td>
      <td>${esc(r.bolum)}<code>${esc(r.uc)}</code></td>
      <td>${chip(durum[r.durum] || "muted", esc(r.durum))}${r.neden ? `<small>${esc(r.neden)}</small>` : ""}</td>
    </tr>`).join("");
  return `<div class="sec"><div class="sec-title"><i class="bi bi-table"></i> Alan alan COMED aktarımı</div>
    <div class="ct-summary">
      ${chip("ok", `${count(r => r.kaynak === "görüşme" && r.deger)} alan görüşmeden`)}
      ${chip("default", `${count(r => r.kaynak === "varsayılan")} varsayılan`)}
      ${chip("fail", `${count(r => r.kaynak === "eksik" || r.durum === "yazılamadı")} eksik / yazılamadı`)}
      ${chip("muted", `${count(r => r.zorunlu)} zorunlu satır · ${filled.length} dolu`)}
    </div>
    <div class="ct-wrap"><table class="comed-table">
      <thead><tr><th>Alan</th><th>Görüşmeden çıkan değer</th><th>Kaynak</th><th>COMED'de nereye</th><th>Durum</th></tr></thead>
      <tbody>${body}</tbody></table></div></div>`;
}

function comedDebugHTML(debug) {
  if (!debug || !Object.keys(debug).length) return "";
  const postFields = debug.post?.fields || [];
  const extensionFields = (debug.extension?.fields || []).filter(x => x.status === "filled" || x.status === "saved");
  const notFound = (debug.extension?.fields || []).filter(x => x.status === "not_found" || x.status === "not_saved");
  const defaults = debug.fallback_fields || [];
  const chips = (items, cls) => items.length
    ? items.map(item => `<span class="comed-debug-chip ${cls}">${esc(typeof item === "string" ? item : item.field)}</span>`).join("")
    : '<span class="empty-mut">Yok</span>';
  return `<div class="comed-debug">
    <div class="comed-debug-head"><span><i class="bi bi-bug"></i> Aktarım debug</span><b>${esc(debug.mode || debug.stage || "hazırlanıyor")}</b></div>
    <div class="comed-debug-grid">
      <section><h4>POST ile giden</h4><div>${chips(postFields, "post")}</div></section>
      <section><h4>Eklentinin doldurduğu</h4><div>${chips(extensionFields, "extension")}</div></section>
      <section><h4>Operasyonel varsayılan</h4><div>${chips(defaults, "default")}</div></section>
      <section><h4>Bulunamayan / kaydedilemeyen</h4><div>${chips(notFound, "missing")}</div></section>
    </div>
    <p class="comed-debug-note">Sistem sorgusu alt belgesi: <b>${debug.extension?.system_inquiry_saved ? "kaydedildi" : "kaydedilmedi"}</b> · Otomatik imza: <b>kapalı</b></p>
  </div>`;
}
/* ---------- rapor görünümleri ---------- */
function hastaHTML(d) {
  const meds = (d.ilaclar || []).length
    ? d.ilaclar.map(m => `<div class="med"><i class="bi bi-capsule"></i><span>${esc(m)}</span></div>`).join("")
    : `<div class="empty-mut">İlaç önerisi belirtilmedi.</div>`;
  return `<div class="panel-body">
    <div class="sec"><div class="lead">${esc(d.ozet)}</div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-clipboard2-pulse"></i> Değerlendirme</div><div>${esc(d.tani)}</div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-check2-circle"></i> Yapmanız gerekenler</div>
      <ul class="checklist">${(d.yapilacaklar || []).map(x => `<li><i class="bi bi-check-lg"></i><span>${esc(x)}</span></li>`).join("")}</ul></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-capsule-pill"></i> İlaçlar</div>${meds}</div>
    <div class="sec"><div class="sec-title"><i class="bi bi-calendar-check"></i> Kontrol</div><div>${esc(d.kontrol)}</div></div>
    <div class="sec"><div class="note-soft">${esc(d.kapanis)}</div></div>
  </div>`;
}

function ozBox(t, ic, items, empty) {
  const l = (items || []).length
    ? `<ul>${items.map(x => `<li><i class="bi bi-dot"></i><span>${mark(x)}</span></li>`).join("")}</ul>`
    : `<div class="empty-mut">${empty}</div>`;
  return `<div class="oz-box"><div class="oz-t"><i class="bi bi-${ic}"></i> ${t}</div>${l}</div>`;
}

function doktorHTML(d, sync) {
  const e = d.epikriz || {}, k = d.koclugu || {}, oz = e.ozgecmis || {}, kn = e.kontrol || {};
  const meta = `<div class="meta-strip">
    <div class="meta-box"><div class="m-lbl">Görüşme tarihi</div><div class="m-val">${val(e.gorusmeTarihi)}</div></div>
    <div class="meta-box"><div class="m-lbl">Doktor</div><div class="m-val">${val(e.doktor)}</div></div>
    <div class="meta-box hl"><div class="m-lbl">Başlangıç</div><div class="m-val">${val(e.baslangic)}</div></div>
    <div class="meta-box hl"><div class="m-lbl">Ağrı skoru</div><div class="m-val">${val(e.agriSkoru)}</div></div></div>`;
  const fields = [["Şikayet", e.sikayet], ["Öykü", e.oyku], ["Fizik muayene", e.fizikMuayene]]
    .map(([l, v]) => `<div class="field"><div class="f-label">${l}</div><div class="f-val">${val(v)}</div></div>`).join("");
  const icdStr = (e.icd || []).map(c => String(c.aciklama || "").includes("COMED'e yazılamadı")
    ? `<span class="comed-fail">${esc(c.kod)} (COMED'e yazılamadı)</span>` : esc(c.kod)).filter(Boolean).join(", ");
  const kesinVar = !isMiss(e.kesinTani);
  const onT = isMiss(e.onTani) ? `<span class="val-missing">belirtilmedi</span>`
    : esc(e.onTani) + (icdStr && !kesinVar ? ` <span class="icd-inline">ICD-10: ${icdStr}</span>` : "");
  const kesinT = !kesinVar ? `<span class="val-missing">Görüşmede kesin tanı konmadı.</span>`
    : esc(e.kesinTani) + (icdStr ? ` <span class="icd-inline">ICD-10: ${icdStr}</span>` : "");
  const tedavi = (e.tedavi || []).length
    ? e.tedavi.map(x => `<div class="med"><i class="bi bi-capsule"></i><span>${mark(x)}</span></div>`).join("")
    : `<div class="empty-mut">Tedavi belirtilmedi.</div>`;
  const oneriler = (k.oneriler || []).map((o, index) => `<article class="coach-v2">
      <div class="coach-index">${index + 1}</div>
      <div class="coach-content"><div class="c-an"><span class="coach-label">GÖRÜŞME ANI</span><p>${esc(o.an)}</p></div>
      <div class="c-oneri"><i class="bi bi-lightbulb-fill"></i><div><span class="coach-label">ÖNERİ</span><p>${esc(o.oneri)}</p></div></div></div></article>`).join("");
  return `<div class="panel-body">
    ${comedSyncHTML(sync)}
    <div class="sec">${meta}</div>
    <div class="sec"><div class="sec-title"><i class="bi bi-file-earmark-medical"></i> Şikayet & öykü</div>${fields}</div>
    <div class="sec"><div class="sec-title"><i class="bi bi-person-lines-fill"></i> Özgeçmiş</div><div class="oz-grid">
      ${ozBox("Kronik hastalıklar", "heart-pulse", oz.kronik, "Belirtilmedi.")}
      ${ozBox("Ameliyatlar", "bandaid", oz.ameliyatlar, "Belirtilmedi.")}
      ${ozBox("Kullandığı ilaçlar", "capsule", oz.ilaclar, "Belirtilmedi.")}
      ${ozBox("Alerjiler", "exclamation-diamond", oz.alerji, "Belirtilmedi.")}
      ${ozBox("Alışkanlıklar", "cup-hot", oz.aliskanlik, "Belirtilmedi.")}</div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-people"></i> Soygeçmiş</div>
      ${(e.soygecmis || []).length ? `<ul class="checklist">${e.soygecmis.map(x => `<li><i class="bi bi-diagram-2"></i><span>${mark(x)}</span></li>`).join("")}</ul>` : `<div class="empty-mut">Belirtilmedi.</div>`}</div>
    <div class="sec"><div class="sec-title"><i class="bi bi-droplet-half"></i> Laboratuvar / tetkik</div>
      ${(e.lab || []).length ? `<ul class="checklist">${e.lab.map(x => `<li><i class="bi bi-droplet"></i><span>${mark(x)}</span></li>`).join("")}</ul>` : `<div class="empty-mut">Belirtilmedi.</div>`}</div>
    <div class="sec"><div class="sec-title"><i class="bi bi-clipboard2-pulse"></i> Tanılar</div>
      <div class="dx dx-on"><span class="dx-tag">Ön tanı</span><span>${onT}</span></div>
      <div class="dx dx-kesin ${kesinVar ? "" : "missing"}"><span class="dx-tag">Kesin tanı</span><span>${kesinT}</span></div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-capsule-pill"></i> Tedavi</div>${tedavi}</div>
    <div class="sec"><div class="sec-title"><i class="bi bi-signpost-2"></i> İzlem & plan</div><div>${val(e.plan)}</div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-calendar-check"></i> Kontrol</div>
      <div class="kontrol-box">
        <div class="k-line"><span class="k-lbl">Önerildi mi</span><span>${kn.onerildi === true ? "Evet" : kn.onerildi === false ? "Hayır" : "belirtilmedi"}</span></div>
        <div class="k-line"><span class="k-lbl">Zaman</span><span>${val(kn.zaman)}</span></div>
        <div class="k-line"><span class="k-lbl">Not</span><span>${val(kn.not)}</span></div></div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-hand-thumbs-up"></i> Güçlü yönler</div>
      <ul class="strong-list">${(k.guclu || []).map(x => `<li><i class="bi bi-check-circle-fill"></i><span>${esc(x)}</span></li>`).join("") || '<li class="empty-mut">—</li>'}</ul></div>
    <div class="sec communication-sec"><div class="communication-head"><span class="communication-icon"><i class="bi bi-chat-heart"></i></span><div><div class="sec-title">İletişim önerileri</div><p>Görüşmeden alınan somut, uygulanabilir gelişim notları</p></div></div>${oneriler || '<div class="empty-mut">Öneri yok.</div>'}</div>
  </div>`;
}

function yonetimHTML(d) {
  const g = d.guvenlik || {}, s = d.skor || {};
  const scoreTone = value => Number(value || 0) < 50 ? "score-low" : Number(value || 0) < 75 ? "score-mid" : "score-high";
  const durum = (g.durum || "temiz").toLowerCase();
  const dL = { temiz: "Temiz", dikkat: "Dikkat", sorun: "Sorun" }[durum] || g.durum || "—";
  const dI = { temiz: "shield-check", dikkat: "shield-exclamation", sorun: "shield-x" }[durum] || "shield";
  const bar = (l, v) => `<div class="bar-row"><span class="br-lbl">${l}</span>
    <div class="bar-track"><div class="bar-fill ${scoreTone(v)}" style="width:${Math.round(v || 0)}%"></div></div>
    <span class="br-val">${Math.round(v || 0)}</span></div>`;
  const risk = (d.risk || "yok").toLowerCase();
  const rI = { yok: "check-circle", "düşük": "info-circle", orta: "exclamation-triangle", "yüksek": "exclamation-octagon" }[risk] || "info-circle";
  return `<div class="panel-body">
    <div class="sec"><div class="sec-title"><i class="bi bi-shield"></i> Güvenlik / üslup</div>
      <div class="status s-${durum}"><i class="bi bi-${dI}"></i> ${esc(dL)}</div>
      <div style="margin-top:12px">
        <div class="lang-line"><span class="ll-tag">Hasta</span><span>${esc(g.hasta)}</span></div>
        <div class="lang-line"><span class="ll-tag">Doktor</span><span>${esc(g.doktor)}</span></div></div>
      <div style="margin-top:10px">${(g.tespitler || []).length
        ? `<ul class="checklist">${g.tespitler.map(t => `<li><i class="bi bi-exclamation-circle" style="color:var(--bad)"></i><span>${esc(t)}</span></li>`).join("")}</ul>`
        : `<div class="empty-mut">Uygunsuz / argo ifade saptanmadı.</div>`}</div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-speedometer2"></i> Doktor skoru <span class="scale">(0-100)</span></div>
      <div class="score-top"><div class="score-big ${scoreTone(s.genel)}"><div class="sb-num">${Math.round(s.genel || 0)}</div><div class="sb-lbl">GENEL</div></div>
        <div class="score-bars">${bar("Empati", s.empati)}${bar("Netlik", s.netlik)}${bar("Dinleme", s.dinleme)}${bar("Verimlilik", s.verimlilik)}</div></div>
      ${d.verimlilikNotu ? `<div class="vr-note"><i class="bi bi-stopwatch"></i> <strong>Verimlilik notu:</strong> ${esc(d.verimlilikNotu)}</div>` : ""}</div>
    <div class="sec"><div class="sec-title"><i class="bi bi-clipboard2-data"></i> Genel değerlendirme</div><div>${esc(d.degerlendirme)}</div></div>
    <div class="sec"><div class="sec-title"><i class="bi bi-flag"></i> Risk bayrağı</div>
      <div class="risk risk-${risk}"><i class="bi bi-${rI}"></i> <strong>${esc((d.risk || "yok").toUpperCase())}</strong></div></div>
  </div>`;
}
