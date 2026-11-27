/* Doktor panelinden gelen "COMED kartını aç" isteğini eklentinin arka plan
   betiğine taşır ve sonucu panele geri yollar.

   Bu köprü SESSİZCE ölmemeli: panel yanıt gelmezse yalnızca bir zaman aşımı
   bekler. İki bilinen durum var:

   1) Eklenti güncellenince açık sekmelerdeki content script'ler sahipsiz
      kalır; ``chrome.runtime`` erişimi senkron hata atar. Yakalanmazsa geri
      bildirim hiç gitmez ve panel yedi saniye boşuna bekler. Sekmeyi
      background.js zaten kendiliğinden yeniliyor (onInstalled); burada
      yalnızca o kısa aralıkta panelin beklemesini önlüyoruz.
   2) Manifest V3 arka plan betiği uykuya dalar; ilk mesaj bazen düşer.
      Bu yüzden bir kez daha deneniyor. */
(() => {
  // Doktor giriş sayfası açıldıysa OneNotes oturumu yok (oturum varken sunucu
  // panele yönlendirir; çıkışta /doctor/login?cikis=1): eklenti de çıkar.
  if (location.pathname === "/doctor/login") {
    try {
      chrome.runtime.sendMessage({type: "onenotes-logout", reason: "doktor paneli çıkışı"}, () => void chrome.runtime.lastError);
    } catch (_) {
      // Eklenti yeni yenilendiyse bu kopya sahipsizdir.
    }
  }
  const REQUEST_SOURCE = "onenotes-doctor-comed-open-v1";
  const RESULT_SOURCE = "onenotes-doctor-comed-open-result-v1";

  function reply(requestId, payload) {
    window.postMessage(
      {source: RESULT_SOURCE, request_id: requestId, ...payload},
      location.origin,
    );
  }

  /** Arka plan betiğine mesaj yollar; uykudaysa bir kez daha dener. */
  function ask(message, requestId, retry = true) {
    let settled = false;
    try {
      chrome.runtime.sendMessage(message, (response) => {
        if (settled) return;
        const lastError = chrome.runtime.lastError?.message || null;
        // Yanıt yoksa arka plan betiği uyanamamış olabilir: bir kez yinele.
        if (!response && lastError && retry) {
          setTimeout(() => ask(message, requestId, false), 400);
          return;
        }
        settled = true;
        reply(requestId, {
          ok: Boolean(response?.ok),
          reused: Boolean(response?.reused),
          waiting_for_login: Boolean(response?.waitingForLogin),
          error: response?.error || lastError || null,
        });
      });
    } catch (error) {
      // Sahipsiz content script ("Extension context invalidated") ya da
      // baska bir aksilik: panel bosuna beklemesin, hemen haber ver.
      settled = true;
      reply(requestId, {
        ok: false,
        reused: false,
        waiting_for_login: false,
        error: error?.message || "OneNotes köprüsüne ulaşılamadı",
      });
    }
  }

  window.addEventListener("message", (event) => {
    if (event.source !== window || event.origin !== location.origin) return;
    const message = event.data;
    if (message?.source !== REQUEST_SOURCE || !message.url) return;
    // Yalnız doktor panelinden (giriş sayfası değil) COMED kartı açılır.
    if (!location.pathname.startsWith("/doctor") || location.pathname.startsWith("/doctor/login")) return;
    ask(
      {
        type: "onenotes-open-comed",
        url: message.url,
        transferId: message.transfer_id || null,
      },
      message.request_id,
    );
  });

  /* Panelde oturum açık doktoru eklentiye bağla: doktor eklentiye ayrıca
     kullanıcı adı/şifre yazmasın. Uç aynı kökende olduğu için panel çerezi
     gider; oturum yoksa 401 döner ve hiçbir şey yapılmaz. */
  async function linkExtensionToPanelDoctor() {
    if (!location.pathname.startsWith("/doctor") || location.pathname.startsWith("/doctor/login")) return;
    try {
      const response = await fetch("/doctor/api/extension-token", {credentials: "same-origin"});
      if (!response.ok) return;
      const payload = await response.json();
      if (!payload?.access_token) return;
      chrome.runtime.sendMessage({
        type: "onenotes-link-doctor",
        apiBase: location.origin,
        token: payload.access_token,
        username: payload.username,
        displayName: payload.display_name,
        hospitalName: payload.hospital?.name || "",
        comedWebBase: payload.hospital?.comed_web_base || "",
      }, () => void chrome.runtime.lastError);
    } catch (_) {
      // Bağlanamazsa yan panelden elle bağlanma yolu zaten duruyor.
    }
  }


  /* ---- Doktor panelinde de balon: eklenti ve COMED bağlantısı ----
     Doktor panelde eklentinin çalıştığını, hangi hesapla bağlı olduğunu ve
     COMED sekmesinin açık olup olmadığını görür. */
  const LOGO = '<svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true"><path d="M10 13v6M14 10v12M18 12.5v7M22 14.5v3" stroke="#c2f26f" stroke-width="2.6" stroke-linecap="round" fill="none"/></svg>';
  let lastState = "";
  let hideTimer = null;

  function balloon() {
    let box = document.getElementById("onenotes-panel-bridge");
    if (box) return box;
    box = document.createElement("div");
    box.id = "onenotes-panel-bridge";
    box.innerHTML = `<style>
      #onenotes-panel-bridge{position:fixed;right:20px;bottom:24px;z-index:2147483647;font:600 12px system-ui}
      #onenotes-panel-bridge button{height:52px;min-width:52px;max-width:52px;padding:0;border:0;border-radius:26px;color:#fff;display:flex;align-items:center;overflow:hidden;cursor:default;box-shadow:0 10px 28px #0d0d0d55;transition:max-width .26s cubic-bezier(.22,1,.36,1),background .2s ease}
      #onenotes-panel-bridge button:hover,#onenotes-panel-bridge button[data-live="1"]{max-width:380px}
      #onenotes-panel-bridge [data-mark]{width:52px;min-width:52px;display:grid;place-items:center}
      #onenotes-panel-bridge [data-label]{display:flex;flex-direction:column;align-items:flex-start;padding-right:18px;white-space:nowrap;text-align:left}
      #onenotes-panel-bridge [data-label] b{font:800 13px system-ui}
      #onenotes-panel-bridge [data-label] i{font:600 11px system-ui;font-style:normal;opacity:.85}
    </style><button type="button" aria-live="polite"><span data-mark>${LOGO}</span><span data-label><b></b><i></i></span></button>`;
    document.body.appendChild(box);
    return box;
  }

  function paint(status) {
    const button = balloon().querySelector("button");
    let title;
    let sub;
    let tone;
    if (!status?.ok) {
      title = "OneNotes eklentisine ulaşılamadı";
      sub = "Sayfayı yenileyin";
      tone = "bad";
    } else if (!status.linked) {
      title = "Eklenti bağlanıyor";
      sub = "Bu panelde oturumunuz açık; eklenti birkaç saniye içinde kendiliğinden bağlanır";
      tone = "bad";
    } else if (status.comedAlive) {
      title = "OneNotes bağlı · COMED açık";
      sub = `${status.displayName || "Doktor"} · iş listesi eşitleniyor`;
      tone = "ok";
    } else {
      title = "OneNotes bağlı";
      sub = status.comedOpen ? "COMED sekmesini yenileyin" : "COMED'i açın, iş listeniz buraya düşsün";
      tone = "wait";
    }
    button.style.background = tone === "bad"
      ? "linear-gradient(135deg,#d2514a,#a62b26)"
      : tone === "wait" ? "linear-gradient(135deg,#d08a1d,#a8660b)"
        : "linear-gradient(135deg,#2b2b29,#0d0d0d)";
    button.querySelector("b").textContent = title;
    button.querySelector("i").textContent = sub;
    button.title = `${title} — ${sub}`;
    const state = `${tone}|${title}|${sub}`;
    if (state !== lastState) {
      // Durum değişince birkaç saniye açık göster, sonra simgeye küçül.
      lastState = state;
      button.dataset.live = "1";
      clearTimeout(hideTimer);
      hideTimer = setTimeout(() => { button.dataset.live = "0"; }, tone === "ok" ? 6000 : 15000);
    }
  }

  function refreshStatus() {
    if (!location.pathname.startsWith("/doctor") || location.pathname.startsWith("/doctor/login")) return;
    try {
      chrome.runtime.sendMessage({type: "onenotes-status"}, (response) => {
        void chrome.runtime.lastError;
        paint(response);
      });
    } catch (_) {
      paint(null);
    }
  }

  function startBalloon() {
    refreshStatus();
    setInterval(refreshStatus, 10000);
  }

  function start() {
    linkExtensionToPanelDoctor();
    // Bağlama isteği önce gitsin, sonra durum okunsun.
    setTimeout(startBalloon, 600);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start, {once: true});
  } else {
    start();
  }
})();
