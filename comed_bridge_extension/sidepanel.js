/* OneNotes yan paneli: COMED'in yanında doktor paneli.

   Eklenti simgesine basınca açılır (eski açılır pencerenin yerine).
     - COMED iş listesindeyken: doktorun hastaları (sunucuda eşitlenmiş iş
       listesi); hastaya tıklayınca COMED kartı açılır.
     - Hasta kartındayken: o hastanın görüşmesi buradan kaydedilir, analiz
       edilir ve "Formu doldur" ile karta yazdırılır. Kartı dolduran yine
       COMED sayfasındaki köprüdür (content.js); Kaydet ve İmzala doktordadır.
   Sunucu adresi config.js'ten gelir. */
"use strict";

// comedSites: eklentinin çalıştığı COMED adresleri (Yönetim Merkezi > Eklenti
// ayarları); arka plan sunucudan alıp depoya yazar.
const SAVED_KEYS = ["apiBase", "username", "displayName", "hospitalName", "comedWebBase", "token", "comedSites",
  "comedSessionUsers"];
const CARD_PATH_RE = /\/hasta-tibbi-karti\/(\d+)\/patient-clinical-card/;
const SIGNAL_THRESHOLD = 0.006;      // doktor panelindeki sessizlik eşiği
const JOB_POLL_MS = 2500;
const JOB_LIMIT_MS = 20 * 60 * 1000;
const REFRESH_MS = 10000;
const LOCK_CHECK_MS = 60000;
const TRANSFER_POLL_MS = 3000;
const CARD_RECHECK_MS = 5000;
const PATIENT_FIELDS = ["visit_id", "clinical_card_id", "patient_id", "patient_name", "patient_no",
  "protocol_no", "department", "doctor_name", "task", "status", "clinical_card_url"];
const TRANSFER_TEXT = {
  queued: ["Sırada — kart açılınca dolar", "run"],
  filling: ["COMED kartı dolduruluyor", "run"],
  ready_for_review: ["Karta yazıldı", "ok"],
  completed: ["COMED kaydı tamam", "ok"],
  failed: ["Aktarım başarısız", "bad"],
  removed: ["Karttan silinmiş", ""],
};

// Düğme simgeleri (satır içi SVG; dış dosya yok).
const ICON = {
  form: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4h6l1 2h3v15H5V6h3z"/><path d="M9 12l2 2 4-4"/></svg>',
  redo: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/></svg>',
};

// Gölge fare hızı: üst çubuktaki düğme (kaplumbağa = normal, tavşan = hızlı).
// Ayarlar sayfasıyla aynı değeri kullanır (chrome.storage.local.ghostSpeed).
const SPEED_UI = {
  slow: {icon: "🐢", label: "Yavaş", next: "fast"},
  normal: {icon: "🐢", label: "Normal", next: "fast"},
  fast: {icon: "🐇", label: "Hızlı", next: "normal"},
};

const $ = (id) => document.getElementById(id);
let saved = {};
// İlk okumada "değişti" sayılsın diye boş başlar.
let page = {kind: "", tabId: null, visitId: "", host: "", url: "", comed: "", comedTabId: null, permission: null};
let showList = false;          // kart açıkken doktor iş listesine döndü mü
let data = {worklist: [], records: [], webBase: ""};
let lock = {host: "", allowed: true, message: "", checkedAt: 0};
let refreshTimer = null;
let recheckFor = "";
let toastTimer = null;
const watching = new Set();    // izlenen aktarımlar
const rec = {
  state: "idle",               // idle | recording | paused | uploading | transcribing | analyzing | error
  patient: null, media: null, stream: null, chunks: [], blob: null, filename: "",
  transcription: null, startedAt: 0, timer: null, peak: null, meterFrame: null, meterLive: false,
  audioCtx: null, progress: "", error: "", lost: false, cancelled: false,
  pausedAt: 0, pausedTotal: 0,  // duraklatılan süre saate eklenmez
};

$("ext-version").textContent = `v${chrome.runtime.getManifest().version}`;

// ------------------------------------------------------------ yardımcılar
function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]));
}

