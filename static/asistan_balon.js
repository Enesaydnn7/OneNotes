/* Admin sayfalarının sağ altındaki Asistan baloncuğu. Tıklayınca küçük bir pencerede
   Asistan açılır (aynı sayfa: /admin/asistan?gomulu=1; sohbetler ve sekmeler ortak).
   Pencere ilk açılışta yüklenir; kapatınca içindeki sohbet sürer. */
(() => {
  "use strict";
  if (document.getElementById("asb-btn")) return;

  const button = document.createElement("button");
  button.id = "asb-btn";
  button.type = "button";
  button.className = "asb-btn";
  button.title = "Asistan'a sor";
  button.setAttribute("aria-label", "Asistan'ı aç");
  button.setAttribute("aria-expanded", "false");
  button.innerHTML = '<i class="bi bi-stars"></i><span class="asb-close"><i class="bi bi-x-lg"></i></span>';

  const panel = document.createElement("section");
  panel.id = "asb-panel";
  panel.className = "asb-panel";
  panel.setAttribute("aria-label", "Asistan");
  panel.hidden = true;
  panel.innerHTML = `
    <header class="asb-head">
      <span class="asb-mark"><i class="bi bi-stars"></i></span>
      <div class="asb-title"><b>Asistan</b><small>Sistem, panel ve müşteri soruları</small></div>
      <a class="asb-icon" href="/admin/asistan" title="Tam ekranda aç" aria-label="Tam ekranda aç"><i class="bi bi-arrows-angle-expand"></i></a>
      <button class="asb-icon" type="button" data-asb-close title="Kapat" aria-label="Kapat"><i class="bi bi-x-lg"></i></button>
    </header>
    <div class="asb-body"></div>`;

  document.body.append(panel, button);

  function toggle(open) {
    const show = open === undefined ? panel.hidden : open;
    if (show && !panel.querySelector("iframe")) {
      const frame = document.createElement("iframe");
      frame.src = "/admin/asistan?gomulu=1";
      frame.title = "Asistan";
      panel.querySelector(".asb-body").appendChild(frame);
    }
    panel.hidden = !show;
    button.classList.toggle("open", show);
    button.setAttribute("aria-expanded", String(show));
    if (show) {
      try {
        panel.querySelector("iframe").contentWindow.document.getElementById("as-input")?.focus();
      } catch (_) { /* yüklenmedi */ }
    }
  }

  button.addEventListener("click", () => toggle());
  panel.querySelector("[data-asb-close]").addEventListener("click", () => toggle(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !panel.hidden) toggle(false);
  });
})();
