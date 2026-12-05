/* Panel oturumu yalnız sekme açıkken yaşar (5 Aralık). Açık sekme 15 sn'de bir
   sunucuya "buradayım" der; sekme kapanırken "kapandı" bildirir ve oturum birkaç
   saniyede düşer. Aynı tarayıcıda başka panel sekmesi açıksa o hemen yeniden
   canlandırır. Oturum düştüyse sayfa giriş ekranına döner. */
(function () {
  const PING_MS = 15000;
  const channel = "BroadcastChannel" in window ? new BroadcastChannel("onenotes-oturum") : null;
  let closing = false;

  function alive() {
    if (closing) return;
    fetch("/oturum/canli", {method: "POST", credentials: "same-origin", cache: "no-store"})
      .then((response) => { if (response.status === 401) location.replace("/giris"); })
      .catch(() => {});
  }

  // Gizli sekmede tarayıcı sayaçları dakikada bire indirir; worker'ın sayacı yavaşlamaz.
  try {
    const worker = new Worker(`/static/oturum_isci.js?ms=${PING_MS}`);
    worker.onmessage = alive;
  } catch (_) {
    setInterval(alive, PING_MS);
  }
  // Başka bir panel sekmesi kapandı: o "kapandı" dedi, açık olan bu sekme oturumu tutar.
  if (channel) channel.onmessage = (event) => { if (event.data === "kapandi") setTimeout(alive, 1500); };
  window.addEventListener("pagehide", () => {
    closing = true;
    navigator.sendBeacon("/oturum/canli?kapandi=1");
    if (channel) channel.postMessage("kapandi");
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) { closing = false; alive(); }
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) alive(); });
})();