function toast(message, bad = false) {
  const box = $("toast");
  box.textContent = message;
  box.className = `sp-toast${bad ? " bad" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.add("hidden"), bad ? 7000 : 4500);
}

function initials(name) {
  const words = String(name || "").replace(/(prof|doç|dr|uzm)\.?/gi, "").trim().split(/\s+/).filter(Boolean);
  return (words.slice(0, 1).concat(words.slice(-1)).map((w) => w[0]).join("") || "?").toLocaleUpperCase("tr-TR");
}

function fmtTime(value) {
  const text = String(value || "").replace("T", " ");
  return text.slice(8, 10) && text.slice(5, 7) ? `${text.slice(8, 10)}.${text.slice(5, 7)} ${text.slice(11, 16)}` : text;
}

function parsedUrl(value) {
  try { return new URL(value); } catch (_) { return null; }
}

function comedSiteFor(url) {
  if (!url || url.protocol !== "https:") return null;
  return (saved.comedSites || []).find((site) => site.origin === url.origin) || null;
}

function patientJson(p) {
  const out = {};
  for (const key of PATIENT_FIELDS) out[key] = String((p && p[key]) == null ? "" : p[key]);
  return out;
}

function sendMessage(message) {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage(message, (response) => {
        void chrome.runtime.lastError;
        resolve(response || {ok: false, error: "Eklenti yanıt vermedi"});
      });
    } catch (error) {
      resolve({ok: false, error: error.message});
    }
  });
}

// ------------------------------------------------------------ sunucu
function apiBase() {
  return (saved.apiBase || ONENOTES_API).replace(/\/$/, "");
}

async function api(path, options = {}) {
  // Kayıt, başladığı hesabın anahtarıyla gönderilir (kayıt sürerken hesap değişse de).
  const token = options.token || saved.token;
  if (!token) throw new Error("Önce giriş yapın.");
  const headers = {Accept: "application/json", Authorization: `Bearer ${token}`, ...(options.headers || {})};
  if (typeof options.body === "string") headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(`${apiBase()}${path}`, {method: options.method || "GET", body: options.body, headers});
  } catch (_) {
    throw new Error("OneNotes sunucusuna ulaşılamadı.");
  }
  if (response.status === 401) {
    await chrome.storage.local.remove("token");
    throw new Error("Oturum sona erdi. Tekrar giriş yapın.");
  }
  if (options.raw) return response;
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || payload.error || `HTTP ${response.status}`);
  return payload;
}

// ------------------------------------------------------------ giriş
function loginStatus(text, kind = "") {
  $("login-status").textContent = text;
  $("login-status").className = `sp-note ${kind}`;
}

function passwordStep(show) {
  $("password-row").classList.toggle("hidden", !show);
  if (!show) $("password").value = "";
}

async function login() {
  const username = $("user").value.trim();
  const password = $("password").value;
  if (!username) return loginStatus("E-posta adresinizi girin.", "bad");
  if ($("password-row").classList.contains("hidden")) {
    // Önce nasıl gireceğine bak: kurum e-postası Microsoft'a, şifreli hesap şifreye.
    let method = "password";
    let info = {};
    try {
      info = await fetch(`${ONENOTES_API}/api/v1/mobile/auth/method?username=${encodeURIComponent(username)}`)
        .then((r) => r.json());
      method = info.method;
    } catch (_) {
      // Sunucuya sorulamazsa şifreli girişle devam edilir.
    }
    if (method === "microsoft") return msLogin();
    // Şifreli giriş kapalı (sunucu "kayitsiz" der): şifre kutusu açılmaz.
    if (method === "kayitsiz") {
      return loginStatus("Bu e-posta OneNotes'a kayıtlı değil. Hastane yöneticinizle görüşün.", "bad");
    }
    passwordStep(true);
    // Kurumsal (LDAP) hastane: şifre hastanenin bilgisayar şifresidir, OneNotes'unki değil.
    $("password-label").textContent = info.password_label || "Şifre";
    $("password").focus();
    return loginStatus(method === "ldap" ? info.message || "" : "");
  }
  if (!password) return loginStatus("Şifrenizi girin.", "bad");
  $("connect").disabled = true;
  loginStatus("Giriş yapılıyor…");
  try {
    const response = await fetch(`${ONENOTES_API}/api/v1/mobile/auth/login`, {
      method: "POST",
      headers: {"Content-Type": "application/json", Accept: "application/json"},
      body: JSON.stringify({username, password, client_type: "extension"}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || "Giriş başarısız");
    if (!payload.user || payload.user.role !== "doctor") throw new Error("Eklentiye doktor hesabıyla giriş yapın");
    await chrome.storage.local.set({
      apiBase: ONENOTES_API,
      username: payload.user.username || username,
      displayName: payload.user.display_name || username,
      hospitalName: (payload.user.hospital && payload.user.hospital.name) || "",
      comedWebBase: (payload.user.hospital && payload.user.hospital.comed_web_base) || "",
      token: payload.access_token,
    });
    $("password").value = "";
    loginStatus("");
  } catch (error) {
    loginStatus(error.message === "Failed to fetch" ? "OneNotes sunucusuna ulaşılamadı." : error.message, "bad");
  } finally {
    $("connect").disabled = false;
  }
}

/* ---- Şifresiz giriş ----
   Panel açılınca (ve COMED'e girilince, bkz. background.js autoLogin) eklenti
   Microsoft kurum hesabıyla SESSİZCE bağlanmayı dener. Microsoft'ta açık
   oturum yoksa tek düğme kalır; düğme Chrome'un kimlik penceresini açar,
   şifreyi Microsoft'un kendi sayfası sorar. */
let autoTried = false;
let ssoAvailable = true;

function autoStatus(text, busy = true) {
  $("auto-status").classList.toggle("hidden", !text);
  $("auto-status").classList.toggle("idle", !busy);
  $("auto-text").textContent = text || "";
}

const AUTO_ERRORS = {
  interaction_required: "Henüz bağlanmadı. “OneNotes'a giriş yap”a basıp kurum hesabınızla girin; bu panel kendiliğinden bağlanır.",
  login_required: "Henüz bağlanmadı. “OneNotes'a giriş yap”a basıp kurum hesabınızla girin; bu panel kendiliğinden bağlanır.",
  account_selection_required: "Birden çok Microsoft hesabı açık. Aşağıdan hesabınızı seçin.",
  cancelled: "Giriş penceresi kapatıldı.",
  unsupported: "Bu Chrome sürümü şifresiz girişi desteklemiyor; Chrome'u güncelleyin.",
};

async function msLogin(interactive = true) {
  $("ms-login").disabled = true;
  loginStatus("");
  autoStatus(interactive ? "Microsoft girişi açılıyor…" : "COMED oturumunuzla bağlanılıyor…");
  const result = await sendMessage({type: "onenotes-auto-login", interactive, reason: interactive ? "düğme" : "panel"});
  $("ms-login").disabled = false;
  if (result.ok) {
    autoStatus("");
    return;
  }
  autoStatus("");
  if (result.throttled && !interactive) return;
  const message = AUTO_ERRORS[result.code] || result.error || "Giriş tamamlanamadı.";
  loginStatus(message, ["interaction_required", "login_required", "cancelled"].includes(result.code) ? "" : "bad");
}

async function checkSso() {
  try {
    const health = await fetch(`${apiBase()}/api/v1/mobile/health`).then((r) => r.json());
    ssoAvailable = (health.sso || []).includes("microsoft");
  } catch (_) {
    ssoAvailable = true;
  }
  // Giriş düğmesi her zaman doktor paneline gider (kurum hesabı ya da şifre orada).
}

function maybeAutoLogin() {
  if (saved.token || autoTried) return;
  autoTried = true;
  // Önce doktor panelinin açık oturumu, sonra sessiz kurum girişi (background.js autoLogin).
  checkSso().then(() => msLogin(false));
  // Panel açık kaldıkça doktor paneli oturumu birkaç saniyede bir yoklanır: doktor
  // başka sekmede OneNotes'a girince bu panel sessizce bağlanır (yeniden açmaya gerek yok).
  const poll = setInterval(async () => {
    if (saved.token) return clearInterval(poll);
    if (document.hidden) return;
    await sendMessage({type: "onenotes-auto-login", interactive: false, reason: "yoklama"});
  }, 4000);
}

// Bağlıyken: OneNotes'tan çıkış yapıldıysa eklenti de çıkar (panel açılınca hemen, sonra 10 sn'de bir).
sendMessage({type: "onenotes-verify-session", force: true});
setInterval(() => {
  if (saved.token && !document.hidden) sendMessage({type: "onenotes-verify-session"});
}, 10000);

// Giriş doktor panelinde yapılır (kurum hesabı ya da şifre); panel açılınca
// eklenti o oturuma kendiliğinden bağlanır (doctor_bridge.js, background linkFromPanelSession).
$("ms-login").addEventListener("click", () => {
  chrome.tabs.create({url: `${apiBase()}/doctor/login`});
  loginStatus("Açılan sekmede giriş yapın; bu panel kendiliğinden bağlanır.");
});
$("open-settings").addEventListener("click", () => chrome.runtime.openOptionsPage());

async function renderSpeed() {
  let saved = {};
  try { saved = await chrome.storage.local.get(["ghostSpeed", "ghostCursor"]); } catch (_) { /* ilk açılış */ }
  const speed = SPEED_UI[saved.ghostSpeed] ? saved.ghostSpeed : "normal";
  const ui = SPEED_UI[speed];
  const off = saved.ghostCursor === false;
  const button = $("ghost-speed");
  button.querySelector(".sp-speed-ico").textContent = ui.icon;
  button.dataset.speed = speed;
  button.classList.toggle("off", off);
  const tip = off
    ? "Gölge fare kapalı · Ayarlar'dan açılır"
    : `Gölge fare hızı: ${ui.label} · tıklayınca ${SPEED_UI[ui.next].label}`;
  $("ghost-speed-tip").textContent = tip;
  button.setAttribute("aria-label", tip);
}

$("ghost-speed").addEventListener("click", async () => {
  const current = $("ghost-speed").dataset.speed || "normal";
  const next = (SPEED_UI[current] || SPEED_UI.normal).next;
  await chrome.storage.local.set({ghostSpeed: next});
  await renderSpeed();
  toast(`Gölge fare hızı: ${SPEED_UI[next].label} ${SPEED_UI[next].icon}`);
});

chrome.storage.onChanged?.addListener((changes, area) => {
  if (area === "local" && (changes.ghostSpeed || changes.ghostCursor)) renderSpeed();
});
renderSpeed();

// Güncellemeden sonra: paneli açmak rozeti kaldırır, yenilikler bir kez kartta görünür.
async function showWhatsNew() {
  let pending = null;
  try { ({whatsNewPending: pending} = await chrome.storage.local.get("whatsNewPending")); } catch (_) { return; }
  const version = chrome.runtime.getManifest().version;
  if (!pending || pending !== version) return;
  try {
    await chrome.storage.local.set({whatsNewPending: null});
    await chrome.action?.setBadgeText({text: ""});
    await chrome.action?.setTitle({title: "OneNotes"});
  } catch (_) { /* rozet kaldırılamazsa kart yine gösterilir */ }
  const notes = (typeof ONENOTES_YENILIKLER === "object" && ONENOTES_YENILIKLER[version]) || [];
  if (!notes.length) return;
  const box = $("whats-new");
  box.innerHTML = `<div class="sp-whats-head"><span class="sp-whats-tag">YENİ</span><b>${esc(version)} sürümünde neler var?</b>
      <button class="sp-whats-x" type="button" id="whats-new-close" aria-label="Kapat">×</button></div>
    <ul>${notes.map((note) => `<li>${esc(note)}</li>`).join("")}</ul>`;
  box.classList.remove("hidden");
  $("whats-new-close").addEventListener("click", () => box.classList.add("hidden"));
}
showWhatsNew();
$("connect").addEventListener("click", login);
$("password").addEventListener("keydown", (event) => { if (event.key === "Enter") login(); });
$("user").addEventListener("keydown", (event) => { if (event.key === "Enter") login(); });
$("user").addEventListener("input", () => passwordStep(false));
$("logout").addEventListener("click", async () => {
  if (recBusy() && !confirm("Kayıt sürüyor. Çıkış yapılırsa kayıt kaybolur. Devam edilsin mi?")) return;
  recDiscard();
  await sendMessage({type: "onenotes-logout", reason: "doktor çıkış düğmesi", force: true});
  loginStatus("Çıkış yapıldı; doktor panelindeki OneNotes oturumunuz da kapandı. Yeniden bağlanmak için aşağıdaki düğmeyi kullanın.", "ok");
});

/* Kayıt sürerken COMED'den çıkılırsa eklenti hemen çıkmaz (görüşme kaybolmasın);
   arka plan çıkışı bekletir, kayıt bitince burada tamamlanır. */
function syncRecordingFlag() {
  const busy = recBusy();
  try {
    if (busy) chrome.storage.session.set({recordingActive: Date.now()});
    else chrome.storage.session.remove("recordingActive");
  } catch (_) { /* eski Chrome */ }
  if (busy) return;
  chrome.storage.session.get(["pendingComedLogout"]).then(async (value) => {
    if (!value?.pendingComedLogout || recBusy()) return;
    await chrome.storage.session.remove("pendingComedLogout");
    await sendMessage({type: "onenotes-logout", reason: "kayıt bitince bekleyen çıkış", force: true});
    toast("Kayıt sürerken çıkış yapılmıştı; OneNotes'tan da çıkıldı.");
  }).catch(() => {});
}
// Kayıt sürerken bayrak 5 sn'de bir tazelenir: panel kapanır/çökerse 20 sn'de düşer.
setInterval(() => { if (recBusy()) syncRecordingFlag(); }, 5000);

// ------------------------------------------------------------ açık sekme
/* COMED'in durumu: hiçbir sekmede açık değil ("none"), açık ama giriş
   ekranında ("auth") ya da giriş yapılmış ("ready"). Hasta listesi ve arama
   yalnız "ready" iken görünür; öncesinde panel yalnız COMED'e yönlendirir. */
async function comedTabs() {
  try {
    const tabs = await chrome.tabs.query({});
    return tabs.filter((tab) => comedSiteFor(parsedUrl(tab.url)));
  } catch (_) {
    return [];
  }
}

function isAuthPath(url) {
  return /\/auth\/?$/i.test(url.pathname) || /\/login\/?$/i.test(url.pathname);
}

async function readPage() {
  let tab = null;
  try {
    [tab] = await chrome.tabs.query({active: true, currentWindow: true});
  } catch (_) { tab = null; }
  const url = parsedUrl(tab && tab.url);
  const site = comedSiteFor(url);
  const comed = Boolean(site);
  // *.comed.mlpcare.com dışındaki adreste Chrome bir kez doktorun onayını ister.
  let permitted = true;
  if (site) {
    try {
      permitted = await chrome.permissions.contains({origins: [`${site.origin}/*`]});
    } catch (_) { permitted = false; }
  }
  const match = comed ? url.pathname.match(CARD_PATH_RE) : null;
  const tabs = await comedTabs();
  /* COMED'de oturum gerçekten açık mı: giriş ekranı dışındaki bir sekme YETMEZ
     (eski, oturumu düşmüş sekme olabilir). İçerik betiği COMED'in kendi iş
     listesi isteğinden oturumdaki doktoru okumuş olmalı; giriş ekranına
     dönülünce bu silinir. Açık sekme COMED giriş ekranıysa liste hiç gösterilmez
     (25 Kasım 2026: COMED'e girmeden eski iş listesi görünüyordu). */
  let comedUsers = {};
  try { comedUsers = (await chrome.storage.local.get(["comedSessionUsers"])).comedSessionUsers || {}; } catch (_) { comedUsers = {}; }
  const loggedIn = (t) => {
    const u = parsedUrl(t.url);
    return u && !isAuthPath(u) && Boolean(comedUsers[u.hostname]?.id);
  };
  const ready = site && isAuthPath(url) ? null : tabs.find(loggedIn);
  const next = {
    kind: match ? "card" : comed ? (isAuthPath(url) ? "auth" : "comed") : "none",
    tabId: tab ? tab.id : null,
    visitId: match ? match[1] : "",
    host: comed ? url.hostname : "",
    // Yan panel COMED dışı sekmedeyken de eşleşme COMED sekmesine göre denetlenir.
    comedHost: parsedUrl((ready || tabs[0])?.url)?.hostname || "",
    url: tab ? tab.url : "",
    // "unread": COMED açık ve giriş ekranında değil ama oturumdaki doktor henüz okunmadı.
    comed: ready ? "ready" : site && isAuthPath(url) ? "auth"
      : tabs.some((t) => !isAuthPath(parsedUrl(t.url))) ? "unread" : tabs.length ? "auth" : "none",
    comedTabId: ready ? ready.id : (tabs[0] ? tabs[0].id : null),
    permission: site && !permitted ? site : null,
  };
  const changed = next.kind !== page.kind || next.visitId !== page.visitId
    || next.host !== page.host || next.comedHost !== page.comedHost || next.comed !== page.comed
    || next.permission?.origin !== page.permission?.origin;
  page = next;
  if (changed) {
    showList = false;
    await refresh();
  }
}

