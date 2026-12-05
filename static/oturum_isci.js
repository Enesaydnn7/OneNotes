/* static/oturum.js'nin sayacı: gizli sekmede de 15 sn'de bir tetikler. */
const ms = Number(new URLSearchParams(self.location.search).get("ms")) || 15000;
setInterval(() => self.postMessage(1), ms);
