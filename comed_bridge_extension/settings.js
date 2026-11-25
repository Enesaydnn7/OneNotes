/* OneNotes eklenti ayarları. Her değişiklik chrome.storage.local'a anında
   yazılır; içerik betiği (balon, gölge fare), arka plan (şifresiz giriş,
   COMED çıkışı) ve yan panel aynı anahtarları dinler. */
"use strict";

const $ = (id) => document.getElementById(id);
const DEFAULTS = {
  language: "tr", autoLogin: true, logoutWithComed: true, bubbleMode: "full",
  ghostCursor: true, ghostSpeed: "normal", traceEnabled: false,
};
const ACCOUNT_KEYS = ["token", "displayName", "hospitalName", "username", "bubblePos"];
// Balonun yeri (content_ui.js ile aynı anahtar): kenar ve yükseklik oranı.
const DEFAULT_POS = {side: "right", y: 0.62};
let toastTimer = null;

function toast(text) {
  const box = $("toast");
  box.textContent = text;
  box.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.add("hidden"), 2200);
}

function saved(text = "Kaydedildi") {
  $("saved-note").textContent = `✓ ${text}`;
  clearTimeout(saved.timer);
  saved.timer = setTimeout(() => { $("saved-note").textContent = ""; }, 2000);
}

async function store(key, value) {
  await chrome.storage.local.set({[key]: value});
  saved();
}

function sendMessage(message) {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage(message, (response) => {
        void chrome.runtime.lastError;
        resolve(response || {ok: false});
      });
    } catch (_) {
      resolve({ok: false});
    }
  });
}

// ------------------------------------------------------------ çizim
function paintOrb(mode, pos = DEFAULT_POS) {
  const orb = $("orb-preview");
  orb.dataset.mode = mode;
  orb.dataset.side = pos.side || "right";
  orb.style.top = `${Math.round(Math.max(0.15, Math.min(0.85, pos.y ?? 0.62)) * 100)}%`;
  // Gizliyken önizleme boş kalmasın: ne seçildiği yazsın.
  $("orb-hidden").classList.toggle("hidden", mode !== "hidden");
  $("orb-hidden").dataset.side = pos.side || "right";
}

async function load() {
  const value = await chrome.storage.local.get([...Object.keys(DEFAULTS), ...ACCOUNT_KEYS]);
  const settings = {...DEFAULTS, ...value};
  $("language").value = settings.language;
  for (const box of document.querySelectorAll("input[type=checkbox][data-key]")) {
    const current = value[box.dataset.key];
    box.checked = current === undefined ? box.dataset.default === "true" : current === true;
  }
  for (const radio of document.querySelectorAll("input[type=radio]")) {
    radio.checked = settings[radio.name] === radio.value;
  }
  const pos = value.bubblePos?.side ? value.bubblePos : DEFAULT_POS;
  for (const radio of document.querySelectorAll('input[name="bubbleSide"]')) radio.checked = radio.value === pos.side;
  paintOrb(settings.bubbleMode, pos);
  renderAccount(value);
}

function renderAccount(value) {
  const linked = Boolean(value.token);
  $("account-name").textContent = linked ? (value.displayName || value.username || "Doktor") : "Bağlı değil";
  $("account-sub").textContent = linked
    ? [value.hospitalName, value.username].filter(Boolean).join(" · ")
    : "COMED'e girdiğinizde kendiliğinden bağlanır.";
  $("account-action").textContent = linked ? "Çıkış yap" : "Microsoft ile giriş yap";
  $("account-action").dataset.linked = linked ? "1" : "0";
}

async function micState() {
  try {
    const status = await navigator.permissions.query({name: "microphone"});
    const text = {granted: "İzin verildi.", denied: "İzin reddedildi; Chrome site ayarlarından açın.",
      prompt: "Henüz izin verilmedi. İlk kayıtta sorulur."}[status.state] || "";
    $("mic-state").textContent = text;
    $("mic-test").textContent = status.state === "granted" ? "Mikrofonu dene" : "Mikrofon iznini aç";
  } catch (_) {
    $("mic-state").textContent = "Durum okunamadı.";
  }
}

// ------------------------------------------------------------ olaylar
document.addEventListener("change", (event) => {
  const target = event.target;
  if (target.matches("input[type=checkbox][data-key]")) {
    store(target.dataset.key, target.checked);
    if (target.dataset.key === "traceEnabled" && target.checked) toast("Sorun kaydı açık. İş bitince kapatmayı unutmayın.");
  } else if (target.name === "bubbleSide") {
    chrome.storage.local.get(["bubblePos"]).then(({bubblePos}) => {
      store("bubblePos", {...DEFAULT_POS, ...(bubblePos || {}), side: target.value});
      toast(target.value === "left" ? "Balon solda" : "Balon sağda");
    });
  } else if (target.matches("input[type=radio]")) {
    store(target.name, target.value);
    if (target.name === "bubbleMode") {
      toast({full: "Balon normal görünecek", mini: "Balon kenarda küçük duracak", hidden: "Balon gizlendi"}[target.value]);
    }
  } else if (target.id === "language") {
    store("language", target.value);
  }
});

$("account-action").addEventListener("click", async () => {
  if ($("account-action").dataset.linked === "1") {
    if (!confirm("OneNotes'tan çıkılsın mı? COMED'e yeniden girdiğinizde kendiliğinden bağlanır.")) return;
    await sendMessage({type: "onenotes-logout", reason: "ayarlar"});
    toast("Çıkış yapıldı");
    return;
  }
  $("account-action").disabled = true;
  const result = await sendMessage({type: "onenotes-auto-login", interactive: true, reason: "ayarlar"});
  $("account-action").disabled = false;
  toast(result.ok ? "Bağlandı" : (result.error || "Giriş tamamlanamadı"));
});

$("pos-reset").addEventListener("click", async () => {
  await store("bubblePos", DEFAULT_POS);
  toast("Balon sağ kenarda, varsayılan yükseklikte");
});
$("mic-test").addEventListener("click", () => chrome.tabs.create({url: chrome.runtime.getURL("mic.html")}));
$("open-appearance").addEventListener("click", () => chrome.tabs.create({url: "chrome://settings/appearance"}));
$("reset").addEventListener("click", async () => {
  if (!confirm("Ayarlar ilk hâline dönsün mü?")) return;
  await chrome.storage.local.set({...DEFAULTS, bubblePos: DEFAULT_POS});
  await load();
  toast("Ayarlar sıfırlandı");
});

// Soldaki menü: görünen bölümü işaretle.
const links = [...document.querySelectorAll(".st-nav a")];
const observer = new IntersectionObserver((entries) => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    for (const link of links) link.classList.toggle("active", link.getAttribute("href") === `#${entry.target.id}`);
  }
}, {rootMargin: "-30% 0px -60% 0px"});
document.querySelectorAll(".st-section").forEach((section) => observer.observe(section));

chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  if (ACCOUNT_KEYS.some((key) => key in changes) || Object.keys(DEFAULTS).some((key) => key in changes)) load();
});

$("version").textContent = `v${chrome.runtime.getManifest().version}`;
$("server").textContent = String(ONENOTES_API).replace(/^https?:\/\//, "");
$("privacy").href = `${String(ONENOTES_API).replace(/\/$/, "")}/gizlilik`;
load();
micState();