chrome.tabs.onActivated.addListener(() => readPage());
chrome.tabs.onUpdated.addListener((_id, info) => {
  if (info.url || info.status === "complete") readPage();
});
chrome.tabs.onRemoved.addListener(() => readPage());

// Köprü iş listesini eşitleyince ya da aktarım ilerleyince arka plan haber verir.
let pushTimer = null;
chrome.runtime.onMessage.addListener((message) => {
  if (message?.type !== "onenotes-panel-refresh" || !saved.token) return false;
  clearTimeout(pushTimer);
  pushTimer = setTimeout(refresh, 400);
  return false;
});

// ------------------------------------------------------------ veri
async function checkLock() {
  const host = page.host || page.comedHost;
  if (!host) {
    lock = {host: "", allowed: true, message: "", checkedAt: 0};
    return;
  }
  // COMED'de açık doktor (içerik betiği COMED'in kendi isteğinden okur).
  let comedUser = "";
  let comedName = "";
  try {
    const tabUsers = (await chrome.storage.session.get(["comedTabUsers"])).comedTabUsers || {};
    const stored = await chrome.storage.local.get(["comedSessionUsers"]);
    const seen = stored.comedSessionUsers?.[host] || {};
    comedUser = String((page.comedTabId && tabUsers[page.comedTabId]) || seen.id || "");
    comedName = seen.id === comedUser ? String(seen.comedName || "") : "";
  } catch (_) { comedUser = ""; }
  if (lock.host === host && lock.comedUser === comedUser
    && Date.now() - lock.checkedAt < LOCK_CHECK_MS) return;
  try {
    const headers = {"X-OneNotes-Comed-Host": host, "X-OneNotes-Comed-Check": "1"};
    if (comedUser) headers["X-OneNotes-Comed-User"] = comedUser;
    const config = await api("/api/v1/mobile/comed/bridge/config", {headers});
    // Eklentideki hesap COMED'de açık doktordan farklıysa liste ve aktarım durur.
    const mismatch = config.comed_user_state === "mismatch";
    // İlk kez görülen COMED doktoru: hesap kendiliğinden bağlanmaz, doktor onaylar.
    const confirm = config.comed_user_state === "confirm";
    lock = {
      host: host,
      comedUser,
      comedName,
      mismatch,
      confirm,
      allowed: config.allowed !== false && !mismatch && !confirm,
      message: config.site_enabled === false
        ? "OneNotes bu COMED adresinde etkin değil. Yöneticinize başvurun."
        : config.allowed === false
          ? `Bu OneNotes hesabı ${config.hospital || "başka bir hastane"} için açıldı; bu COMED'de çalışmaz.`
          : mismatch || confirm
            ? config.comed_user_message || "Bu COMED oturumu eklentideki hesaba ait değil." : "",
      checkedAt: Date.now(),
    };
    // COMED'de başka doktor: arka plan eski doktorun oturumunu hemen kapatır (kayıt sürüyorsa bitince).
    if (mismatch) sendMessage({type: "onenotes-comed-watch", reason: "yan panel: COMED'de başka doktor"});
  } catch (_) {
    lock = {host: host, comedUser, comedName, allowed: true, message: "", checkedAt: Date.now()};
  }
}

async function refresh() {
  if (!saved.token) return render();
  try {
    await checkLock();
    const query = page.kind === "card" ? `?visit_id=${encodeURIComponent(page.visitId)}` : "";
    const payload = await api(`/api/v1/mobile/comed/panel${query}`);
    data = {
      worklist: payload.worklist || [],
      records: payload.records || [],
      webBase: payload.web_base_url || saved.comedWebBase || "",
    };
    for (const record of data.records) {
      const t = record.transfer;
      if (t && ["queued", "filling"].includes(t.status) && !t.stale) watchTransfer(t.id);
    }
    // Kart yeni açıldıysa köprü hastayı birkaç saniyede listeye ekler; bir kez daha bak.
    if (page.kind === "card" && currentPatient().notInList && recheckFor !== page.visitId) {
      recheckFor = page.visitId;
      setTimeout(() => { if (saved.token) refresh(); }, CARD_RECHECK_MS);
    }
  } catch (error) {
    if (saved.token) toast(error.message, true);
  }
  render();
}

function scheduleRefresh() {
  clearInterval(refreshTimer);
  refreshTimer = setInterval(() => {
    if (document.visibilityState === "visible" && saved.token) refresh();
  }, REFRESH_MS);
}

function currentPatient() {
  const found = data.worklist.find((item) => String(item.visit_id) === page.visitId);
  // Listede olmayan hasta: ya kart yeni açıldı (eşitleme birkaç saniye sürer)
  // ya da başka doktorun hastası. İkincisine kayıt alınmaz.
  return found || {
    visit_id: page.visitId,
    patient_name: "COMED hastası",
    protocol_no: `V-${page.visitId}`,
    clinical_card_url: page.url,
    notInList: true,
  };
}

function shownPatient() {
  return recBusy() || rec.state === "error" ? rec.patient : currentPatient();
}

// ------------------------------------------------------------ çizim
function render() {
  const linked = Boolean(saved.token);
  $("login-view").classList.toggle("hidden", linked);
  $("app-view").classList.toggle("hidden", !linked);
  $("logout").classList.toggle("hidden", !linked);
  $("who").textContent = linked
    ? [saved.displayName, saved.hospitalName].filter(Boolean).join(" · ") || "Doktor"
    : "Klinik görüşme asistanı";
  if (!linked) {
    if (saved.username && !$("user").value) $("user").value = saved.username;
    maybeAutoLogin();
    return;
  }
  const banner = $("banner");
  if (page.permission) {
    banner.className = "sp-banner";
    banner.innerHTML = `<b>${esc(page.permission.label)}</b> COMED'inde çalışmak için OneNotes'a bir kez izin verin.
      <button class="sp-btn small primary" id="grant-site" type="button">İzin ver</button>`;
  } else {
    // Eşleşmeme ekranı açıksa aynı uyarı şeritte tekrarlanmaz.
    const mismatchGate = lock.mismatch && !recBusy() && rec.state !== "error";
    banner.className = `sp-banner bad${lock.allowed || mismatchGate ? " hidden" : ""}`;
    banner.textContent = lock.message;
    if (lock.confirm && lock.comedUser) {
      const button = document.createElement("button");
      button.className = "sp-btn small primary";
      button.id = "bind-comed";
      button.type = "button";
      button.textContent = "COMED'deki doktor benim";
      banner.append(" ", button);
    }
  }
  const onCard = recBusy() || rec.state === "error" || (page.kind === "card" && !showList);
  // COMED'de başka doktor açık: liste (eklentideki hesabın hastaları) gösterilmez.
  const gated = (!onCard && page.comed !== "ready") || (lock.mismatch && !recBusy() && rec.state !== "error");
  $("gate-view").classList.toggle("hidden", !gated);
  $("card-view").classList.toggle("hidden", !onCard || gated);
  $("list-view").classList.toggle("hidden", onCard || gated);
  if (gated) renderGate();
  else if (onCard) renderCard();
  else renderList();
}

