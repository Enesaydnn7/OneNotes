/* OneNotes eklenti penceresi: yalnız giriş ve bağlı doktor bilgisi.
   Sunucu adresi config.js'ten gelir (paketleme betiği canlı adresi yazar). */
document.getElementById("ext-version").textContent = `v${chrome.runtime.getManifest().version}`;

const user = document.getElementById("user");
const password = document.getElementById("password");
const connect = document.getElementById("connect");
const logout = document.getElementById("logout");
const loginStatus = document.getElementById("login-status");
const connectedView = document.getElementById("connected-view");
const loginView = document.getElementById("login-view");
const connectedName = document.getElementById("connected-name");
const connectedUser = document.getElementById("connected-user");
const connectedHospital = document.getElementById("connected-hospital");

const SAVED_KEYS = ["apiBase", "username", "displayName", "hospitalName", "token"];

function show(text, ok = false) {
  loginStatus.textContent = text;
  loginStatus.className = `note ${ok ? "ok" : text ? "bad" : ""}`;
}

function paint(saved) {
  const isConnected = Boolean(saved?.token);
  connectedView.classList.toggle("hidden", !isConnected);
  loginView.classList.toggle("hidden", isConnected);
  if (isConnected) {
    connectedName.textContent = saved.displayName || "Doktor";
    connectedUser.textContent = saved.username || "";
    connectedHospital.textContent = saved.hospitalName || "";
  } else if (saved?.username) {
    user.value = saved.username;
  }
}

chrome.storage.local.get(SAVED_KEYS, paint);

// Oturum başka yerde düşerse (401) pencere giriş ekranına döner.
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local" || !changes.token) return;
  chrome.storage.local.get(SAVED_KEYS, (saved) => {
    paint(saved);
    if (!saved.token && changes.token.oldValue) show("Oturum sona erdi. Tekrar giriş yapın.");
  });
});

async function login() {
  const username = user.value.trim();
  if (!username || !password.value) {
    show("Kullanıcı adı ve şifre gerekli.");
    return;
  }
  connect.disabled = true;
  show("");
  loginStatus.textContent = "Giriş yapılıyor…";
  try {
    const response = await fetch(`${ONENOTES_API}/api/v1/mobile/auth/login`, {
      method: "POST",
      headers: {"Content-Type": "application/json", Accept: "application/json"},
      body: JSON.stringify({username, password: password.value, client_type: "extension"}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || "Giriş başarısız");
    if (payload.user?.role !== "doctor") throw new Error("Eklentiye doktor hesabıyla giriş yapın");
    const saved = {
      apiBase: ONENOTES_API,
      username,
      displayName: payload.user.display_name || username,
      hospitalName: payload.user.hospital?.name || "",
      token: payload.access_token,
    };
    await chrome.storage.local.set(saved);
    password.value = "";
    paint(saved);
  } catch (error) {
    show(error.message === "Failed to fetch" ? "OneNotes sunucusuna ulaşılamadı." : error.message);
  } finally {
    connect.disabled = false;
  }
}

connect.addEventListener("click", login);
password.addEventListener("keydown", (event) => {
  if (event.key === "Enter") login();
});

logout.addEventListener("click", async () => {
  await chrome.storage.local.remove(["token", "displayName", "hospitalName"]);
  chrome.storage.local.get(SAVED_KEYS, paint);
  show("Çıkış yapıldı.", true);
});
