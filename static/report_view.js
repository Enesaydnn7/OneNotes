/* ======= OneNotes ortak rapor gorunumu =======
   Yonetici (/admin) ve doktor (/doctor) panelleri ayni rapor
   render katmanini kullanir. Saf fonksiyonlar: veri alir, HTML dondurur. */
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
// Bağlantı yalnız https COMED adresi olabilir ("javascript:" vb. çizilmez).
const safeComedUrl = (u) => {
  try { const url = new URL(String(u || "")); return url.protocol === "https:" ? url.href : ""; }
  catch (_) { return ""; }
};
const MISS = "belirtilmedi";
// API uçları ve teknik aktarım ayrıntısı yalnız yönetici panelinde; doktor görmez.
const TECH = typeof location !== "undefined" && !location.pathname.startsWith("/doctor");
const isMiss = (v) => !v || String(v).trim().toLowerCase() === MISS;
// COMED'e yazılamayan kalem ve varsayılan değer işaretleri (sunucu: comed_view.py).
// Satır satır: çok satırlı alanda (fizik muayene + vital bulgular) yalnız ilgili satır boyanır.
const mark = (v) => String(v ?? "").split(/\n/).map(line => {
  const h = esc(line);
  if (line.includes("COMED'e yazılamadı")) return `<span class="comed-fail">${h}</span>`;
  if (line.includes("AI doldurdu")) return `<span class="comed-ai">${h}</span>`;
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
    completed: ["COMED kaydı tamamlandı", "done"], failed: ["Aktarım başarısız", "failed"],
    // Doktor aktarılanları COMED kartından silip kaydetti (eskiden "Henüz aktarılmadı" görünüyordu).
    removed: ["Aktarılanlar COMED kartından silinmiş · yeniden aktarabilirsiniz", "idle"]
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

/* ======= Ses oynatıcı (YouTube benzeri) =======
   Tarayıcının çıplak <audio> denetimi yerine tek satırlık oynatıcı: büyük
   oynat düğmesi, 10 sn geri/ileri, sürüklenebilir zaman çubuğu (üzerine
   gelince o anın saati), hız (0.75×–2×, tarayıcıda hatırlanır) ve ses.
   Motor yine <audio>; HTTP Range ile atlama sunucuda destekli. Klavye:
   boşluk/K oynat, ←/→ 5 sn, J/L 10 sn. Aynı anda tek oynatıcı çalar. */
const NP_SPEEDS = [0.75, 1, 1.25, 1.5, 1.75, 2];
const NP_SPEED_KEY = "onenotes-audio-speed";
const NP_ICON = {
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg>',
  pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h3.6v14H7zM13.4 5H17v14h-3.6z" fill="currentColor"/></svg>',
  back: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5V2L7 6l5 4V7a5.5 5.5 0 1 1-5.5 5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><text x="12" y="16.2" text-anchor="middle" font-size="6.4" font-weight="700" fill="currentColor">10</text></svg>',
  fwd: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5V2l5 4-5 4V7a5.5 5.5 0 1 0 5.5 5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><text x="12" y="16.2" text-anchor="middle" font-size="6.4" font-weight="700" fill="currentColor">10</text></svg>',
  vol: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  mute: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/><path d="M16 9.5l5 5M21 9.5l-5 5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
};

function npTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "--:--";
  const s = Math.floor(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
}

function npSavedSpeed() {
  try { return NP_SPEEDS.includes(Number(localStorage.getItem(NP_SPEED_KEY))) ? Number(localStorage.getItem(NP_SPEED_KEY)) : 1; }
  catch (_) { return 1; }
}

// Oynatıcının dışına tıklanınca açık hız menüleri kapanır (tek dinleyici).
document.addEventListener("click", (event) => {
  document.querySelectorAll(".np-player.menu-open").forEach((player) => {
    if (player.contains(event.target)) return;
    player.classList.remove("menu-open");
    player.querySelector(".np-speed")?.setAttribute("aria-expanded", "false");
  });
});

function createAudioPlayer(src) {
  const root = document.createElement("div");
  root.className = "np-player";
  root.dataset.src = src;
  root.tabIndex = 0;
  root.setAttribute("role", "group");
  root.setAttribute("aria-label", "Görüşme ses kaydı oynatıcısı");
  root.innerHTML = `
    <audio preload="metadata"></audio>
    <button type="button" class="np-btn np-play" aria-label="Oynat" title="Oynat (boşluk)">${NP_ICON.play}</button>
    <button type="button" class="np-btn np-skip" data-skip="-10" aria-label="10 saniye geri" title="10 sn geri (J)">${NP_ICON.back}</button>
    <button type="button" class="np-btn np-skip" data-skip="10" aria-label="10 saniye ileri" title="10 sn ileri (L)">${NP_ICON.fwd}</button>
    <span class="np-time"><b class="np-cur">0:00</b><span class="np-sep">/</span><span class="np-dur">--:--</span></span>
    <div class="np-track" role="slider" tabindex="-1" aria-label="Kayıt konumu" aria-valuemin="0" aria-valuenow="0">
      <div class="np-rail"><div class="np-buffer"></div><div class="np-fill"></div></div>
      <div class="np-thumb"></div>
      <div class="np-tip" aria-hidden="true">0:00</div>
    </div>
    <div class="np-speed-wrap">
      <button type="button" class="np-btn np-speed" aria-haspopup="menu" aria-expanded="false" title="Oynatma hızı">1×</button>
      <div class="np-menu" role="menu">${NP_SPEEDS.map((s) =>
        `<button type="button" role="menuitemradio" data-speed="${s}">${String(s).replace(".", ",")}×</button>`).join("")}</div>
    </div>
    <div class="np-vol-wrap">
      <button type="button" class="np-btn np-mute" aria-label="Sesi kapat" title="Ses">${NP_ICON.vol}</button>
      <input class="np-vol" type="range" min="0" max="1" step="0.05" value="1" aria-label="Ses düzeyi">
    </div>`;
  const audio = root.querySelector("audio");
  const $p = (sel) => root.querySelector(sel);
  const track = $p(".np-track");
  let dragging = false;

  const duration = () => (Number.isFinite(audio.duration) ? audio.duration : 0);
  const speedLabel = (speed) => {
    $p(".np-speed").textContent = `${String(speed).replace(".", ",")}×`;
    root.querySelectorAll("[data-speed]").forEach((b) => b.setAttribute("aria-checked", String(Number(b.dataset.speed) === speed)));
  };
  const setSpeed = (speed) => {
    audio.playbackRate = speed;
    speedLabel(speed);
  };
  const paint = (time = audio.currentTime) => {
    const total = duration();
    const pct = total ? Math.min(100, (time / total) * 100) : 0;
    $p(".np-fill").style.width = `${pct}%`;
    $p(".np-thumb").style.left = `${pct}%`;
    $p(".np-cur").textContent = npTime(time);
    $p(".np-dur").textContent = npTime(total || NaN);
    track.setAttribute("aria-valuenow", String(Math.round(time)));
    track.setAttribute("aria-valuemax", String(Math.round(total)));
    track.setAttribute("aria-valuetext", `${npTime(time)} / ${npTime(total || NaN)}`);
    if (audio.buffered.length && total) {
      $p(".np-buffer").style.width = `${Math.min(100, (audio.buffered.end(audio.buffered.length - 1) / total) * 100)}%`;
    }
  };
  const syncPlay = () => {
    const playing = !audio.paused && !audio.ended;
    root.classList.toggle("playing", playing);
    $p(".np-play").innerHTML = playing ? NP_ICON.pause : NP_ICON.play;
    $p(".np-play").setAttribute("aria-label", playing ? "Duraklat" : "Oynat");
    $p(".np-play").title = playing ? "Duraklat (boşluk)" : "Oynat (boşluk)";
  };
  const seekTo = (time) => {
    const total = duration();
    if (!total) return;
    audio.currentTime = Math.max(0, Math.min(total - 0.05, time));
    paint();
  };
  const timeAt = (clientX) => {
    const rect = track.getBoundingClientRect();
    return Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)) * duration();
  };
  const toggle = () => {
    if (audio.paused || audio.ended) {
      // Aynı anda tek kayıt çalsın.
      document.querySelectorAll(".np-player audio").forEach((other) => { if (other !== audio) other.pause(); });
      audio.play().catch(() => {});
    } else {
      audio.pause();
    }
  };

  $p(".np-play").addEventListener("click", toggle);
  root.querySelectorAll(".np-skip").forEach((button) =>
    button.addEventListener("click", () => seekTo(audio.currentTime + Number(button.dataset.skip))));
  track.addEventListener("pointerdown", (event) => {
    if (!duration()) return;
    dragging = true;
    track.setPointerCapture?.(event.pointerId);
    root.classList.add("seeking");
    paint(timeAt(event.clientX));
  });
  track.addEventListener("pointermove", (event) => {
    const time = timeAt(event.clientX);
    const tip = $p(".np-tip");
    tip.textContent = npTime(time);
    tip.style.left = `${duration() ? (time / duration()) * 100 : 0}%`;
    if (dragging) paint(time);
  });
  const endDrag = (event) => {
    if (!dragging) return;
    dragging = false;
    root.classList.remove("seeking");
    seekTo(timeAt(event.clientX));
  };
  track.addEventListener("pointerup", endDrag);
  track.addEventListener("pointercancel", () => { dragging = false; root.classList.remove("seeking"); });

  const speedBtn = $p(".np-speed");
  const closeMenu = () => { root.classList.remove("menu-open"); speedBtn.setAttribute("aria-expanded", "false"); };
  speedBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    const open = !root.classList.contains("menu-open");
    root.classList.toggle("menu-open", open);
    speedBtn.setAttribute("aria-expanded", String(open));
  });
  $p(".np-menu").addEventListener("click", (event) => {
    const item = event.target.closest("[data-speed]");
    if (!item) return;
    const speed = Number(item.dataset.speed);
    setSpeed(speed);
    try { localStorage.setItem(NP_SPEED_KEY, String(speed)); } catch (_) { /* gizli pencere */ }
    closeMenu();
  });

  const vol = $p(".np-vol");
  const syncVol = () => {
    const muted = audio.muted || audio.volume === 0;
    $p(".np-mute").innerHTML = muted ? NP_ICON.mute : NP_ICON.vol;
    $p(".np-mute").setAttribute("aria-label", muted ? "Sesi aç" : "Sesi kapat");
    vol.value = audio.muted ? 0 : audio.volume;
    vol.style.setProperty("--v", `${(audio.muted ? 0 : audio.volume) * 100}%`);
  };
  $p(".np-mute").addEventListener("click", () => {
    if (audio.muted || audio.volume === 0) { audio.muted = false; if (!audio.volume) audio.volume = 1; }
    else audio.muted = true;
  });
  vol.addEventListener("input", () => { audio.muted = false; audio.volume = Number(vol.value); });

  root.addEventListener("keydown", (event) => {
    if (event.target.closest(".np-menu") || event.target === vol) return;
    const key = event.key.toLowerCase();
    const step = {arrowleft: -5, arrowright: 5, j: -10, l: 10}[key];
    if (key === " " || key === "k") { event.preventDefault(); toggle(); }
    else if (step) { event.preventDefault(); seekTo(audio.currentTime + step); }
    else if (key === "escape") closeMenu();
  });

  ["play", "pause", "ended"].forEach((name) => audio.addEventListener(name, syncPlay));
  ["timeupdate", "durationchange", "loadedmetadata", "progress", "seeked"].forEach((name) =>
    audio.addEventListener(name, () => { if (!dragging) paint(); }));
  audio.addEventListener("volumechange", syncVol);
  audio.addEventListener("ratechange", () => speedLabel(audio.playbackRate));
  audio.addEventListener("error", () => { root.classList.add("np-error"); $p(".np-dur").textContent = "yüklenemedi"; });

  audio.src = src;
  setSpeed(npSavedSpeed());
  // Hız, kaynak yüklenince tarayıcıca 1'e dönebiliyor; seçimi koru.
  audio.addEventListener("loadedmetadata", () => { audio.playbackRate = npSavedSpeed(); }, { once: true });
  syncVol();
  prepareAudioTimeline(audio);
  return root;
}