function renderGate() {
  const comedUrl = data.webBase || saved.comedWebBase || "";
  if (lock.mismatch && page.comed === "ready") {
    const comedWho = lock.comedName || (lock.comedUser ? `personel #${lock.comedUser}` : "başka bir doktor");
    $("gate").innerHTML = `<div class="sp-gate-icon">⚠️</div>
       <b>COMED'deki doktor eşleşmiyor</b>
       <p>COMED'de <b class="sp-inline">${esc(comedWho)}</b> açık, eklentide <b class="sp-inline">${esc(saved.displayName || "başka hesap")}</b> bağlı.
       Hastalar ve COMED aktarımı bu yüzden durduruldu.</p>
       <p>Güvenlik için eklentideki hesaptan birkaç saniye içinde kendiliğinden çıkılır (kayıt sürüyorsa kayıt bitince);
       ardından COMED'deki doktor kendi OneNotes hesabıyla girer.</p>
       <button class="sp-btn primary" id="gate-logout" type="button">Eklentiden çıkış yap</button>`;
    return;
  }
  if (page.comed === "unread") {
    // Birkaç saniyede okunmadıysa COMED sekmesi eklentiden önce açılmıştır: yenilemek yeter.
    $("gate").innerHTML = `<div class="sp-gate-icon">⏳</div>
       <b>COMED oturumunuz okunuyor</b>
       <p>COMED'de hangi doktorun açık olduğu henüz okunamadı. Birkaç saniyede düzelmezse COMED sayfasını yenileyin.</p>
       ${page.comedTabId ? '<button class="sp-btn primary" id="reload-comed" type="button">COMED sayfasını yenile</button>' : ""}`;
    return;
  }
  $("gate").innerHTML = page.comed === "auth"
    ? `<div class="sp-gate-icon">🔒</div>
       <b>COMED'e giriş yapın</b>
       <p>COMED'e kendi kullanıcınızla girdiğinizde hastalarınız burada listelenir.</p>
       ${page.kind === "auth" ? "" : '<button class="sp-btn primary" id="go-comed" type="button">COMED sekmesine geç</button>'}`
    : `<div class="sp-gate-icon">🩺</div>
       <b>COMED açık değil</b>
       <p>COMED'i açıp giriş yaptığınızda iş listeniz buraya gelir; görüşmeyi hasta kartından kaydedersiniz.</p>
       ${comedUrl ? '<button class="sp-btn primary" id="open-comed" type="button">COMED\'i aç</button>' : ""}`;
}

function patientSub(p) {
  return [p.protocol_no || (p.visit_id ? `V-${p.visit_id}` : ""), p.patient_no && `No ${p.patient_no}`, p.department]
    .filter(Boolean).map(esc).join(" · ");
}

function renderList() {
  const hint = $("comed-hint");
  // COMED başka sekmede açıksa kocaman uyarı yerine tek bir geçiş bağlantısı.
  if (page.kind === "none" && page.comedTabId) {
    hint.innerHTML = '<button class="sp-link" id="go-comed" type="button">COMED sekmesine geç ›</button>';
    hint.classList.remove("hidden");
  } else {
    hint.classList.add("hidden");
  }
  const q = $("q").value.trim().toLocaleLowerCase("tr-TR");
  const items = data.worklist.filter((p) => !q || [p.patient_name, p.protocol_no, p.patient_no, p.visit_id]
    .join(" ").toLocaleLowerCase("tr-TR").includes(q));
  $("worklist").innerHTML = items.length ? items.map((p) => `
    <button class="sp-row${String(p.visit_id) === page.visitId ? " current" : ""}" type="button" data-visit="${esc(p.visit_id)}">
      <span class="sp-avatar">${esc(initials(p.patient_name))}</span>
      <span class="sp-row-main"><b>${esc(p.patient_name || "İsimsiz hasta")}</b><small>${patientSub(p) || "&nbsp;"}</small></span>
      ${p.record_count ? `<span class="sp-count" title="Görüşme kaydı">${p.record_count}</span>` : ""}
    </button>`).join("")
    : `<div class="sp-empty">${q ? "Aramaya uyan hasta yok."
      : "İş listeniz boş. COMED'de İş Listesi'ni açın; hastalarınız birkaç saniyede buraya gelir."}</div>`;
}

function renderCard() {
  const p = shownPatient() || {};
  $("back").classList.toggle("hidden", recBusy());
  $("patient").innerHTML = `<span class="sp-avatar big">${esc(initials(p.patient_name))}</span>
    <span class="sp-row-main"><b>${esc(p.patient_name || "COMED hastası")}</b><small>${patientSub(p)}</small></span>`;
  const samePatient = String(p.visit_id || "") === page.visitId;
  const records = samePatient ? data.records : [];
  // Son görüşme en üstte; kayıt düğmesi görüşme varsa ikincil olur.
  $("latest").innerHTML = records.length && !recBusy() ? renderLatest(records[0]) : "";
  renderRecorder(records.length > 0);
  $("older").innerHTML = records.length > 1
    ? `<h3 class="sp-sub">Önceki görüşmeler</h3><div class="sp-records">${records.slice(1).map(renderRecord).join("")}</div>`
    : "";
}

function transferInfo(t) {
  if (!t) return {label: "Form doldurulmadı", tone: "", running: false};
  if (t.stale) return {label: "Aktarım takıldı", tone: "bad", running: false};
  // Kart yoklandı ve muayene metni kartta yok: silinmiş ya da kaydedilmeden kapatılmış.
  if (["ready_for_review", "completed"].includes(t.status) && t.card_state && t.card_state.text === false) {
    return {label: "Kartta muayene metni yok", tone: "bad", running: false, missing: true};
  }
  const [label, tone] = TRANSFER_TEXT[t.status] || ["", ""];
  return {label, tone, running: ["queued", "filling"].includes(t.status)};
}

function renderReview(t) {
  if (!t || !["ready_for_review", "completed", "failed"].includes(t.status)) return "";
  if (transferInfo(t).missing) {
    return `<p class="sp-error">Aktarılan muayene metni şu an COMED kartında görünmüyor (silinmiş ya da
      Kaydet'e basılmadan kapatılmış).${t.card_state.plan ? " İstemler kartta duruyor." : ""}
      Gerekirse formu yeniden doldurun.</p>`;
  }
  // Yazılamayan/eksik kalemler doktorun işi; "ai" olanlar görüşmede geçmediği
  // için AI'nin doldurduğu zorunlu alanlar (değeriyle), yalnız kontrol edilir.
  const review = (t.review || []).filter((r) => r.status !== "ai");
  const ai = (t.review || []).filter((r) => r.status === "ai");
  const written = t.written ? `<p class="sp-ok-line">✓ ${t.written} alan karta yazıldı. Kontrol edip Kaydet'e siz basın.</p>` : "";
  const todo = review.length ? `<div class="sp-review">
    <b>Sizin tamamlamanız gerekenler (${review.length})</b>
    <ul>${review.map((r) => `<li><span>${esc(r.section)}: ${esc(r.item)}</span>
      ${r.detail ? `<small>${esc(r.detail)}</small>` : ""}</li>`).join("")}</ul>
  </div>` : "";
  const checks = ai.length ? `<div class="sp-review sp-ai">
    <b>AI doldurdu, kontrol edin (${ai.length})</b>
    <small class="sp-ai-note">Zorunlu alanlar görüşmede açıkça geçmedi; AI görüşmeden çıkardı.</small>
    <ul>${ai.map((r) => `<li><span>${esc(r.section)}:</span> ${esc(r.item)}</li>`).join("")}</ul>
  </div>` : "";
  return `${written}${todo}${checks}`;
}

/* Kayıt silme (5 Aralık): "Sil"e basınca kartın içinde onay çıkar; yenileme
   onayı kapatmasın diye hangi kayıt için sorulduğu burada tutulur. */
let deleteAsk = null;

function deleteControl(r, running) {
  if (running) return "";
  if (deleteAsk === r.id) {
    return `<div class="sp-confirm" role="alertdialog">
      <b>Bu görüşme kaydı silinsin mi?</b>
      <small>Ses kaydı ve raporları kalıcı olarak silinir; geri alınamaz. COMED'e yazılmış olan COMED'de kalır.</small>
      <div class="sp-confirm-actions">
        <button class="sp-btn small danger" type="button" data-delete-yes="${r.id}">Evet, sil</button>
        <button class="sp-btn small" type="button" data-delete-no="1">Vazgeç</button>
      </div></div>`;
  }
  return `<button class="sp-link danger" type="button" data-delete="${r.id}">Sil</button>`;
}

async function deleteRecord(id, button) {
  button.disabled = true;
  try {
    await api(`/api/v1/mobile/records/${encodeURIComponent(id)}`,
      {method: "DELETE", headers: {"X-OneNotes-Client": "eklenti"}});
    deleteAsk = null;
    data.records = data.records.filter((r) => r.id !== id);
    epikrizOpen.delete(id);
    epikrizCache.delete(id);
    toast("Kayıt silindi.");
    render();
    refresh();
  } catch (error) {
    button.disabled = false;
    toast(error.message, true);
  }
}

