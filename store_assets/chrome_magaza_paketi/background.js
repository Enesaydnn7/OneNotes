importScripts("config.js");

const DEFAULT_API = ONENOTES_API;
const COMED_SITES_KEY = "comedSites";
const SITE_SCRIPT_IDS = ["onenotes-page-trace", "onenotes-content"];
const SITES_ALARM = "onenotes-sites";
let comedSites = [];
const sitesReady = chrome.storage.local.get(COMED_SITES_KEY)
  .then((value) => { comedSites = value[COMED_SITES_KEY] || []; })
  .catch(() => {});
const PENDING_COMED_KEY = "pendingComedNavigation";
const DEV_HASH_KEY = "devExtensionHash";
const LINKABLE_ORIGINS = ONENOTES_DEV
  ? [ONENOTES_API, "http://localhost:8000", "http://127.0.0.1:8000"]
  : [ONENOTES_API];

const BRIDGE_PANEL_PAGES = LINKABLE_ORIGINS.map((origin) => `${origin}/*`);

if (chrome.sidePanel?.setPanelBehavior) {
  chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true}).catch(() => {});
}

chrome.runtime.onInstalled.addListener(async () => {
  try {
    const tabs = await chrome.tabs.query({url: BRIDGE_PANEL_PAGES});
    for (const tab of tabs) {
      chrome.tabs.reload(tab.id, {bypassCache: false}).catch(() => {});
    }
  } catch (_) {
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

function onSitePages(site, value) {
  return String(value || "").startsWith(String(site.match || "").replace(/\*$/, ""));
}

async function grantedSites() {
  await sitesReady;
  const granted = [];
  for (const site of comedSites) {
    try {
      if (await chrome.permissions.contains({origins: [`${site.origin}/*`]})) granted.push(site);
    } catch (_) {
    }
  }
  return granted;
}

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
    ]);
  } catch (error) {
    devLog(`COMED içerik betikleri kaydedilemedi: ${error?.message || error}`);
  }
}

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

const SUPPRESS_RELOAD_PROMPT_KEY = "onenotes-comed-suppress-reload-prompt-once";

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
    await withTimeout(chrome.scripting.executeScript({
      target: {tabId},
      func: (key) => { try { sessionStorage.setItem(key, String(Date.now())); } catch (_) {} },
      args: [SUPPRESS_RELOAD_PROMPT_KEY],
      injectImmediately: true,
    }), 2500, "uyarı bastırma");
    return;
  } catch (_) {
  }
  await chrome.tabs
    .sendMessage(tabId, {type: "onenotes-suppress-unload-prompt"})
    .catch(() => {});
}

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
    }
  }
  return {
    linked: Boolean(token),
    displayName: displayName || username || "",
    comedOpen: tabs.length > 0,
    comedAlive: alive,
  };
}

async function openComedTarget(rawUrl, sender) {
  await sitesReady;
  const target = parsedUrl(rawUrl);
  if (!target || !isComedUrl(target.href)) {
    throw new Error("Geçersiz COMED hasta kartı adresi");
  }

  const allTabs = await chrome.tabs.query({});
  const comedTabs = allTabs.filter((tab) => isComedUrl(tab.url));
  const sameWindow = comedTabs.filter((tab) => tab.windowId === sender?.tab?.windowId);
  const candidates = sameWindow.length ? sameWindow : comedTabs;
  const tab = candidates.sort((a, b) => {
    const score = (item) => item.url === target.href ? 3 : isComedAuthUrl(item.url) ? 1 : 2;
    return score(b) - score(a) || Number(b.active) - Number(a.active)
      || (b.lastAccessed || 0) - (a.lastAccessed || 0);
  })[0];

  let selected;
  if (tab) {
    await sessionSet(PENDING_COMED_KEY, {
      tabId: tab.id,
      url: target.href,
      createdAt: Date.now(),
    });
    let yonlendirilecek = !sameComedTarget(tab.url, target.href);
    const visitId = target.pathname.match(/\/hasta-tibbi-karti\/(\d+)\//)?.[1];
    if (yonlendirilecek && visitId && await openVisitInPage(tab.id, visitId)) {
      yonlendirilecek = false;
      await sessionRemove(PENDING_COMED_KEY);
    }
    if (yonlendirilecek) {
      await suppressUnloadPrompt(tab.id);
    }
    selected = await chrome.tabs.update(tab.id, {
      active: true,
      ...(yonlendirilecek ? {url: target.href} : {}),
    });
    await chrome.windows.update(tab.windowId, {focused: true}).catch(() => {});
    if (sameComedTarget(tab.url, target.href)) await sessionRemove(PENDING_COMED_KEY);
  } else {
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
  if (!sameComedTarget(tab.url, pending.url)) {
    await chrome.tabs.update(tabId, {url: pending.url, active: true});
    return;
  }
  await sessionRemove(PENDING_COMED_KEY);
});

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

async function onenotesFetch(path, options = {}) {
  const current = await settings();
  if (!current.token) throw new Error("OneNotes köprüsü bağlı değil");
  const response = await fetch(`${current.apiBase}${path}`, {
    ...options,
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${current.token}`,
      "X-OneNotes-Extension-Version": chrome.runtime.getManifest().version,
      ...(options.body ? {"Content-Type": "application/json"} : {}),
      ...(options.headers || {}),
    },
  });
  const payload = await response.json().catch(() => ({}));
  if (response.status === 401) {
    await chrome.storage.local.remove("token");
    throw new Error("OneNotes oturumu sona erdi. Eklentiden tekrar bağlanın.");
  }
  if (!response.ok) throw new Error(payload.detail || payload.error || `HTTP ${response.status}`);
  return payload;
}

let devCheckRunning = false;

async function devLog(message) {
  try {
    const {apiBase} = await settings();
    if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(apiBase)) return;
    await fetch(`${apiBase}/dev/log?m=${encodeURIComponent(String(message).slice(0, 1500))}`, {cache: "no-store"});
  } catch (_) {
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
  } finally {
    devCheckRunning = false;
  }
}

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
    let alive = false;
    try {
      const [probe] = await withTimeout(chrome.scripting.executeScript({
        target: {tabId: tab.id},
        injectImmediately: true,
        func: () => Number(document.documentElement.getAttribute("data-onenotes-content-beat") || 0),
      }), 4000, "kalp atışı sorgusu");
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
      devLog(`COMED sekmesine betikler enjekte edildi (sekme ${tab.id})`);
    } catch (error) {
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
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.token?.newValue) refreshSites().then(ensureComedScripts);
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
    chrome.storage.local.set({
      apiBase: origin,
      token: message.token,
      username: message.username || "",
      displayName: message.displayName || message.username || "",
      hospitalName: String(message.hospitalName || ""),
      comedWebBase: String(message.comedWebBase || ""),
    }).then(() => sendResponse({ok: true}));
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
  const senderUrl = parsedUrl(_sender?.tab?.url || "");
  const options = {...(message.options || {})};
  sitesReady.then(async () => {
    if (senderUrl?.protocol === "https:" && _sender?.tab && !LINKABLE_ORIGINS.includes(senderUrl.origin)) {
      const comedUser = await comedSessionUser(senderUrl.hostname);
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
      if ((options.method || "GET") !== "GET" && !data?.quiet
        && /^\/api\/v1\/mobile\/comed\//.test(String(message.path))) {
        chrome.runtime.sendMessage({type: "onenotes-panel-refresh"}).catch(() => {});
      }
    })
    .catch((error) => sendResponse({ok: false, error: error.message}));
  return true;
});
