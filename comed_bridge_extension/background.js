importScripts("config.js");
importScripts("yenilikler.js");

const DEFAULT_API = ONENOTES_API;
// Eklentinin çalıştığı COMED adresleri sunucudan gelir (Yönetim Merkezi >
// Eklenti ayarları; bridge/config). Listede olmayan sitede eklenti hiçbir şey
// yapmaz; yeni hastane adresi için mağazaya yeni paket gerekmez. İçerik
// betikleri manifestte değil, bu listeye göre çalışma anında kaydedilir.
const COMED_SITES_KEY = "comedSites";
// content_ui.js: balonu küçült/gizle ve gölge fare (content.js kurye kalsın diye ayrı).
const SITE_SCRIPT_IDS = ["onenotes-page-trace", "onenotes-content", "onenotes-content-ui"];
const SITES_ALARM = "onenotes-sites";
let comedSites = [];
const sitesReady = chrome.storage.local.get(COMED_SITES_KEY)
  .then((value) => { comedSites = value[COMED_SITES_KEY] || []; })
  .catch(() => {});
const PENDING_COMED_KEY = "pendingComedNavigation";
const DEV_HASH_KEY = "devExtensionHash";
// Panelden gelen bağlantı isteği yalnız bu kökenlerden kabul edilir.
const LINKABLE_ORIGINS = ONENOTES_DEV
  ? [ONENOTES_API, "http://localhost:8000", "http://127.0.0.1:8000"]
  : [ONENOTES_API];

/* Eklenti guncellendiginde acik sekmelerdeki content script'ler sahipsiz
   kalir. Doktora "sayfayi yenileyin" dedirtmemek icin ONENOTES PANELI
   sekmelerini kendimiz yeniliyoruz.

   COMED sekmeleri BILEREK yenilenmez: doldurulmus bir muayene formu varsa
   tarayici "siteden ayrilmak istiyor musunuz?" diye soruyor ve doktorun
   kaydedilmemis verisi riske giriyor. COMED tarafindaki kopru zaten doktorun
   bir sonraki sayfa gecisinde kendiliginden toparliyor. */
const BRIDGE_PANEL_PAGES = LINKABLE_ORIGINS.map((origin) => `${origin}/*`);

// Simgeye basınca yan panel açılır (eski açılır pencerenin yerine). Her
// arka plan başlangıcında yeniden söylenir; Chrome ayarı kalıcı tutar.
if (chrome.sidePanel?.setPanelBehavior) {
  chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true}).catch(() => {});
}

// Güncelleme rozeti: yeni sürüm gelince simgede "NEW", üstüne gelince yenilikler.
// Rozet doktor yan paneli açana kadar durur (Chrome yeniden başlasa da geri konur);
// paneli açınca sidepanel.js rozeti kaldırır ve başlığı "OneNotes"a döndürür.

async function showUpdateBadge(version) {
  const notes = (typeof ONENOTES_YENILIKLER === "object" && ONENOTES_YENILIKLER[version]) || [];
  const title = [`OneNotes ${version} güncellendi`, ...notes.map((note) => `• ${note}`),
    "Yenilikleri görmek için tıklayın."].join("\n");
  try {
    await chrome.action.setBadgeText({text: "NEW"});
    await chrome.action.setBadgeBackgroundColor({color: "#4b7f17"});
    await chrome.action.setBadgeTextColor?.({color: "#ffffff"});
    await chrome.action.setTitle({title});
  } catch (_) {
    // Rozet gösterilemezse eklenti yine çalışır.
  }
}

chrome.storage.local.get("whatsNewPending").then(({whatsNewPending}) => {
  if (whatsNewPending === chrome.runtime.getManifest().version) showUpdateBadge(whatsNewPending);
}).catch(() => {});

chrome.runtime.onInstalled.addListener(async (details) => {
  const version = chrome.runtime.getManifest().version;
  if (details?.reason === "update" && details.previousVersion !== version) {
    await chrome.storage.local.set({whatsNewPending: version});
    showUpdateBadge(version);
  }
  try {
    const tabs = await chrome.tabs.query({url: BRIDGE_PANEL_PAGES});
    for (const tab of tabs) {
      chrome.tabs.reload(tab.id, {bypassCache: false}).catch(() => {});
    }
  } catch (_) {
    // Sekme erisimi yoksa sessiz gec; kopru bir sonraki yenilemede toparlar.
  }
});

function parsedUrl(value) {
  try { return new URL(value); } catch (_) { return null; }
}

function comedSiteFor(value) {
  const url = parsedUrl(value);
  if (url?.protocol !== "https:") return null;
  return comedSites.find((site) => site.origin === url.origin) || null;
}

function isComedUrl(value) {
  return Boolean(comedSiteFor(value));
}

// Sitenin içerik betiği kalıbına uyan sayfa mı (ör. .../tr-tr/medical/...).
function onSitePages(site, value) {
  return String(value || "").startsWith(String(site.match || "").replace(/\*$/, ""));
}

// Chrome'un izin verdiği siteler: *.comed.mlpcare.com kurulumda gelir; başka
// alan adını doktor yan panelden bir kez onaylar (isteğe bağlı izin).
async function grantedSites() {
  await sitesReady;
  const granted = [];
  for (const site of comedSites) {
    try {
      if (await chrome.permissions.contains({origins: [`${site.origin}/*`]})) granted.push(site);
    } catch (_) {
      // Geçersiz kayıt diğerlerini engellemesin.
    }
  }
  return granted;
}

// Kayıtlar üst üste binmesin ("Duplicate script ID"): eşitlemeler sırayla.
let siteScriptChain = Promise.resolve();
function syncSiteScripts() {
  siteScriptChain = siteScriptChain.then(registerSiteScripts, registerSiteScripts);
  return siteScriptChain;
}

async function registerSiteScripts() {
  const matches = (await grantedSites()).map((site) => site.match);
  try {
    const existing = await chrome.scripting.getRegisteredContentScripts({ids: SITE_SCRIPT_IDS});
    if (existing.length) {
      await chrome.scripting.unregisterContentScripts({ids: existing.map((item) => item.id)});
    }
    if (!matches.length) return;
    await chrome.scripting.registerContentScripts([
      {id: SITE_SCRIPT_IDS[0], matches, js: ["page_trace.js"], runAt: "document_start",
        world: "MAIN", persistAcrossSessions: true},
      {id: SITE_SCRIPT_IDS[1], matches, js: ["content.js"], runAt: "document_idle",
        persistAcrossSessions: true},
      {id: SITE_SCRIPT_IDS[2], matches, js: ["content_ui.js"], runAt: "document_idle",
        persistAcrossSessions: true},
    ]);
  } catch (error) {
    devLog(`COMED içerik betikleri kaydedilemedi: ${error?.message || error}`);
  }
}