function renderLatest(r) {
  const t = r.transfer;
  const info = transferInfo(t);
  const action = info.running
    ? '<button class="sp-btn big" type="button" disabled><span class="sp-spin"></span>Form dolduruluyor…</button>'
    : t && !t.stale && !info.missing && !["failed", "removed"].includes(t.status)
      ? `<button class="sp-btn small sp-redo" type="button" data-transfer="${r.id}" ${lock.allowed ? "" : "disabled"}>${ICON.redo}Formu yeniden doldur</button>`
      : `<button class="sp-btn big primary" type="button" data-transfer="${r.id}" ${lock.allowed ? "" : "disabled"}>
          ${ICON.form}${t && t.status !== "removed" ? "Formu yeniden doldur" : "Formu doldur"}</button>`;
  const open = epikrizOpen.has(r.id);
  return `<div class="sp-latest" id="record-${r.id}">
    <div class="sp-record-head"><span class="sp-kicker">Son görüşme · ${esc(fmtTime(r.olusturma))}</span>
      <span class="sp-chip ${info.tone}">${esc(info.label)}</span></div>
    ${r.ozet ? `<p class="sp-summary">${esc(r.ozet)}</p>` : ""}
    ${t && t.status === "failed" && t.error ? `<p class="sp-error">${esc(t.error)}</p>` : ""}
    ${action}
    ${renderReview(t)}
    <div class="sp-latest-links">
      <button class="sp-link" type="button" data-epikriz="${r.id}">${open ? "Raporu gizle ▴" : "Raporu göster ▾"}</button>
      <span class="sp-latest-right">
        <button class="sp-link muted" type="button" data-open-panel="${r.id}">Panelde aç</button>
        ${deleteAsk === r.id ? "" : deleteControl(r, info.running)}
      </span>
    </div>
    ${deleteAsk === r.id ? deleteControl(r, info.running) : ""}
    <div class="sp-epikriz${open ? "" : " hidden"}" id="epikriz-${r.id}">${open ? epikrizHTML(r.id) : ""}</div>
  </div>`;
}

function renderRecord(r) {
  const t = r.transfer;
  const info = transferInfo(t);
  return `<div class="sp-record" id="record-${r.id}">
    <div class="sp-record-head"><small>${esc(fmtTime(r.olusturma))}</small><span class="sp-chip ${info.tone}">${esc(info.label)}</span></div>
    ${r.ozet ? `<p>${esc(r.ozet)}</p>` : ""}
    <div class="sp-record-actions">
      ${info.running ? "" : `<button class="sp-btn small" type="button" data-transfer="${r.id}" ${lock.allowed ? "" : "disabled"}>
        ${t && t.status !== "removed" ? "Formu yeniden doldur" : "Formu doldur"}</button>`}
      <button class="sp-btn small" type="button" data-epikriz="${r.id}">${epikrizOpen.has(r.id) ? "Raporu gizle" : "Rapor"}</button>
      <button class="sp-btn small" type="button" data-open-panel="${r.id}">Panelde aç</button>
      ${deleteAsk === r.id ? "" : deleteControl(r, info.running)}</div>
    ${deleteAsk === r.id ? deleteControl(r, info.running) : ""}
    <div class="sp-epikriz${epikrizOpen.has(r.id) ? "" : " hidden"}">${epikrizOpen.has(r.id) ? epikrizHTML(r.id) : ""}</div>
  </div>`;
}

// ------------------------------------------------------------ rapor
/* Doktor panelindeki raporun tamamı, dar panele göre alt alta: AI epikriz,
   güçlü yönler, iletişim önerileri, hasta özeti, COMED taslağı, görüşme metni.
   Kayıt mobil uygulamanın ucundan gelir (/api/v1/mobile/records/{id}); orada da
   yönetici raporu ve servis/maliyet bilgisi çıkarılmıştır (_without_vendor). */
const epikrizOpen = new Set();
const epikrizCache = new Map();

function missing(value) {
  const text = String(value == null ? "" : value).trim().toLocaleLowerCase("tr-TR");
  return !text || ["belirtilmedi", "yok", "-", "—", "null"].includes(text);
}

const REPORT_PARTS = [["epikriz", "Epikriz"], ["iletisim", "İletişim"], ["hasta", "Hasta özeti"],
  ["metin", "Metin"]];

function repSection(id, key, title, body) {
  return `<section class="sp-rep-sec" id="rep-${id}-${key}"><h4>${title}</h4>${body}</section>`;
}

function repRows(rows) {
  const shown = rows.filter(([, value]) => !missing(value));
  return shown.length
    ? shown.map(([label, value]) => `<div class="sp-ep-row"><span>${label}</span><p>${esc(value)}</p></div>`).join("")
    : '<div class="sp-empty small">Belirtilmedi.</div>';
}

function repList(items, empty = "Belirtilmedi.") {
  const list = (items || []).filter((x) => !missing(x));
  return list.length ? `<ul class="sp-rep-list">${list.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`
    : `<div class="sp-empty small">${empty}</div>`;
}

function joined(items) {
  return (items || []).filter((x) => !missing(x)).join("; ");
}

function epikrizSection(id, k) {
  const e = (k.doktor || {}).epikriz || {};
  const icd = (e.icd || []).map((c) => c && c.kod).filter(Boolean).join(", ");
  const kontrol = e.kontrol || {};
  const oz = e.ozgecmis || {};
  return repSection(id, "epikriz", "AI epikriz", repRows([
    ["Görüşme tarihi", e.gorusmeTarihi], ["Başlangıç", e.baslangic], ["Ağrı skoru", e.agriSkoru],
    ["Şikayet", e.sikayet], ["Öykü", e.oyku], ["Fizik muayene", e.fizikMuayene],
    ["Kronik hastalıklar", joined(oz.kronik)], ["Ameliyatlar", joined(oz.ameliyatlar)],
    ["Kullandığı ilaçlar", joined(oz.ilaclar)], ["Alerjiler", joined(oz.alerji)],
    ["Alışkanlıklar", joined(oz.aliskanlik)], ["Soygeçmiş", joined(e.soygecmis)],
    ["Laboratuvar / tetkik", joined(e.lab)],
    ["Ön tanı", missing(e.onTani) ? "" : `${e.onTani}${icd && missing(e.kesinTani) ? ` (ICD-10: ${icd})` : ""}`],
    ["Kesin tanı", missing(e.kesinTani) ? "" : `${e.kesinTani}${icd ? ` (ICD-10: ${icd})` : ""}`],
    ["Tedavi", joined(e.tedavi)], ["İzlem ve plan", e.plan],
    ["Kontrol", [kontrol.onerildi === true ? "Önerildi" : kontrol.onerildi === false ? "Önerilmedi" : "",
      kontrol.zaman, kontrol.not].filter((x) => !missing(x)).join(" · ")],
  ]));
}

function iletisimSection(id, k) {
  const coach = (k.doktor || {}).koclugu || {};
  const tips = (coach.oneriler || []).filter((o) => o && (o.an || o.oneri)).map((o, index) => `
    <div class="sp-coach"><b>${index + 1}</b><div>
      ${o.an ? `<span>Görüşme anı</span><p>${esc(o.an)}</p>` : ""}
      ${o.oneri ? `<span>Öneri</span><p class="sp-coach-tip">${esc(o.oneri)}</p>` : ""}</div></div>`).join("");
  return repSection(id, "iletisim", "Güçlü yönler", repList(coach.guclu, "—"))
    + repSection(id, "iletisim-oneri", "İletişim önerileri",
      tips || '<div class="sp-empty small">Öneri yok.</div>');
}

function hastaSection(id, k) {
  const h = k.hasta || {};
  return repSection(id, "hasta", "Hasta özeti", repRows([["Özet", h.ozet], ["Değerlendirme", h.tani]])
    + `<div class="sp-ep-row"><span>Yapması gerekenler</span>${repList(h.yapilacaklar)}</div>`
    + `<div class="sp-ep-row"><span>İlaçlar</span>${repList(h.ilaclar, "İlaç önerisi belirtilmedi.")}</div>`
    + repRows([["Kontrol", h.kontrol], ["Kapanış", h.kapanis]]));
}

const COMED_BAD = ["yazılamadı", "doktor girmeli"];

/* COMED muayene formunun düzeni (5 Aralık): rapor, doktorun COMED'de gördüğü
   ekranla aynı başlık ve alt alan sırasıyla gösterilir. Her satırın değeri ve
   durumu sunucunun COMED taslağından (comed_rows, comed_view.align) gelir. */
const FORM_SECTIONS = [
  {title: "Yakınması", fields: [["patient_complaint", "Şikayeti"], ["complaint_start_date", "Başlangıç tarihi"],
    ["patient_story", "Öyküsü"]]},
  {title: "Fizik muayene bulguları", vitals: [["vitals.weight", "Kilo"], ["vitals.height", "Boy"],
    ["vitals.temperature_v2", "Ateş"], ["vitals.pulse", "Nabız"], ["vitals.pressure", "Tansiyon"], ["vitals.spo2", "SpO₂"]],
  fields: [["exam_simple_textarea", "Muayene notu"]]},
  {title: "Tanılar (ICD-10)", list: "diagnoses", empty: "Tanı yazılmadı"},
  {title: "Özgeçmiş", groups: [["profile.diseases", "Kronik hastalık"], ["profile.operations", "Ameliyat"],
    ["profile.pharmacy_products", "Kullandığı ilaç"], ["profile.allergies", "Alerji"], ["profile.addictions", "Alışkanlık"]],
  empty: "Özellik yok"},
  {title: "Soygeçmiş", list: "profile.family_history", empty: "Özellik yok"},
  {title: "Sistem sorgulama", fields: [["review_of_system", "Sistem sorgusu"], ["psychological_status", "Psikolojik durum"]]},
  {title: "Ağrı", fields: [["pain", "Ağrı"]]},
  {title: "Düşme riski", fields: [["fall_risk", "Düşme riski"]]},
  {title: "Tedavi", fields: [["treatment_plan_label", "Tedavi planı"], ["treatment_note_v2", "Tedavi notu"],
    ["is_surgery_will_planned", "Ameliyat planı"]]},
  {title: "Kontrol", fields: [["is_control_suggested", "Kontrol önerisi"], ["control_note", "Kontrol notu"]]},
  {title: "İstemler", orders: ["Laboratuvar istemi", "Radyoloji istemi", "Hizmet istemi", "Tetkik istemi", "İlaç istemi"]},
];