function bodyHTML(k, sekme) {
  if (sekme === "transkript") return `<div class="det-trans">${esc(k.transkript || "")}</div>`;
  if (sekme === "comed") return comedHTML(k);
  if (sekme === "hasta") return hastaHTML(k.hasta || {});
  if (sekme === "yonetim") return yonetimHTML(k.yonetim || {});
  return doktorHTML(k.doktor || {}, k.comed_sync);
}

/* Epikriz COMED'e giden veriden kurulduğunda üstte gösterilen özet: neyin
   yazılamadığı, hangi zorunlu alanı görüşmede geçmediği için AI'nin doldurduğu. */
function comedSyncHTML(s) {
  if (!s) return "";
  const kaynak = s.kaynak === "aktarım" ? "COMED'e aktarılan" : "COMED'e aktarılacak";
  const box = (cls, title, items) => items.length
    ? `<div class="comed-sync-box ${cls}"><b>${title} (${items.length})</b><ul>${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";
  const fail = (s.yazilamayan || []).map(x => `${x.bolum}: ${x.kalem} — ${x.neden}`);
  return `<div class="sec comed-sync">
    <div class="comed-sync-head"><i class="bi bi-link-45deg"></i> Bu rapor ${kaynak} bilgilerle aynıdır.</div>
    ${box("fail", "COMED'e yazılamayanlar", fail)}
    ${box("ai", "Görüşmede geçmedi, AI doldurdu · kontrol edin", s.ai || [])}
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
  const inferred = followups.filter((f) => f.status === "ai");
  const diagnoses = d.diagnoses || [];
  const line = (label, value) => `<div class="comed-field"><span>${label}</span><b>${val(value)}</b></div>`;
  return `<div class="panel-body comed-draft">
    <div class="comed-draft-hero">
      <div><span class="eyebrow">SEÇİLİ HASTA</span><h3>${esc(patient.patient_name || "Hasta seçilmedi")}</h3>
      <p>${esc(patient.protocol_no || patient.visit_id || "")} · ${esc(patient.department || "")}</p></div>
      ${comedStatusHTML(transfer.status)}
    </div>
    ${!hasDraft ? `<div class="comed-warning"><i class="bi bi-info-circle"></i><div><b>COMED taslağı bulunmuyor</b><p>Bu kayıt COMED entegrasyonundan önce hazırlanmış. Yeni görüşmelerde alan taslağı analizle birlikte oluşturulur.</p></div></div>` : required.length ? `<div class="comed-warning"><i class="bi bi-exclamation-triangle"></i><div><b>${required.length} zorunlu alan eksik</b><p>Bu alanlar doktor tarafından COMED'de tamamlanmalıdır: ${required.map((f) => esc(`${f.section}: ${f.item}`)).join(", ")}</p></div></div>` : `<div class="comed-ok"><i class="bi bi-check-circle"></i> Zorunlu taslak alanları hazır.</div>`}
    ${inferred.length ? `<div class="comed-warning ai"><i class="bi bi-stars"></i><div><b>AI doldurdu, kontrol edin (${inferred.length})</b><p>Bu zorunlu alanlar görüşmede açıkça geçmedi; AI görüşmeden çıkardı. İmzalamadan önce kartta bakın: ${inferred.map((f) => esc(`${f.section}: ${f.item}`)).join(" · ")}</p></div></div>` : ""}
    ${comedTableHTML(k.comed_rows || [])}
    ${TECH && Object.keys(debug).length ? `<details class="comed-debug-wrap"><summary>Teknik aktarım ayrıntısı</summary>${comedDebugHTML(debug)}</details>` : ""}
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
  const kaynak = {"görüşme": "ok", "AI çıkarımı": "ai", "varsayılan": "default", "eksik": "fail", "boş": "muted"};
  const durum = {"yazıldı": "ok", "zaten vardı": "info", "yazılamadı": "fail", "doktor girmeli": "fail",
                 "boş bırakıldı": "muted", "aktarılmadı": "muted", "rapor yok": "default"};
  const body = rows.map(r => `<tr class="${r.deger || r.kaynak === "eksik" ? "" : "ct-empty"}">
      <td><b>${esc(r.alan)}</b>${r.zorunlu ? ' <span class="ct-req" title="COMED zorunlu alan">zorunlu</span>' : ""}</td>
      <td>${r.deger ? esc(r.deger) : '<span class="val-missing">—</span>'}</td>
      <td>${chip(kaynak[r.kaynak] || "muted", esc(r.kaynak))}</td>
      <td>${esc(r.bolum)}${TECH ? `<code>${esc(r.uc)}</code>` : ""}</td>
      <td>${chip(durum[r.durum] || "muted", esc(r.durum))}${r.neden ? `<small>${esc(r.neden)}</small>` : ""}</td>
    </tr>`).join("");
  return `<div class="sec"><div class="sec-title"><i class="bi bi-table"></i> Alan alan COMED aktarımı</div>
    <div class="ct-summary">
      ${chip("ok", `${count(r => r.kaynak === "görüşme" && r.deger)} alan görüşmeden`)}
      ${chip("ai", `${count(r => r.kaynak === "AI çıkarımı")} AI doldurdu`)}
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