// Site listesini sunucudan yenile. Bağlı değilken ya da sunucuya ulaşılamazsa
// eldeki son liste kullanılır.
async function refreshSites() {
  await sitesReady;
  try {
    const config = await onenotesFetch("/api/v1/mobile/comed/bridge/config");
    if (Array.isArray(config.sites)) {
      comedSites = config.sites;
      await chrome.storage.local.set({[COMED_SITES_KEY]: comedSites});
    }
  } catch (error) {
    devLog(`COMED site listesi alınamadı: ${error?.message || error}`);
  }
  await syncSiteScripts();
}

function isComedAuthUrl(value) {
  const url = parsedUrl(value);
  return isComedUrl(value) && /\/auth\/?$/i.test(url.pathname);
}

function sameComedTarget(first, second) {
  const left = parsedUrl(first);
  const right = parsedUrl(second);
  if (!left || !right) return false;
  const path = (url) => url.pathname.replace(/\/+$/, "") || "/";
  return left.origin === right.origin && path(left) === path(right)
    && left.search === right.search;
}

async function sessionGet(key) {
  return (await chrome.storage.session.get(key))[key] || null;
}

async function sessionSet(key, value) {
  await chrome.storage.session.set({[key]: value});
}

async function sessionRemove(key) {
  await chrome.storage.session.remove(key);
}

/* "Siteden çıkılsın mı?" uyarısını bu tek yönlendirme için bastır.
   Bayrak doğrudan sayfaya yazılır (sessionStorage, page_trace.js okur); içerik
   betiğine mesaja güvenilmez: eklenti yeni yenilendiyse sekmedeki eski kopya
   sahipsizdir ve mesaj hiç ulaşmaz (12 Kasım canlı testinde uyarı böyle çıktı). */
const SUPPRESS_RELOAD_PROMPT_KEY = "onenotes-comed-suppress-reload-prompt-once";

// Arka plandaki (dondurulmuş) sekmede executeScript hiç dönmeyebiliyor;
// beklemeyi sınırla ki bir sekme diğerlerini de kilitlemesin.
function withTimeout(promise, ms, label) {
  return Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error(`${label} ${ms / 1000} sn'de dönmedi`)), ms)),
  ]);
}

async function openVisitInPage(tabId, visitId) {
  try {
    const response = await withTimeout(
      chrome.tabs.sendMessage(tabId, {type: "onenotes-open-visit", visitId: String(visitId)}),
      2000, "kart açma");
    return Boolean(response?.ok);
  } catch (_) {
    return false;
  }
}

async function suppressUnloadPrompt(tabId) {
  try {
    // Uyarıyı doğrudan sayfada (MAIN) kapat: sayfadaki page_trace.js'e güvenmez.
    // Eklenti yeniden yüklenince açık COMED sekmesindeki eski betik sahipsiz kalıyor
    // ve uyarı yine çıkıyordu (26 Kasım). Yakalama aşamasındaki dinleyici, COMED'in
    // kendi beforeunload dinleyicilerinden önce çalışır ve onları durdurur; yalnız
    // bu tek yönlendirme için (once) ve 15 sn içinde.
    await withTimeout(chrome.scripting.executeScript({
      target: {tabId},
      world: "MAIN",
      func: (key) => {
        try { sessionStorage.setItem(key, String(Date.now())); } catch (_) {}
        const until = Date.now() + 15000;
        window.onbeforeunload = null;
        window.addEventListener("beforeunload", (event) => {
          if (Date.now() > until) return;
          event.stopImmediatePropagation();
          delete event.returnValue;
        }, {capture: true, once: true});
      },
      args: [SUPPRESS_RELOAD_PROMPT_KEY],
      injectImmediately: true,
    }), 2500, "uyarı bastırma");
    return;
  } catch (_) {
    // Sekme donmuş ya da erişilemiyorsa içerik betiğine mesajla dene.
  }
  await chrome.tabs
    .sendMessage(tabId, {type: "onenotes-suppress-unload-prompt"})
    .catch(() => {});
}

/* Doktor panelindeki balon için: eklenti bağlı mı, COMED sekmesi açık ve
   köprü canlı mı? Kalp atışı content.js'in sayfaya yazdığı zaman damgası. */
async function bridgeStatusSummary() {
  await sitesReady;
  const {token, displayName, username} = await chrome.storage.local.get(["token", "displayName", "username"]);
  const tabs = (await chrome.tabs.query({})).filter((tab) => isComedUrl(tab.url));
  let alive = false;
  for (const tab of tabs) {
    try {
      const [probe] = await withTimeout(chrome.scripting.executeScript({
        target: {tabId: tab.id},
        func: () => Number(document.documentElement.getAttribute("data-onenotes-content-beat") || 0),
      }), 1500, "kalp atışı");
      if (Date.now() - Number(probe?.result || 0) < 90000) alive = true;
    } catch (_) {
      // Donmuş sekme: bir sonraki yoklamada tekrar bakılır.
    }
  }
  return {
    linked: Boolean(token),
    displayName: displayName || username || "",
    comedOpen: tabs.length > 0,
    comedAlive: alive,
  };
}

/* 2 Aralık 2026: COMED'de başka doktor açıkken yan paneldeki listeden hastaya
   basınca kart o doktorun COMED oturumunda açılıyordu. Kart yalnız eklentideki
   hesabın COMED oturumunda açılır (yan panel ve doktor paneli bu yoldan açar).
   COMED'e henüz girilmediyse kart giriş ekranında açılır; girişten sonra köprü
   yine denetler. */
async function assertComedOwner(host, tabId) {
  let comedUser = "";
  try {
    const tabUsers = (await sessionGet("comedTabUsers")) || {};
    const value = await chrome.storage.local.get(["comedSessionUsers"]);
    comedUser = String((tabId && tabUsers[tabId]) || value.comedSessionUsers?.[host]?.id || "");
  } catch (_) {
    comedUser = "";
  }
  if (!comedUser) return;
  const check = await onenotesFetch("/api/v1/mobile/comed/bridge/config", {headers: {
    "X-OneNotes-Comed-Host": host, "X-OneNotes-Comed-User": comedUser, "X-OneNotes-Comed-Check": "1"}});
  if (["mismatch", "confirm"].includes(check.comed_user_state)) {
    throw new Error(check.comed_user_message || "COMED'de açık doktor eklentideki hesapla eşleşmiyor");
  }
}