function formBadge(r) {
  if (!r) return "";
  const durum = r.durum || "";
  if (COMED_BAD.includes(durum)) {
    return `<span class="sp-badge bad">${durum === "doktor girmeli" ? "Doktor girmeli" : "Yazılamadı"}</span>`;
  }
  if (["AI çıkarımı", "varsayılan"].includes(r.kaynak)) {
    return '<span class="sp-badge ai" title="Görüşmede açıkça geçmedi; AI görüşmeden çıkardı. Kontrol edin.">AI</span>';
  }
  if (durum === "yazıldı") return '<span class="sp-badge ok">Yazıldı</span>';
  if (durum === "zaten vardı") return '<span class="sp-badge ok">Kartta vardı</span>';
  if (["aktarılmadı", "boş bırakıldı"].includes(durum)) return '<span class="sp-badge">Doldurulmadı</span>';
  return "";
}

function formField(label, rows) {
  const filled = rows.filter((r) => !missing(r.deger));
  const value = filled.map((r) => esc(r.deger)).join("<br>");
  return `<div class="sp-field">
    <div class="sp-field-top"><span class="sp-field-label">${esc(label)}</span>${formBadge(filled[0] || rows[0])}</div>
    <p class="sp-field-val${value ? "" : " empty"}">${value || "—"}</p></div>`;
}

function formItems(rows, empty) {
  const filled = rows.filter((r) => !missing(r.deger));
  return filled.length
    ? `<ul class="sp-items">${filled.map((r) => `<li><span>${esc(r.deger)}</span>${formBadge(r)}</li>`).join("")}</ul>`
    : `<p class="sp-field-val empty">${esc(empty)}</p>`;
}

function comedFormSection(id, k) {
  const byKey = new Map();
  for (const r of k.comed_rows || []) {
    if (!r) continue;
    if (!byKey.has(r.anahtar)) byKey.set(r.anahtar, []);
    byKey.get(r.anahtar).push(r);
  }
  const rowsOf = (key) => byKey.get(key) || [];
  const sections = FORM_SECTIONS.map((sec, index) => {
    let body = "";
    let count = 0;
    if (sec.vitals) {
      const tiles = sec.vitals.map(([key, label]) => {
        const r = rowsOf(key).find((x) => !missing(x.deger));
        if (r) count += 1;
        return `<div class="sp-vital${r ? "" : " empty"}"><span>${esc(label)}</span><b>${r ? esc(r.deger) : "—"}</b></div>`;
      }).join("");
      body += `<div class="sp-vitals">${tiles}</div>`;
    }
    for (const [key, label] of sec.fields || []) {
      if (rowsOf(key).some((r) => !missing(r.deger))) count += 1;
      body += formField(label, rowsOf(key));
    }
    if (sec.list) {
      const rows = rowsOf(sec.list);
      count += rows.filter((r) => !missing(r.deger)).length;
      body += formItems(rows, sec.empty);
    }
    if (sec.groups) {
      const parts = sec.groups.map(([key, label]) => {
        const rows = rowsOf(key).filter((r) => !missing(r.deger));
        count += rows.length;
        return rows.length ? `<div class="sp-field"><div class="sp-field-top"><span class="sp-field-label">${esc(label)}</span></div>
          ${formItems(rows, "")}</div>` : "";
      }).join("");
      body += parts || `<p class="sp-field-val empty">${esc(sec.empty)}</p>`;
    }
    if (sec.orders) {
      const orders = [...rowsOf("requested_services"), ...rowsOf("requested_drugs")].filter((r) => !missing(r.deger));
      count += orders.length;
      const groups = sec.orders.map((name) => {
        const rows = orders.filter((r) => r.bolum === name);
        return rows.length ? `<div class="sp-field"><div class="sp-field-top"><span class="sp-field-label">${esc(name)}</span>
          <span class="sp-field-count">${rows.length}</span></div>${formItems(rows, "")}</div>` : "";
      }).join("");
      body += groups || '<p class="sp-field-val empty">İstem yok</p>';
    }
    return `<section class="sp-form-sec">
      <header><span class="sp-form-no">${index + 1}</span><h4>${esc(sec.title)}</h4>
        ${count ? `<span class="sp-form-count">${count}</span>` : '<span class="sp-form-count empty">boş</span>'}</header>
      ${body}</section>`;
  }).join("");
  return `<section class="sp-rep-sec sp-form" id="rep-${id}-form">
    <div class="sp-rep-title"><h4>COMED formu</h4>
      <span class="sp-legend"><span class="sp-badge ok">Yazıldı</span> karta yazıldı · <span class="sp-badge ai">AI</span> kontrol edin</span></div>
    ${sections}</section>`;
}

function metinSection(id, k) {
  const text = String(k.transkript || "").trim();
  return repSection(id, "metin", "Görüşme metni", text
    ? `<details class="sp-transcript"><summary>Metni göster</summary><div>${esc(text)}</div></details>`
    : '<div class="sp-empty small">Metin yok.</div>');
}

function epikrizHTML(id) {
  const entry = epikrizCache.get(id);
  if (!entry) return '<div class="sp-empty small">Rapor yükleniyor…</div>';
  if (entry.error) return `<p class="sp-error">${esc(entry.error)}</p>`;
  // Eski uç (yalnız epikriz) döndüyse yalnız epikriz gösterilir.
  const full = Boolean(entry.doktor);
  const k = full ? entry : {doktor: {epikriz: entry.epikriz || {}}};
  // COMED taslağı varsa rapor COMED formu düzeninde; yoksa (eski kayıt) epikriz listesi.
  const form = full && (k.comed_rows || []).length;
  const parts = [[form ? "form" : "epikriz", form ? "COMED formu" : "Epikriz"], ...REPORT_PARTS.slice(1)];
  const nav = full ? `<nav class="sp-rep-nav">${parts.map(([key, label]) =>
    `<button type="button" class="sp-chip" data-rep-jump="rep-${id}-${key}">${label}</button>`).join("")}</nav>` : "";
  return nav + (form ? comedFormSection(id, k) : epikrizSection(id, k))
    + (full ? iletisimSection(id, k) + hastaSection(id, k) + metinSection(id, k) : "");
}

async function toggleEpikriz(id) {
  if (epikrizOpen.has(id)) {
    epikrizOpen.delete(id);
    return render();
  }
  epikrizOpen.add(id);
  render();
  if (!epikrizCache.has(id) || epikrizCache.get(id).error) {
    try {
      // Raporun tamamı (mobil uygulamanın ucu). Kayıt doktora başkasınca atanmışsa
      // uç 404 döner; o zaman eski uçtan yalnız epikriz.
      epikrizCache.set(id, await api(`/api/v1/mobile/records/${encodeURIComponent(id)}`)
        .catch(() => api(`/api/v1/mobile/comed/records/${encodeURIComponent(id)}/epikriz`)));
    } catch (error) {
      epikrizCache.set(id, {error: error.message});
    }
    render();
  }
}

// ------------------------------------------------------------ kayıt
function recBusy() {
  return !["idle", "error"].includes(rec.state);
}