async function openComedTarget(rawUrl, sender) {
  await sitesReady;
  const target = parsedUrl(rawUrl);
  if (!target || !isComedUrl(target.href)) {
    throw new Error("Geçersiz COMED hasta kartı adresi");
  }

  const visitOf = (url) => parsedUrl(url)?.pathname.match(/\/hasta-tibbi-karti\/(\d+)\//)?.[1] || "";
  const targetVisit = visitOf(target.href);
  const allTabs = await chrome.tabs.query({});
  const comedTabs = allTabs.filter((tab) => isComedUrl(tab.url)
    && !(visitOf(tab.url) && visitOf(tab.url) !== targetVisit));
  const sameWindow = comedTabs.filter((tab) => tab.windowId === sender?.tab?.windowId);
  const candidates = sameWindow.length ? sameWindow : comedTabs;
  const tab = candidates.sort((a, b) => {
    const score = (item) => item.url === target.href ? 3 : isComedAuthUrl(item.url) ? 1 : 2;
    return score(b) - score(a) || Number(b.active) - Number(a.active)
      || (b.lastAccessed || 0) - (a.lastAccessed || 0);
  })[0];

  await assertComedOwner(target.hostname, tab?.id);

  let selected;
  if (tab) {
    await sessionSet(PENDING_COMED_KEY, {
      tabId: tab.id,
      url: target.href,
      createdAt: Date.now(),
    });
    // Aynı hastanın kartı (kart kimliği adreste olsun olmasın) zaten açıksa yeniden
    // yüklenmez: doktorun yazdıkları gitmesin.
    let yonlendirilecek = !sameComedTarget(tab.url, target.href)
      && !(targetVisit && visitOf(tab.url) === targetVisit);
    // Hasta COMED iş listesinde görünüyorsa satırdaki "Göreve Git"e basılır:
    // sayfa yeniden yüklenmez, "Siteden çıkılsın mı?" sorusu çıkmaz.
    const visitId = target.pathname.match(/\/hasta-tibbi-karti\/(\d+)\//)?.[1];
    if (yonlendirilecek && visitId && await openVisitInPage(tab.id, visitId)) {
      yonlendirilecek = false;
      await sessionRemove(PENDING_COMED_KEY);
    }
    if (yonlendirilecek) {
      /* COMED'de yarim kalmis bir form varsa tarayici "Siteden cikilsin mi?"
         kutusunu aciyor ve doktor her aktarimda onunla ugrasiyordu. Sekmeyi
         yonlendirmeden ONCE content.js'e haber verip bu tek cikisi
         sessizlestiriyoruz (page_trace.js'teki dinleyici halleder). */
      await suppressUnloadPrompt(tab.id);
    }
    selected = await chrome.tabs.update(tab.id, {
      active: true,
      ...(yonlendirilecek ? {url: target.href} : {}),
    });
    await chrome.windows.update(tab.windowId, {focused: true}).catch(() => {});
    if (sameComedTarget(tab.url, target.href)) await sessionRemove(PENDING_COMED_KEY);
  } else {
    // Dogrudan hedef adresle ac. Onceden "about:blank" acilip ardindan
    // yonlendiriliyordu; ikinci adim basarisiz olursa doktorun onunde BOS
    // bir sekme kaliyordu.
    selected = await chrome.tabs.create({url: target.href, active: true});
    await sessionSet(PENDING_COMED_KEY, {
      tabId: selected.id,
      url: target.href,
      createdAt: Date.now(),
    });
  }
  return {
    reused: Boolean(tab),
    tabId: selected.id,
    waitingForLogin: isComedAuthUrl(selected.url),
  };
}

chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  await sitesReady;
  if (changeInfo.status !== "complete" || !isComedUrl(tab.url)) return;
  const pending = await sessionGet(PENDING_COMED_KEY);
  if (!pending || pending.tabId !== tabId) return;
  if (Date.now() - pending.createdAt > 30 * 60 * 1000) {
    await sessionRemove(PENDING_COMED_KEY);
    return;
  }
  if (isComedAuthUrl(tab.url)) return;
  await sessionRemove(PENDING_COMED_KEY);
  if (!sameComedTarget(tab.url, pending.url)) {
    await suppressUnloadPrompt(tabId);
    await chrome.tabs.update(tabId, {url: pending.url, active: true});
  }
});

/* ---- COMED'e girince şifresiz giriş (Microsoft kurum hesabı) ----
   Eklentide şifre sorulmaz. COMED'de oturum açık görülünce (ya da yan panel
   açılınca) eklenti, Chrome'un kimlik penceresinde (chrome.identity) OneNotes'un
   Microsoft girişini SESSİZCE dener: doktorun tarayıcısında Microsoft oturumu
   açıksa hiçbir şey sorulmadan bağlanır. Açık değilse yan panelde tek bir
   "Microsoft ile giriş yap" düğmesi çıkar (şifreyi Microsoft'un kendi sayfası
   ister, OneNotes görmez). COMED'deki doktorla eşleşme sunucuda (personel
   numarası) ayrıca sınanır.

   Güvenlik: tek kullanımlık kodu sunucu üretir ve yalnız bu eklentinin
   chromiumapp.org adresine yönlendirerek verir; kod, burada üretilen ve hiç
   ağa çıkmayan doğrulayıcı (PKCE) olmadan oturuma çevrilemez. */
const AUTO_LOGIN_KEY = "autoLoginState";
const SILENT_RETRY_MS = 60 * 1000;          // sessiz deneme en çok dakikada bir
const SILENT_AFTER_NO_SESSION_MS = 3 * 60 * 1000;
const SILENT_AFTER_ACCOUNT_MS = 30 * 60 * 1000;   // hesap yok / kurum açılmamış
let autoLoginRunning = null;