function recClock() {
  const now = rec.state === "paused" ? rec.pausedAt : Date.now();
  const sec = Math.max(0, Math.floor((now - rec.startedAt - rec.pausedTotal) / 1000));
  return `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;
}

function renderRecorder(hasRecords = false) {
  const box = $("recorder");
  box.classList.toggle("quiet", rec.state === "idle" && hasRecords);
  if (rec.state === "idle" && currentPatient().notInList) {
    box.innerHTML = `<div class="sp-rec-title"><span class="dot"></span>Görüşme kaydı</div>
      <p class="sp-note">Bu hasta COMED iş listenizde görünmüyor. Kendi hastanızsa birkaç saniye içinde listeye
        eklenir; başka doktorun hastasına buradan kayıt alınmaz.</p>
      <button class="sp-btn rec wide" type="button" disabled>● Kaydı başlat</button>`;
    return;
  }
  if (rec.state === "idle" && hasRecords) {
    // Görüşme zaten kaydedildiyse yeni kayıt ikincil bir düğmedir.
    box.innerHTML = `<button class="sp-btn wide ghost-rec" type="button" data-rec="start"
      ${lock.allowed && page.kind === "card" ? "" : "disabled"}>● Yeni görüşme kaydı</button>`;
    return;
  }
  if (rec.state === "idle") {
    box.innerHTML = `<div class="sp-rec-title"><span class="dot"></span>Görüşme kaydı</div>
      <p class="sp-note">Görüşmeye başlarken kaydı başlatın. Bitince ses metne dökülür, raporlar ve COMED taslağı hazırlanır.</p>
      <button class="sp-btn rec wide" type="button" data-rec="start" ${lock.allowed && page.kind === "card" ? "" : "disabled"}>● Kaydı başlat</button>`;
    return;
  }
  if (rec.state === "recording" || rec.state === "paused") {
    const paused = rec.state === "paused";
    box.innerHTML = `<div class="sp-rec-title"><span class="dot ${paused ? "paused" : "live"}"></span>${paused ? "Duraklatıldı" : "Kaydediliyor"}</div>
      <div class="sp-clock${paused ? " paused" : ""}" id="rec-clock">${recClock()}</div>
      <div class="sp-meter${paused ? " paused" : ""}"><span id="rec-level"></span></div>
      <div class="sp-rec-actions">
        ${paused
          ? '<button class="sp-btn resume" type="button" data-rec="resume" title="Kayda devam et">▶ Devam et</button>'
          : '<button class="sp-btn pause" type="button" data-rec="pause" title="Kaydı duraklat; ses alınmaz">❚❚ Duraklat</button>'}
        <button class="sp-btn primary" type="button" data-rec="stop">■ Durdur ve analiz et</button>
        <button class="sp-btn ghost" type="button" data-rec="cancel" title="Kaydı sil, gönderme">İptal</button>
      </div>
      <p class="sp-note">${paused
        ? "Kayıt duraklatıldı; bu sürede ses alınmaz. Devam edince aynı kayda eklenir."
        : "Kayıt sürerken bu paneli kapatmayın; konuşurken seviye çubuğu hareket etmeli."}</p>`;
    return;
  }
  if (rec.state === "error") {
    box.innerHTML = `<div class="sp-rec-title"><span class="dot"></span>Kayıt gönderilemedi</div>
      <p class="sp-error">${esc(rec.error)}</p>
      <div class="sp-rec-actions">
        ${rec.blob ? '<button class="sp-btn primary" type="button" data-rec="retry">Tekrar dene</button>' : ""}
        <button class="sp-btn" type="button" data-rec="reset">Kapat</button>
      </div>`;
    return;
  }
  const steps = [["uploading", "Ses yükleniyor"], ["transcribing", "Metne dökülüyor"], ["analyzing", "Raporlar hazırlanıyor"]];
  const at = steps.findIndex(([key]) => key === rec.state);
  box.innerHTML = `<div class="sp-rec-title"><span class="dot"></span>${esc(rec.progress || "İşleniyor…")}</div>
    <div class="sp-steps">${steps.map(([, label], i) =>
      `<div class="sp-step ${i < at ? "done" : i === at ? "active" : ""}"><i>${i < at ? "✓" : ""}</i>${label}</div>`).join("")}</div>`;
}

function recSet(state, extra = {}) {
  Object.assign(rec, {state}, extra);
  render();
  syncRecordingFlag();
}

/* Duraklat / devam: MediaRecorder aynı kayda ekler. Duraklatılan süre saate
   ve sessizlik denetimine sayılmaz. */
function recPause() {
  if (!rec.media || rec.media.state !== "recording") return;
  rec.media.pause();
  recSet("paused", {pausedAt: Date.now()});
}

function recResume() {
  if (!rec.media || rec.media.state !== "paused") return;
  rec.media.resume();
  recSet("recording", {pausedTotal: rec.pausedTotal + (Date.now() - rec.pausedAt), pausedAt: 0});
}

/* Hastane yöneticisi panelindeki "Görüşmede" durumu: kayıt (duraklatılmış da)
   sürerken yarım dakikada bir yoklanır; ses gönderilince sunucu "analiz" der.
   Yoklama düşerse kayıt etkilenmez. */
function recLive(state) {
  const p = rec.patient || {};
  const patient = [p.patient_name, p.protocol_no || (p.visit_id ? `V-${p.visit_id}` : "")].filter(Boolean).join(" · ");
  api("/api/v1/mobile/live", {method: "POST", token: rec.token,
    body: JSON.stringify({state, patient: patient.slice(0, 160), client: "extension"})}).catch(() => {});
}

function recLiveStop() {
  clearInterval(rec.liveTimer);
  rec.liveTimer = null;
}

function recFilename(mime) {
  if ((mime || "").includes("mp4")) return "onenotes-kayit.m4a";
  if ((mime || "").includes("ogg")) return "onenotes-kayit.ogg";
  return "onenotes-kayit.webm";
}

function micError(error) {
  if (error && error.name === "NotFoundError") return "Mikrofon bulunamadı. Mikrofonun takılı olduğundan emin olun.";
  if (error && error.name === "NotReadableError") return "Mikrofon başka bir uygulama tarafından kullanılıyor.";
  return (error && error.message) || "Mikrofon açılamadı.";
}

async function openMic() {
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1},
    });
  } catch (error) {
    if (error && (error.name === "NotAllowedError" || error.name === "SecurityError")) {
      // Yan panel izin kutusu açamıyor; izin bir kez eklentinin kendi sekmesinde alınır.
      chrome.tabs.create({url: chrome.runtime.getURL("mic.html")});
      throw new Error("Mikrofon izni gerekiyor: açılan sekmede \"İzin ver\"e basın, sonra kaydı yeniden başlatın.");
    }
    throw new Error(micError(error));
  }
}

function recStopMeter() {
  clearInterval(rec.meterFrame);
  rec.meterFrame = null;
  if (rec.audioCtx) { Promise.resolve(rec.audioCtx.close()).catch(() => {}); rec.audioCtx = null; }
}

/* Seviye çubuğu ve sessizlik denetimi. requestAnimationFrame yerine aralıklı
   ölçülür: pencere küçültülünce kare çizilmiyor, ölçer duruyordu. Ölçer hiç
   çalışamadıysa (ses bağlamı askıda) kayıt "boş" sayılmaz. */
function recStartMeter(stream) {
  rec.peak = null;
  rec.meterLive = false;
  try {
    rec.audioCtx = new AudioContext();
    if (rec.audioCtx.state !== "running") Promise.resolve(rec.audioCtx.resume()).catch(() => {});
    const analyser = rec.audioCtx.createAnalyser();
    analyser.fftSize = 1024;
    rec.audioCtx.createMediaStreamSource(stream).connect(analyser);
    const buf = new Float32Array(analyser.fftSize);
    rec.peak = 0;
    rec.meterFrame = setInterval(() => {
      if (!rec.audioCtx || rec.audioCtx.state !== "running") return;
      rec.meterLive = true;
      analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += v * v;
      const rms = Math.sqrt(sum / buf.length);
      rec.peak = Math.max(rec.peak || 0, rms);
      const bar = $("rec-level");
      if (bar) {
        bar.style.width = `${Math.min(100, Math.round(rms * 900))}%`;
        bar.className = rms >= SIGNAL_THRESHOLD ? "on" : "";
      }
    }, 120);
  } catch (_) { rec.peak = null; }
}

function recReleaseMic() {
  recStopMeter();
  clearInterval(rec.timer);
  rec.timer = null;
  if (rec.stream) rec.stream.getTracks().forEach((t) => t.stop());
  rec.stream = null;
}

function recDiscard() {
  if (rec.media && rec.media.state !== "inactive") {
    rec.cancelled = true;
    rec.media.stop();
  }
  recReleaseMic();
}

async function recStart() {
  if (recBusy() || page.kind !== "card" || !lock.allowed) return;
  const patient = currentPatient();
  if (patient.notInList) return;
  try {
    rec.stream = await openMic();
  } catch (error) {
    recSet("error", {patient, error: error.message, blob: null});
    return;
  }
  rec.chunks = [];
  rec.blob = null;
  rec.transcription = null;
  const options = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
    ? {mimeType: "audio/webm;codecs=opus", audioBitsPerSecond: 64000}
    : {audioBitsPerSecond: 64000};
  rec.media = new MediaRecorder(rec.stream, options);
  rec.media.ondataavailable = (event) => { if (event.data.size > 0) rec.chunks.push(event.data); };
  rec.media.onstop = recFinished;
  const track = rec.stream.getAudioTracks()[0];
  if (track) {
    track.addEventListener("ended", () => {
      if (rec.media && rec.media.state !== "inactive") { rec.lost = true; rec.media.stop(); }
    });
  }
  rec.lost = false;
  rec.cancelled = false;
  rec.startedAt = Date.now();
  rec.token = saved.token;
  rec.pausedAt = 0;
  rec.pausedTotal = 0;
  rec.media.start(1000);
  recSet("recording", {patient, error: ""});
  recLive("recording");
  recLiveStop();
  rec.liveTimer = setInterval(() => recLive("recording"), 30 * 1000);
  recStartMeter(rec.stream);
  rec.timer = setInterval(() => { const clock = $("rec-clock"); if (clock) clock.textContent = recClock(); }, 500);
}

function recStop(cancel = false) {
  // Duraklatılmış kayıt da durdurulabilir.
  if (!rec.media || rec.media.state === "inactive") return;
  rec.cancelled = cancel;
  rec.media.stop();
}

function recFinished() {
  const mime = (rec.media && rec.media.mimeType) || "audio/webm";
  const blob = new Blob(rec.chunks, {type: mime});
  const peak = rec.meterLive ? rec.peak : null;
  recReleaseMic();
  recLiveStop();
  rec.media = null;
  rec.chunks = [];
  // Gönderilmeyecek kayıt: "Görüşmede" hemen düşer (gönderilende sunucu "analiz" yazar).
  if (rec.cancelled || rec.lost || (peak !== null && peak < SIGNAL_THRESHOLD) || blob.size < 1000) recLive("idle");
  if (rec.cancelled) { recSet("idle", {patient: null, blob: null}); toast("Kayıt iptal edildi, gönderilmedi."); return; }
  if (rec.lost) { recSet("error", {error: "Mikrofon bağlantısı kayıt sırasında kesildi.", blob: null}); return; }
  if (peak !== null && peak < SIGNAL_THRESHOLD) {
    recSet("error", {error: "Kayıtta ses algılanmadı; boş kayıt gönderilmedi. Mikrofonu kontrol edin.", blob: null});
    return;
  }
  if (blob.size < 1000) { recSet("error", {error: "Kayıt çok kısa veya boş; gönderilmedi.", blob: null}); return; }
  rec.blob = blob;
  rec.filename = recFilename(mime);
  recProcess();
}

async function recTranscribe() {
  recSet("uploading", {progress: "Ses sunucuya gönderiliyor…"});
  const form = new FormData();
  form.append("file", rec.blob, rec.filename);
  let job = await api("/api/v1/mobile/transcriptions", {method: "POST", body: form, token: rec.token});
  recSet("transcribing", {progress: "Ses metne dökülüyor…"});
  const until = Date.now() + JOB_LIMIT_MS;
  while (job.status !== "completed") {
    if (job.status === "failed") throw new Error(job.error || "Ses metne dökülemedi.");
    if (Date.now() > until) throw new Error("Ses dökümü çok uzun sürdü. Tekrar deneyin.");
    await new Promise((resolve) => setTimeout(resolve, JOB_POLL_MS));
    job = await api(`/api/v1/mobile/transcriptions/${encodeURIComponent(job.job_id)}`, {token: rec.token});
  }
  if (!String(job.transcript || "").trim()) throw new Error("Kayıtta çevrilebilir konuşma bulunamadı.");
  return {transcript: job.transcript, usage: job.usage || {}, audio_id: job.audio_id || job.job_id};
}

async function recAnalyze(tr) {
  recSet("analyzing", {progress: "Raporlar hazırlanıyor…"});
  const response = await api("/api/v1/mobile/analyze/stream", {
    method: "POST",
    raw: true,
    token: rec.token,
    body: JSON.stringify({
      transcript: tr.transcript,
      audio_id: tr.audio_id,
      stt_usage: tr.usage,
      source: "extension",
      client_version: chrome.runtime.getManifest().version,
      metadata: {platform: "extension", comed_patient: patientJson(rec.patient)},
    }),
  });
  if (!response.ok || !response.body) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || payload.error || `Analiz başlatılamadı (HTTP ${response.status})`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result = null;
  const handle = (line) => {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (event.type === "progress") {
      rec.progress = `Raporlar hazırlanıyor… (${Math.min(event.completed || 0, event.total || 3)}/${event.total || 3})`;
      renderRecorder();
    } else if (event.type === "error") {
      throw new Error(event.error + (event.error_id ? ` (hata kodu: ${event.error_id})` : ""));
    } else if (event.type === "result") {
      result = event.data;
    }
  };
  for (;;) {
    const {value, done} = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), {stream: !done});
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";
    lines.forEach(handle);
    if (done) break;
  }
  handle(buffer);
  if (!result) throw new Error("Analiz sonucu alınamadı.");
  if (result.kayit_hatasi || !result.kayit_id) {
    throw new Error(`Analiz bitti ama kayıt saklanamadı: ${result.kayit_hatasi || "bilinmeyen hata"}`);
  }
  return result;
}

async function recProcess() {
  try {
    // Döküm başarılıysa "Tekrar dene" yalnız analizi yineler, sesi yeniden göndermez.
    if (!rec.transcription) rec.transcription = await recTranscribe();
    const result = await recAnalyze(rec.transcription);
    recSet("idle", {patient: null, blob: null, transcription: null, progress: ""});
    toast("Görüşme analiz edildi. Kontrol edip formu doldurabilirsiniz.");
    await refresh();
    // Analiz biter bitmez epikriz açık gelir: doktor raporu panelden okur.
    if (!epikrizOpen.has(Number(result.kayit_id))) await toggleEpikriz(Number(result.kayit_id));
    const card = $(`record-${result.kayit_id}`);
    if (card) card.scrollIntoView({behavior: "smooth", block: "center"});
  } catch (error) {
    recSet("error", {error: error.message || String(error)});
  }
}

// ------------------------------------------------------------ COMED'e aktar
async function transfer(recordId, button) {
  const patient = currentPatient();
  button.disabled = true;
  try {
    const created = await api("/api/v1/mobile/comed/transfers", {
      method: "POST",
      body: JSON.stringify({record_id: Number(recordId), patient: patientJson(patient)}),
    });
    // Kart zaten bu sekmede açıksa yerinde dolar; değilse köprü kartı açar.
    if (!(page.kind === "card" && page.visitId === String(patient.visit_id))) {
      const url = created.clinical_card_url || patient.clinical_card_url;
      if (url) await sendMessage({type: "onenotes-open-comed", url});
    }
    toast("Form dolduruluyor: COMED kartına yazılıyor. Kontrol edip Kaydet'e siz basın.");
    watchTransfer(created.id);
    await refresh();
  } catch (error) {
    toast(error.message, true);
    button.disabled = false;
  }
}

function watchTransfer(id) {
  if (!id || watching.has(id)) return;
  watching.add(id);
  let last = "";
  const tick = async () => {
    try {
      const fresh = await api(`/api/v1/mobile/comed/transfers/${id}`);
      if (fresh.status !== last) {
        last = fresh.status;
        await refresh();
      }
      if (["ready_for_review", "completed", "failed"].includes(fresh.status) || fresh.stale) {
        watching.delete(id);
        toast((TRANSFER_TEXT[fresh.status] || ["Aktarım takıldı"])[0], fresh.status === "failed" || fresh.stale);
        return;
      }
    } catch (_) {
      watching.delete(id);
      return;
    }
    setTimeout(tick, TRANSFER_POLL_MS);
  };
  setTimeout(tick, TRANSFER_POLL_MS);
}

// ------------------------------------------------------------ olaylar
document.addEventListener("click", async (event) => {
  const target = event.target.closest("button");
  if (!target) return;
  if (target.dataset.rec) {
    const act = target.dataset.rec;
    if (act === "start") recStart();
    else if (act === "pause") recPause();
    else if (act === "resume") recResume();
    else if (act === "stop") recStop(false);
    else if (act === "cancel") recStop(true);
    else if (act === "retry") recProcess();
    else if (act === "reset") recSet("idle", {patient: null, blob: null, transcription: null, error: ""});
    return;
  }
  if (target.dataset.visit) {
    const item = data.worklist.find((p) => String(p.visit_id) === target.dataset.visit);
    if (!item || !item.clinical_card_url) return toast("Bu hastanın kart adresi yok. COMED iş listesini yenileyin.", true);
    const opened = await sendMessage({type: "onenotes-open-comed", url: item.clinical_card_url});
    if (!opened.ok) toast(opened.error || "COMED kartı açılamadı", true);
    showList = false;
    return;
  }
  if (target.dataset.transfer) return transfer(target.dataset.transfer, target);
  if (target.dataset.delete) {
    deleteAsk = Number(target.dataset.delete);
    return renderCard();
  }
  if (target.dataset.deleteNo) {
    deleteAsk = null;
    return renderCard();
  }
  if (target.dataset.deleteYes) return deleteRecord(Number(target.dataset.deleteYes), target);
  if (target.dataset.epikriz) return toggleEpikriz(Number(target.dataset.epikriz));
  if (target.dataset.repJump) return $(target.dataset.repJump)?.scrollIntoView({behavior: "smooth", block: "start"});
  if (target.id === "reload-comed") {
    if (page.comedTabId) chrome.tabs.reload(page.comedTabId).catch(() => {});
    return;
  }
  if (target.id === "gate-logout") {
    $("logout").click();
    return;
  }
  if (target.id === "go-comed") {
    if (page.comedTabId) chrome.tabs.update(page.comedTabId, {active: true}).catch(() => {});
    return;
  }
  if (target.dataset.openPanel) {
    chrome.tabs.create({url: `${apiBase()}/doctor`});
    return;
  }
  if (target.id === "back") {
    showList = true;
    render();
    return;
  }
  if (target.id === "open-comed") {
    const url = data.webBase || saved.comedWebBase;
    if (url) chrome.tabs.create({url});
  }
});

$("q").addEventListener("input", renderList);

// Chrome izin penceresi yalnız tıklamanın içinden açılır: request ilk iş.
$("banner").addEventListener("click", async (event) => {
  if (event.target.closest("#bind-comed") && lock.confirm && lock.comedUser) {
    try {
      await api("/api/v1/mobile/comed/bridge/bind", {method: "POST", headers: {
        "X-OneNotes-Comed-Host": lock.host, "X-OneNotes-Comed-User": lock.comedUser}});
      lock.checkedAt = 0;
      toast("COMED hesabınız OneNotes'a bağlandı.");
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
    return;
  }
  if (!event.target.closest("#grant-site") || !page.permission) return;
  const origin = `${page.permission.origin}/*`;
  const granted = await chrome.permissions.request({origins: [origin]}).catch(() => false);
  if (!granted) return;
  await sendMessage({type: "onenotes-sites-refresh"});
  await readPage();
  render();
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local" || !Object.keys(changes).some((key) => SAVED_KEYS.includes(key))) return;
  chrome.storage.local.get(SAVED_KEYS, (value) => {
    const wasLinked = Boolean(saved.token);
    saved = value || {};
    if (changes.comedSites || changes.comedSessionUsers) readPage();
    if (wasLinked && !saved.token && !recBusy()) {
      recDiscard();
      recSet("idle", {patient: null, blob: null, transcription: null, error: ""});
    }
    if (!wasLinked && saved.token) refresh();
    else render();
  });
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && saved.token) refresh();
});

chrome.storage.local.get(SAVED_KEYS, async (value) => {
  saved = value || {};
  render();
  await readPage();
  scheduleRefresh();
});