function b64url(bytes) {
  let text = "";
  for (const byte of new Uint8Array(bytes)) text += String.fromCharCode(byte);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function pkcePair() {
  const verifier = b64url(crypto.getRandomValues(new Uint8Array(48)));
  const challenge = b64url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
  return {verifier, challenge};
}

function looksLikeComed(value) {
  const url = parsedUrl(value);
  if (!url || url.protocol !== "https:") return false;
  return Boolean(comedSiteFor(value)) || url.hostname.endsWith(".comed.mlpcare.com");
}

async function comedLoginHint() {
  try {
    const value = await chrome.storage.local.get(["comedSessionUsers"]);
    const users = Object.values(value.comedSessionUsers || {});
    users.sort((a, b) => (b?.at || 0) - (a?.at || 0));
    return String(users.find((user) => user?.email)?.email || "");
  } catch (_) {
    return "";
  }
}

async function storeLogin(payload, fallbackName = "") {
  const user = payload.user || {};
  if (user.role !== "doctor" || !payload.access_token) throw new Error("Eklentiye doktor hesabıyla giriş yapın");
  await chrome.storage.local.set({
    apiBase: DEFAULT_API,
    username: user.username || fallbackName,
    displayName: user.display_name || user.username || fallbackName,
    hospitalName: user.hospital?.name || "",
    comedWebBase: user.hospital?.comed_web_base || "",
    token: payload.access_token,
  });
}

/** En son görülen COMED oturumu (ana makine ve personel numarası). */
async function latestComedUser() {
  try {
    const value = await chrome.storage.local.get(["comedSessionUsers"]);
    const [host, user] = Object.entries(value.comedSessionUsers || {})
      .sort((a, b) => (b[1]?.at || 0) - (a[1]?.at || 0))[0] || [];
    return {host: host || "", id: String(user?.id || "")};
  } catch (_) {
    return {host: "", id: ""};
  }
}

/** Doktor panelinde açık oturum varsa eklentiyi o doktora bağla (doctor_bridge.js'in yaptığının sekmesiz hâli). */
async function linkFromPanelSession() {
  try {
    const response = await fetch(`${DEFAULT_API.replace(/\/$/, "")}/doctor/api/extension-token`, {
      credentials: "include", headers: {Accept: "application/json"},
    });
    if (!response.ok) return {ok: false};
    const payload = await response.json();
    if (!payload?.access_token) return {ok: false};
    // Ortak bilgisayar: panelde açık doktor COMED'de oturum açan doktor değilse bağlanma.
    const comed = await latestComedUser();
    if (comed.host && comed.id) {
      const check = await fetch(`${DEFAULT_API.replace(/\/$/, "")}/api/v1/mobile/comed/bridge/config`, {
        headers: {Accept: "application/json", Authorization: `Bearer ${payload.access_token}`,
          "X-OneNotes-Comed-Host": comed.host, "X-OneNotes-Comed-User": comed.id, "X-OneNotes-Comed-Check": "1"},
      }).then((r) => r.json()).catch(() => ({}));
      if (check.comed_user_state === "mismatch") {
        devLog(`panel oturumu (${payload.username}) COMED'deki doktor değil; bağlanmadı`);
        return {ok: false, mismatch: true};
      }
    }
    await storeLogin({access_token: payload.access_token,
      user: {role: "doctor", username: payload.username, display_name: payload.display_name, hospital: payload.hospital}});
    return {ok: true, username: payload.username};
  } catch (_) {
    return {ok: false};
  }
}

/** Microsoft girişi. interactive=false: yalnız açık Microsoft oturumuyla, hiç pencere açmadan. */
async function autoLogin({interactive = false, reason = ""} = {}) {
  if (autoLoginRunning) return autoLoginRunning;
  autoLoginRunning = (async () => {
    const {token, autoLogin: enabled} = await chrome.storage.local.get(["token", "autoLogin"]);
    if (token) return {ok: true, already: true};
    // Ayarlardan kapatıldıysa yalnız doktorun kendi bastığı düğme giriş yapar.
    if (!interactive && enabled === false) return {ok: false, code: "disabled", error: "", throttled: true};
    // Önce doktor panelinin açık oturumu (doktor panele Microsoft ile girer): ayrı
    // bir giriş istenmez. Eklenti bu adrese izinli olduğundan panel çerezi gider;
    // oturum yoksa 401 döner ve Microsoft yoluna geçilir. Eklentideki hesap COMED'deki
    // doktorla eşleşmezse sunucu köprüyü yine durdurur. Pencere açmadığı için
    // aşağıdaki bekleme süresinden muaf.
    const panel = await linkFromPanelSession();
    if (panel.ok) {
      await sessionRemove(AUTO_LOGIN_KEY);
      devLog(`panel oturumuyla bağlandı (${reason || "?"}): ${panel.username}`);
      return {ok: true, via: "panel"};
    }
    // Eklenti yalnız OneNotes oturumuyla bağlanır; oturum yoksa sessiz Microsoft
    // girişi yapılmaz (doktor her yerden çıktıysa eklenti de çıkık kalmalı).
    if (!interactive) return {ok: false, code: "login_required", error: ""};
    const state = (await sessionGet(AUTO_LOGIN_KEY)) || {};
    if (!interactive && state.until && Date.now() < state.until) {
      return {ok: false, error: state.error || "", code: state.code || "", throttled: true};
    }
    if (!chrome.identity?.launchWebAuthFlow) return {ok: false, error: "Chrome kimlik penceresi yok", code: "unsupported"};
    const {verifier, challenge} = await pkcePair();
    const redirect = chrome.identity.getRedirectURL("onenotes");
    const hint = await comedLoginHint();
    const query = new URLSearchParams({next: "/extension", ext_redirect: redirect, app_challenge: challenge});
    if (!interactive) query.set("silent", "1");
    if (hint) query.set("hint", hint);
    const markFailure = async (code, error) => {
      const wait = code === "account" ? SILENT_AFTER_ACCOUNT_MS
        : ["interaction_required", "login_required", "account_selection_required"].includes(code)
          ? SILENT_AFTER_NO_SESSION_MS : SILENT_RETRY_MS;
      await sessionSet(AUTO_LOGIN_KEY, {until: Date.now() + wait, code, error});
      devLog(`otomatik giriş olmadı (${reason || "?"}): ${code} ${error}`);
      return {ok: false, code, error};
    };
    let responseUrl = "";
    try {
      responseUrl = await chrome.identity.launchWebAuthFlow({
        url: `${DEFAULT_API.replace(/\/$/, "")}/auth/microsoft/start?${query}`,
        interactive,
        // Sessiz denemede Microsoft sayfası kendi kendine (JS ile) dönebilsin.
        abortOnLoadForNonInteractive: false,
        timeoutMsForNonInteractive: 20000,
      });
    } catch (error) {
      return markFailure(interactive ? "cancelled" : "interaction_required",
        interactive ? "Giriş penceresi kapatıldı." : String(error?.message || error));
    }
    const back = parsedUrl(responseUrl);
    const params = back ? back.searchParams : new URLSearchParams();
    if (!params.get("code")) {
      return markFailure(params.get("error") || "login_failed",
        params.get("message") || "Microsoft girişi tamamlanamadı.");
    }
    const response = await fetch(`${DEFAULT_API.replace(/\/$/, "")}/api/v1/mobile/auth/sso/extension`, {
      method: "POST",
      headers: {"Content-Type": "application/json", Accept: "application/json"},
      body: JSON.stringify({code: params.get("code"), verifier}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) return markFailure("exchange", payload.detail || `HTTP ${response.status}`);
    await storeLogin(payload);
    await sessionRemove(AUTO_LOGIN_KEY);
    devLog(`otomatik giriş tamam (${reason || "?"}): ${payload.user?.username}`);
    return {ok: true};
  })().catch((error) => ({ok: false, code: "error", error: String(error?.message || error)}))
    .finally(() => { autoLoginRunning = null; });
  return autoLoginRunning;
}

/* COMED'den çıkış = OneNotes'tan çıkış. Yan panelde kayıt sürüyorsa görüşme
   kaybolmasın diye çıkış kayıt bitene kadar bekletilir (yan panel yapar). */
async function recordingNow() {
  const value = await sessionGet("recordingActive");
  return typeof value === "number" && Date.now() - value < 20000;
}

async function comedLoggedOut(host) {
  const {logoutWithComed} = await chrome.storage.local.get(["logoutWithComed"]);
  if (logoutWithComed === false) return {ok: true, skipped: "setting"};
  if (await recordingNow()) {
    await sessionSet("pendingComedLogout", {host, at: Date.now()});
    return {ok: true, deferred: true};
  }
  await logoutExtension(`COMED çıkışı (${host})`, {everywhere: true});
  return {ok: true};
}

/* 5 Aralık 2026: COMED oturumu yoksa eklenti açık kalmasın. Bu girişte COMED'de
   oturum görüldükten sonra hiçbir sekmede oturum kalmadıysa (sekme/tarayıcı
   kapandı, COMED boş sayfada kaldı ya da oturumu düştü) COMED_GONE_MS sonra
   eklenti çıkar ve doktorun OneNotes oturumları sunucuda da kapanır (doktor
   paneli dahil). COMED'de başka doktor açıksa (sunucu "mismatch" der) eski
   doktorun oturumu hemen kapanır. Kayıt sürerken beklenir. Sekmeye
   ulaşılamıyorsa (donmuş sekme, izin yok) oturum var sayılır: şüphede
   çıkarılmaz. COMED hiç açılmadıysa (yalnız doktor paneli) dokunulmaz. */
const COMED_GONE_MS = 90 * 1000;
const MISMATCH_RECHECK_MS = 2 * 60 * 1000;
let comedWatchRunning = null;
const mismatchCheckedAt = {};

async function comedTabSessions() {
  await sitesReady;
  const found = {any: false, unknown: false, users: []};
  let tabs = [];
  try { tabs = (await chrome.tabs.query({})).filter((tab) => isComedUrl(tab.url)); } catch (_) { tabs = []; }
  for (const tab of tabs) {
    const url = parsedUrl(tab.url);
    if (/\/(auth|login)\/?$/i.test(url.pathname)) continue;
    try {
      const [probe] = await withTimeout(chrome.scripting.executeScript({
        target: {tabId: tab.id},
        // COMED oturumdaki personeli kendi sessionStorage'ında tutar (bkz. content.js).
        func: () => {
          try {
            const v = JSON.parse(sessionStorage.getItem("auth-personnel") || "null");
            return String(v?.id ?? "").replace(/\D/g, "").slice(0, 20);
          } catch (_) { return ""; }
        },
      }), 1500, "COMED oturumu");
      const id = String(probe?.result || "");
      if (id) {
        found.any = true;
        found.users.push({host: url.hostname, id});
      }
    } catch (_) {
      found.unknown = true;
    }
  }
  return found;
}

async function comedWatch(reason = "", {fresh = false} = {}) {
  if (comedWatchRunning) return comedWatchRunning;
  comedWatchRunning = (async () => {
    const {token, logoutWithComed, comedSeenAt} = await chrome.storage.local.get(["token", "logoutWithComed", "comedSeenAt"]);
    if (!token) return {ok: true, skipped: "no-token"};
    const sessions = await comedTabSessions();
    if (sessions.any || sessions.unknown) {
      await sessionRemove("comedGoneSince");
      if (sessions.any && !comedSeenAt) await chrome.storage.local.set({comedSeenAt: Date.now()});
      for (const user of sessions.users) {
        // Aynı COMED doktoru için sunucuya en sık 2 dakikada bir sorulur; doktor değişince hemen.
        const key = `${token.slice(-12)}|${user.host}|${user.id}`;
        if (!fresh && Date.now() - (mismatchCheckedAt[key] || 0) < MISMATCH_RECHECK_MS) continue;
        mismatchCheckedAt[key] = Date.now();
        let check = {};
        try {
          check = await onenotesFetch("/api/v1/mobile/comed/bridge/config", {headers: {
            "X-OneNotes-Comed-Host": user.host, "X-OneNotes-Comed-User": user.id, "X-OneNotes-Comed-Check": "1"}});
        } catch (_) {
          continue;
        }
        if (check.comed_user_state !== "mismatch") continue;
        if (await recordingNow()) {
          delete mismatchCheckedAt[key];
          return {ok: true, deferred: true};
        }
        await logoutExtension(`COMED'de başka doktor (${user.host})`, {everywhere: true});
        return {ok: true, loggedOut: "mismatch"};
      }
      return {ok: true};
    }
    // COMED bu girişte hiç görülmediyse (doktor paneliyle bağlandı) bekle.
    if (!comedSeenAt || logoutWithComed === false) return {ok: true, skipped: "not-seen"};
    const since = (await sessionGet("comedGoneSince")) || Date.now();
    await sessionSet("comedGoneSince", since);
    if (Date.now() - since < COMED_GONE_MS || await recordingNow()) return {ok: true, waiting: true};
    await logoutExtension(`COMED oturumu yok (${reason || "yoklama"})`, {everywhere: true});
    return {ok: true, loggedOut: "gone"};
  })().catch((error) => ({ok: false, error: String(error?.message || error)}))
    .finally(() => { comedWatchRunning = null; });
  return comedWatchRunning;
}

chrome.tabs.onRemoved.addListener(() => comedWatch("sekme kapandı"));

/* Bağlı eklenti, doktor paneli oturumunu yoklar (COMED sekmesinin kalp atışı ve açık
   yan panel tetikler; en sık 15 sn'de bir). Panelde başka doktor açıksa o doktora
   geçer. Ağ hatası ya da sunucu kesintisi çıkış sebebi değildir. Kayıt sürüyorsa
   çıkış kayıt bitene kadar bekler.
   5 Aralık: panel oturumu artık yalnız panel sekmesi açıkken yaşar ve bu yoklama onu
   canlı tutmaz (X-OneNotes-Passive). Panel kapandıysa: COMED'de çalışılıyorsa eklenti
   kendi anahtarıyla sürer (anahtar da düştüyse çıkar); COMED hiç açılmadıysa çıkar. */
let lastSessionCheck = 0;
async function verifyPanelSession(force = false) {
  const {token, username} = await chrome.storage.local.get(["token", "username"]);
  if (!token) return {ok: false};
  if (!force && Date.now() - lastSessionCheck < 15000) return {ok: true, skipped: true};
  lastSessionCheck = Date.now();
  let response;
  try {
    response = await fetch(`${DEFAULT_API.replace(/\/$/, "")}/doctor/api/whoami`, {
      credentials: "include", headers: {Accept: "application/json", "X-OneNotes-Passive": "1"},
    });
  } catch (_) {
    return {ok: true, offline: true};
  }
  if (response.status === 401) {
    const {comedSeenAt} = await chrome.storage.local.get(["comedSeenAt"]);
    if (comedSeenAt && (await extensionTokenAlive(token))) return {ok: true, panelClosed: true};
    if (await recordingNow()) {
      await sessionSet("pendingComedLogout", {reason: "OneNotes oturumu kapalı", at: Date.now()});
      return {ok: true, deferred: true};
    }
    await logoutExtension(comedSeenAt ? "OneNotes oturumu kapalı" : "doktor paneli kapandı, COMED açık değil");
    return {ok: false, loggedOut: true};
  }
  if (!response.ok) return {ok: true};
  const me = await response.json().catch(() => ({}));
  if (me.username && username && me.username !== username && !(await recordingNow())) {
    await logoutExtension(`panelde başka doktor (${me.username})`);
    await linkFromPanelSession();
  }
  return {ok: true};
}

// Eklentinin kendi anahtarı hâlâ geçerli mi (çıkış her yerde onu da düşürür)?
async function extensionTokenAlive(token) {
  const {apiBase} = await chrome.storage.local.get(["apiBase"]);
  try {
    const response = await fetch(`${(apiBase || DEFAULT_API).replace(/\/$/, "")}/api/v1/mobile/auth/session`, {
      headers: {Accept: "application/json", Authorization: `Bearer ${token}`},
    });
    return response.status !== 401;
  } catch (_) {
    return true;
  }
}

/* everywhere: doktorun bütün OneNotes oturumları sunucuda da kapanır (doktor
   paneli, mobil). Sunucuya ulaşılamazsa eklenti yine de çıkar. */
async function logoutExtension(why, {everywhere = false} = {}) {
  const {token, apiBase} = await chrome.storage.local.get(["token", "apiBase"]);
  if (everywhere && token) {
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), 5000);
    try {
      await fetch(`${(apiBase || DEFAULT_API).replace(/\/$/, "")}/api/v1/mobile/auth/logout`, {
        method: "POST", signal: abort.signal,
        headers: {Accept: "application/json", Authorization: `Bearer ${token}`, "X-OneNotes-Client": "eklenti"},
      });
    } catch (_) {
      // Ağ yoksa token yerelde silinir; sunucudaki oturum süresiyle düşer.
    } finally {
      clearTimeout(timer);
    }
  }
  await chrome.storage.local.remove(["token", "displayName", "hospitalName", "comedWebBase", "comedSeenAt"]);
  await sessionRemove("comedGoneSince");
  // Hemen ardından sessizce yeniden girilmesin (doktor COMED'e yeniden girince denenir).
  await sessionSet(AUTO_LOGIN_KEY, {until: Date.now() + 15000, code: "logout", error: ""});
  devLog(`eklenti çıkışı: ${why}`);
}

// COMED sekmesi oturum açık bir sayfaya geldi ve eklenti bağlı değil: sessizce dene.
chrome.tabs.onUpdated.addListener(async (_tabId, changeInfo, tab) => {
  if (changeInfo.status !== "complete" || !looksLikeComed(tab.url)) return;
  const url = parsedUrl(tab.url);
  if (/\/(auth|login)\/?$/i.test(url.pathname)) return;
  const {token} = await chrome.storage.local.get(["token"]);
  if (!token) autoLogin({reason: "COMED sekmesi"});
});

/** COMED'de bu ana makinede oturum açmış doktorun personel numarası ("" = bilinmiyor). */
async function comedSessionUser(host) {
  try {
    const value = await chrome.storage.local.get(["comedSessionUsers"]);
    return String(value.comedSessionUsers?.[host]?.id || "");
  } catch (_) {
    return "";
  }
}

async function settings() {
  const value = await chrome.storage.local.get(["apiBase", "token", "username"]);
  return {
    apiBase: (value.apiBase || DEFAULT_API).replace(/\/$/, ""),
    token: value.token || "",
    username: value.username || "",
  };
}

// Sunucunun birkaç saniyelik kesintisi (güncelleme anında yeniden başlama,
// Cloudflare 502/503/504/52x): doktora İngilizce Cloudflare metni ve kırmızı
// "Kontrol gerekli" gösterilmez; içerik betiği bu metni görünce sessizce yeniden dener.
const TRANSIENT_ERROR = "OneNotes sunucusuna kısa süre ulaşılamadı; birkaç saniye içinde yeniden denenecek.";

async function onenotesFetch(path, options = {}) {
  const current = await settings();
  if (!current.token) throw new Error("OneNotes köprüsü bağlı değil");
  let response;
  const target = new URL(path, current.apiBase);
  if (target.origin !== new URL(current.apiBase).origin) throw new Error("Geçersiz istek");
  try {
    response = await fetch(target.href, {
      ...options,
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${current.token}`,
        "X-OneNotes-Extension-Version": chrome.runtime.getManifest().version,
        ...(options.body ? {"Content-Type": "application/json"} : {}),
        ...(options.headers || {}),
      },
    });
  } catch (_) {
    throw new Error(TRANSIENT_ERROR);
  }
  if ([502, 503, 504].includes(response.status) || (response.status >= 520 && response.status <= 527)) {
    throw new Error(TRANSIENT_ERROR);
  }
  const payload = await response.json().catch(() => ({}));
  if (response.status === 401) {
    // OneNotes oturumu dustu. Kayitli tokeni silmek yan paneli otomatik olarak
    // giris ekranina dondurur; aksi halde kullanici "bagli" gorunup her
    // istekte sessizce hata alirdi.
    await chrome.storage.local.remove("token");
    throw new Error("OneNotes oturumu sona erdi. Eklentiden tekrar bağlanın.");
  }
  if (!response.ok) throw new Error(payload.detail || payload.error || `HTTP ${response.status}`);
  return payload;
}

/* ---- Yerel geliştirme: eklenti kendini diskten yeniler ----
   Paketlenmemiş eklentinin kodu değişince doktorun chrome://extensions'a
   gidip "yenile"ye basması gerekiyordu. Yerel sunucu (ONENOTES_DEV=1)
   dosyaların parmak izini verir; değişmişse eklenti kendini yeniden yükler,
   açık COMED sekmelerine betikleri sayfa yenilenmeden yeniden enjekte eder.
   Yalnız API adresi localhost iken çalışır; canlıda hiçbir etkisi yoktur. */
let devCheckRunning = false;

/** Yalnız yerel geliştirmede: arka plan hatasını yerel sunucu günlüğüne yaz. */
async function devLog(message) {
  try {
    const {apiBase} = await settings();
    if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(apiBase)) return;
    await fetch(`${apiBase}/dev/log?m=${encodeURIComponent(String(message).slice(0, 1500))}`, {cache: "no-store"});
  } catch (_) {
    // Günlük yazılamazsa sessiz geç.
  }
}

async function devReloadCheck() {
  if (devCheckRunning) return;
  devCheckRunning = true;
  try {
    const {apiBase} = await settings();
    if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(apiBase)) return;
    const response = await fetch(`${apiBase}/dev/extension-version`, {cache: "no-store"});
    if (!response.ok) return;
    const {hash} = await response.json();
    const loaded = await sessionGet(DEV_HASH_KEY);
    if (!loaded) {
      await sessionSet(DEV_HASH_KEY, hash);
    } else if (hash && hash !== loaded) {
      chrome.runtime.reload();
    }
  } catch (_) {
    // Yerel sunucu kapalıysa sessiz geç.
  } finally {
    devCheckRunning = false;
  }
}

/** Açık COMED sekmelerinde canlı içerik betiği yoksa enjekte et.

    Eklenti açılınca/yenilenince Chrome mevcut sekmelere içerik betiği
    koymaz; sayfa yenilenene kadar köprü yoktur. COMED sekmesini yenilemek
    doktorun doldurulmuş formunu riske attığı için betikleri burada koyuyoruz.
    Canlı bir betik "onenotes-ping"e cevap verir; veremeyen sekmeye konur. */
// Aynı sekmeye dakikada en çok bir kez enjekte et (yavaş sekmede üst üste
// kopya birikmesin).
const lastInjectAt = new Map();

async function ensureComedScripts() {
  let tabs = [];
  try {
    const granted = await grantedSites();
    tabs = (await chrome.tabs.query({}))
      .filter((tab) => granted.some((site) => onSitePages(site, tab.url)));
  } catch (error) {
    devLog(`COMED sekmeleri sorgulanamadı: ${error?.message || error}`);
    return;
  }
  devLog(`ensureComedScripts: ${tabs.length} COMED sekmesi`);
  for (const tab of tabs) {
    // Canlılık mesaja cevapla değil kalp atışıyla ölçülür: eklenti
    // yenilenince durmuş eski kopyanın dinleyicisi hâlâ cevap verebiliyordu.
    let alive = false;
    try {
      const [probe] = await withTimeout(chrome.scripting.executeScript({
        target: {tabId: tab.id},
        injectImmediately: true,
        func: () => Number(document.documentElement.getAttribute("data-onenotes-content-beat") || 0),
      }), 4000, "kalp atışı sorgusu");
      // Arka plandaki sekmede Chrome zamanlayıcıları dakikada bire indiriyor;
      // kalp atışı 5 sn yerine ~60 sn'de bir gelebilir.
      alive = Date.now() - Number(probe?.result || 0) < 90000;
      devLog(`sekme ${tab.id} ${new URL(tab.url).pathname.slice(0, 60)} kalp atışı ${
        probe?.result ? Math.round((Date.now() - probe.result) / 1000) + " sn önce" : "yok"}`);
    } catch (error) {
      devLog(`kalp atışı okunamadı (sekme ${tab.id}): ${error?.message || error}`);
      alive = false;
    }
    if (alive) continue;
    if (Date.now() - (lastInjectAt.get(tab.id) || 0) < 60000) continue;
    lastInjectAt.set(tab.id, Date.now());
    try {
      await withTimeout(chrome.scripting.executeScript({
        target: {tabId: tab.id}, files: ["page_trace.js"], world: "MAIN", injectImmediately: true,
      }), 8000, "page_trace enjeksiyonu");
      await withTimeout(chrome.scripting.executeScript({
        target: {tabId: tab.id}, files: ["content.js"], injectImmediately: true,
      }), 8000, "content enjeksiyonu");
      await withTimeout(chrome.scripting.executeScript({
        target: {tabId: tab.id}, files: ["content_ui.js"], injectImmediately: true,
      }), 8000, "görünüm enjeksiyonu");
      devLog(`COMED sekmesine betikler enjekte edildi (sekme ${tab.id})`);
    } catch (error) {
      // Sekme o an erişilemezse bir sonraki denetimde tekrar denenir.
      devLog(`COMED sekmesine enjekte edilemedi (sekme ${tab.id}): ${error?.message || error}`);
    }
  }
}

chrome.alarms?.create("onenotes-dev-tick", {periodInMinutes: 0.5});
chrome.alarms?.create(SITES_ALARM, {periodInMinutes: 5});
chrome.alarms?.onAlarm.addListener((alarm) => {
  if (alarm.name === SITES_ALARM) {
    refreshSites().then(ensureComedScripts);
    return;
  }
  if (alarm.name !== "onenotes-dev-tick") return;
  devReloadCheck();
  ensureComedScripts();
  comedWatch("yoklama");
});
// Doktor eklentiyi bağlayınca ya da Chrome yeni siteye izin verince liste
// ve içerik betikleri hemen güncellenir.
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.token?.newValue) refreshSites().then(ensureComedScripts);
  // Yeni giriş: COMED'in "görüldü" bilgisi o girişe aittir, baştan sayılır.
  if (area === "local" && changes.token && changes.token.newValue !== changes.token.oldValue) {
    chrome.storage.local.remove("comedSeenAt");
    sessionRemove("comedGoneSince");
  }
  // COMED'de bir doktor oturum açtı (içerik betiği okudu) ve eklenti bağlı değil.
  if (area === "local" && changes.comedSessionUsers?.newValue) {
    chrome.storage.local.get(["token"]).then(({token}) => {
      if (!token) autoLogin({reason: "COMED oturumu"});
      else comedWatch("COMED doktoru değişti");
    });
  }
});
chrome.permissions?.onAdded.addListener(() => syncSiteScripts().then(ensureComedScripts));
chrome.permissions?.onRemoved.addListener(() => syncSiteScripts());
refreshSites().then(ensureComedScripts);
devReloadCheck();

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "onenotes-dev-tick") {
    devReloadCheck();
    sendResponse({ok: true});
    return false;
  }
  if (message?.type === "onenotes-dev-log") {
    devLog(`[içerik sekme ${_sender?.tab?.id}] ${message.text}`);
    sendResponse({ok: true});
    return false;
  }
  if (message?.type === "onenotes-link-doctor") {
    const origin = parsedUrl(_sender?.tab?.url || "")?.origin || "";
    if (!LINKABLE_ORIGINS.includes(origin) || origin !== message.apiBase || !message.token) {
      sendResponse({ok: false, error: "Bu sayfadan bağlanılamaz"});
      return false;
    }
    (async () => {
      const current = await chrome.storage.local.get(["token", "username"]);
      if (current.token && current.username && current.username !== message.username && await recordingNow()) {
        return {ok: false, error: "Kayıt sürüyor; kayıt bitince bağlanılır"};
      }
      await chrome.storage.local.set({
      apiBase: origin,
      token: message.token,
      username: message.username || "",
      displayName: message.displayName || message.username || "",
      hospitalName: String(message.hospitalName || ""),
      comedWebBase: String(message.comedWebBase || ""),
      });
      return {ok: true};
    })().then(sendResponse);
    return true;
  }
  if (message?.type === "onenotes-auto-login") {
    autoLogin({interactive: Boolean(message.interactive), reason: message.reason || "panel"})
      .then((result) => sendResponse(result));
    return true;
  }
  if (message?.type === "onenotes-comed-logout") {
    const host = parsedUrl(_sender?.tab?.url || "")?.hostname || "";
    comedLoggedOut(host).then((result) => sendResponse(result));
    return true;
  }
  if (message?.type === "onenotes-reload-tab" && _sender?.tab?.id) {
    // COMED'in koşulsuz "Siteden çıkılsın mı / yeniden yüklensin mi?" uyarısı:
    // COMED açılışta window.onbeforeunload'ı kendisi kuruyor (26 Kasım, COMED
    // paketinde görüldü). Sayfanın dünyasında boşaltılıp yenilenir; uyarı çıkmaz.
    // Arka plan bu mesajla uyanmış olabilir: site listesi yüklenmeden "COMED değil" denmesin.
    sitesReady.then(() => {
      if (!isComedUrl(_sender.tab.url)) return {ok: false};
      return chrome.scripting.executeScript({
        target: {tabId: _sender.tab.id}, world: "MAIN", injectImmediately: true,
        func: () => { window.onbeforeunload = null; location.reload(); },
      }).then(() => ({ok: true}), () => ({ok: false}));
    }).then(sendResponse);
    return true;
  }
  if (message?.type === "onenotes-comed-watch") {
    comedWatch(message.reason || "yan panel", {fresh: true}).then((result) => sendResponse(result));
    return true;
  }
  if (message?.type === "onenotes-verify-session") {
    verifyPanelSession(Boolean(message.force)).then((result) => sendResponse(result));
    return true;
  }
  if (message?.type === "onenotes-logout") {
    (async () => {
      // Kayıt sürerken (yan paneldeki çıkış düğmesi hariç: o önce sorar) çıkış bekletilir.
      if (!message.force && await recordingNow()) {
        await sessionSet("pendingComedLogout", {reason: message.reason || "doktor", at: Date.now()});
        return {ok: true, deferred: true};
      }
      // Eklentiden çıkış = doktor panelinden de çıkış (oturumlar sunucuda kapanır).
      await logoutExtension(message.reason || "doktor", {everywhere: true});
      return {ok: true};
    })().then(sendResponse);
    return true;
  }
  if (message?.type === "onenotes-open-settings") {
    chrome.runtime.openOptionsPage().then(() => sendResponse({ok: true}), () => sendResponse({ok: false}));
    return true;
  }
  if (message?.type === "onenotes-sites-refresh") {
    refreshSites()
      .then(ensureComedScripts)
      .then(() => sendResponse({ok: true}))
      .catch((error) => sendResponse({ok: false, error: error.message}));
    return true;
  }
  if (message?.type === "onenotes-status") {
    bridgeStatusSummary()
      .then((data) => sendResponse({ok: true, ...data}))
      .catch((error) => sendResponse({ok: false, error: error.message}));
    return true;
  }
  if (message?.type === "onenotes-open-comed") {
    openComedTarget(message.url, _sender)
      .then((data) => sendResponse({ok: true, ...data}))
      .catch((error) => sendResponse({ok: false, error: error.message}));
    return true;
  }
  if (message?.type !== "onenotes-request") return false;
  // İçerik betikleri yalnız COMED köprü uçlarını çağırır; anahtar başka bir yola
  // ya da başka bir makineye ("@evil.com/..." gibi) gidemez, başlıkla ezilemez.
  const requestPath = String(message.path || "");
  if (!/^\/api\/v1\/mobile\/comed\/[A-Za-z0-9/_\-]*(\?[A-Za-z0-9_\-=&%.]*)?$/.test(requestPath)) {
    sendResponse({ok: false, error: "Geçersiz istek"});
    return false;
  }
  // Hastane–COMED kilidi: isteğin geldiği COMED sekmesinin ana makinesi
  // sunucuya bildirilir (sekme adresinden; içerik betiğinin sözüne güvenilmez).
  const senderUrl = parsedUrl(_sender?.tab?.url || "");
  const options = {...(message.options || {})};
  const extra = {...(options.headers || {})};
  for (const key of Object.keys(extra)) {
    if (!/^(content-type|accept)$/i.test(key)) delete extra[key];
  }
  options.headers = extra;
  // Arka plan bu mesajla uyanmış olabilir: site listesi yüklenmeden karar verme.
  sitesReady.then(async () => {
    // OneNotes paneli dışındaki her sekmeden gelen istek ana makinesini taşır (listede olmasa
    // bile): sunucu etkin olmayan adresi reddeder.
    if (senderUrl?.protocol === "https:" && _sender?.tab && !LINKABLE_ORIGINS.includes(senderUrl.origin)) {
      // COMED'de oturum açan doktor (content.js COMED'in kendi isteğinden okur).
      // Sunucu eklentideki hesapla aynı kişi değilse isteği reddeder.
      // Önce isteği yapan sekmenin kendi doktoru; sekme henüz okumadıysa o
      // COMED adresinde en son görülen doktor (26 Kasım: iki sekme, iki doktor).
      const comedUser = String(message.comedUser || "").trim();
      if (comedUser && _sender.tab?.id) {
        const tabs = (await sessionGet("comedTabUsers")) || {};
        if (tabs[_sender.tab.id] !== comedUser) await sessionSet("comedTabUsers", {...tabs, [_sender.tab.id]: comedUser});
      }
      options.headers = {
        ...(options.headers || {}),
        "X-OneNotes-Comed-Host": senderUrl.hostname,
        ...(comedUser ? {"X-OneNotes-Comed-User": comedUser} : {}),
      };
    }
    return onenotesFetch(message.path, options);
  })
    .then((data) => {
      sendResponse({ok: true, data});
      // İş listesi eşitlenince ya da aktarım ilerleyince yan panel beklemeden yenilensin.
      if ((options.method || "GET") !== "GET" && !data?.quiet
        && /^\/api\/v1\/mobile\/comed\//.test(String(message.path))) {
        chrome.runtime.sendMessage({type: "onenotes-panel-refresh"}).catch(() => {});
      }
    })
    .catch((error) => sendResponse({ok: false, error: error.message}));
  return true;
});
