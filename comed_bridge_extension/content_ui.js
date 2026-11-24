/* OneNotes COMED sayfası görünüm eklentileri (content.js kurye kalsın diye ayrı).

   1) Balonu küçült / gizle (ChatGPT eklentisindeki gibi): balonun üstüne gelince
      çıkan "–" balonu kenarda küçük bir sekmeye indirir, "×" bu sekmede ya da her
      yerde gizler. Seçim depoda durur (bubbleMode); ayarlar sayfası aynı anahtarı
      değiştirir. Balonu content.js çizer; burası yalnız düğmeleri bağlar.

   2) Gölge fare: aktarım COMED'e API ile yazar ve kart yenilenir; doktor neyin
      değiştiğini aramasın diye yarı saydam bir fare yazılan bölümleri sırayla
      gösterir ve sonunda "Kaydet ve İmzala" düğmesinin ÜSTÜNDE BEKLER.
      Gölge fare HİÇBİR ŞEYE TIKLAMAZ: katman pointer-events:none, kodda tıklama
      yok. Kaydetmek ve imzalamak her zaman doktordadır. Doktor fareyi ya da
      klavyeyi kullanınca tur durur. Ayarlardan kapatılabilir. */
(() => {
  // Eklenti yenilenince eski kopya sahipsiz kalır; yalnız son kopya çalışır.
  const TOKEN = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  globalThis.__onenotesUiToken = TOKEN;
  const current = () => globalThis.__onenotesUiToken === TOKEN;
  const BOX_ID = "onenotes-comed-bridge";
  const BUBBLE_MODE_KEY = "bubbleMode";
  const BUBBLE_TAB_HIDDEN_KEY = "onenotes-bubble-hidden-tab";
  const MODES = ["full", "mini", "hidden"];
  let bubbleMode = "full";

  // ------------------------------------------------------------ balon
  function tabHidden() {
    try { return sessionStorage.getItem(BUBBLE_TAB_HIDDEN_KEY) === "1"; } catch (_) { return false; }
  }

  function applyBubbleMode() {
    const box = document.getElementById(BOX_ID);
    if (box) box.dataset.mode = tabHidden() ? "hidden" : bubbleMode;
  }

  function setBubbleMode(mode) {
    bubbleMode = MODES.includes(mode) ? mode : "full";
    applyBubbleMode();
    try { chrome.storage.local.set({[BUBBLE_MODE_KEY]: bubbleMode}); } catch (_) { /* sahipsiz kopya */ }
  }

  function bind(box) {
    if (box.dataset.uiBound === TOKEN) return;
    box.dataset.uiBound = TOKEN;
    const on = (selector, handler) => box.querySelector(selector)?.addEventListener("click", (event) => {
      if (current()) handler(event);
    });
    const closeLog = () => {
      box.querySelector("[data-onenotes-log-panel]")?.setAttribute("aria-hidden", "true");
      box.querySelector("[data-onenotes-log-orb]")?.setAttribute("aria-expanded", "false");
    };
    // Küçük balona tıklamak onu yeniden açar (content.js bu tıklamada günlüğü açmaz).
    on("[data-onenotes-log-orb]", () => { if (box.dataset.mode === "mini") setBubbleMode("full"); });
    on("[data-onenotes-min]", () => { closeLog(); setBubbleMode("mini"); });
    on("[data-onenotes-hide]", () => { box.dataset.menu = box.dataset.menu === "1" ? "0" : "1"; });
    on("[data-onenotes-hide-cancel]", () => { box.dataset.menu = "0"; });
    on("[data-onenotes-hide-tab]", () => {
      try { sessionStorage.setItem(BUBBLE_TAB_HIDDEN_KEY, "1"); } catch (_) { /* yoksay */ }
      box.dataset.menu = "0";
      applyBubbleMode();
    });
    on("[data-onenotes-hide-all]", () => { box.dataset.menu = "0"; setBubbleMode("hidden"); });
    applyBubbleMode();
  }

  // content.js balonu sayfa açılınca ve COMED sayfayı yeniden çizdiğinde yeniden kurar.
  const watch = () => {
    if (!current()) return;
    const box = document.getElementById(BOX_ID);
    if (box) bind(box);
  };
  setInterval(watch, 700);
  watch();

  try {
    chrome.storage.local.get([BUBBLE_MODE_KEY], (value) => {
      if (chrome.runtime.lastError || !current()) return;
      bubbleMode = MODES.includes(value?.[BUBBLE_MODE_KEY]) ? value[BUBBLE_MODE_KEY] : "full";
      applyBubbleMode();
    });
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area !== "local" || !changes[BUBBLE_MODE_KEY] || !current()) return;
      bubbleMode = MODES.includes(changes[BUBBLE_MODE_KEY].newValue) ? changes[BUBBLE_MODE_KEY].newValue : "full";
      // Ayarlardan "göster" denince bu sekmedeki gizleme de kalkar.
      if (bubbleMode !== "hidden") {
        try { sessionStorage.removeItem(BUBBLE_TAB_HIDDEN_KEY); } catch (_) { /* yoksay */ }
      }
      applyBubbleMode();
    });
  } catch (_) {
    // Eklenti yenilendiyse bu kopya sahipsizdir.
  }

  // ------------------------------------------------------------ gölge fare
  const GHOST_TARGETS = {
    "Muayene": ["Yakınması", "Öykü", "Fizik Muayene", "İzlem ve Plan"],
    "Tanı": ["Tanılar"],
    "Özgeçmiş": ["Özgeçmiş"],
    "Soygeçmiş": ["Soygeçmiş"],
  };
  const GHOST_CAPTION = {
    "Yakınması": "Şikâyet ve başlangıç yazıldı", "Öykü": "Öykü yazıldı", "Fizik Muayene": "Fizik muayene yazıldı",
    "İzlem ve Plan": "Tedavi ve plan yazıldı", "Tanılar": "Tanılar eklendi", "Özgeçmiş": "Özgeçmiş işlendi",
    "Soygeçmiş": "Soygeçmiş işlendi",
  };
  const SAVE_LABEL = "Kaydet ve İmzala";
  const GHOST_SPEED = {slow: 1.5, normal: 1, fast: 0.55};
  const foldTr = (text) => String(text || "").toLocaleLowerCase("tr-TR").replace(/ı/g, "i").replace(/\s+/g, " ").trim();
  const shownText = (el) => (el?.innerText || "").replace(/\s+/g, " ").trim();

  function visibleRect(el) {
    const rect = el?.getBoundingClientRect?.();
    return rect && rect.width > 0 && rect.height > 0 ? rect : null;
  }

  /** Görünen metni tam olarak `label` olan ilk öğe (OneNotes katmanları hariç). */
  function findLabel(label) {
    const wanted = foldTr(label);
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (foldTr(node.nodeValue) !== wanted) continue;
      const el = node.parentElement;
      if (!el || el.closest(`#${BOX_ID},#onenotes-ghost`)) continue;
      if (visibleRect(el)) return el;
    }
    return null;
  }

  /** Kartın ana "Kaydet ve İmzala" düğmesi (pencere/iletişim kutusundakiler değil). Yalnız konumu okunur. */
  function findSaveButton() {
    return [...document.querySelectorAll("button")].find((button) => shownText(button) === SAVE_LABEL
      && !button.closest(".co-modal,.co-document-popup,[role=dialog],.document-fill__footer")
      && visibleRect(button)) || null;
  }

  function ghostLayer() {
    document.getElementById("onenotes-ghost")?.remove();
    const layer = document.createElement("div");
    layer.id = "onenotes-ghost";
    layer.setAttribute("aria-hidden", "true");
    layer.innerHTML = `<style>
      #onenotes-ghost{position:fixed;inset:0;z-index:2147483646;pointer-events:none}
      #onenotes-ghost *{pointer-events:none;box-sizing:border-box}
      #onenotes-ghost [data-g-halo]{position:fixed;border-radius:12px;border:2px solid #c2f26f;background:rgba(194,242,111,.14);box-shadow:0 0 0 6px rgba(194,242,111,.22);opacity:0;transition:all .45s cubic-bezier(.22,1,.36,1)}
      #onenotes-ghost [data-g-cursor]{position:fixed;left:0;top:0;width:30px;height:30px;transition:transform .75s cubic-bezier(.22,1,.36,1),opacity .3s;opacity:0;filter:drop-shadow(0 6px 10px rgba(13,13,13,.35))}
      #onenotes-ghost [data-g-tip]{position:fixed;left:0;top:0;max-width:300px;padding:7px 11px;border-radius:10px;background:#0d0d0d;color:#fff;font:600 12.5px system-ui;white-space:nowrap;opacity:0;transition:transform .75s cubic-bezier(.22,1,.36,1),opacity .25s}
      #onenotes-ghost [data-g-tip] b{color:#c2f26f;font-weight:700}
      #onenotes-ghost[data-final="1"] [data-g-halo]{border-color:#0d0d0d;background:rgba(194,242,111,.25);animation:onenotes-ghost-pulse 1.6s ease-out infinite}
      @keyframes onenotes-ghost-pulse{0%{box-shadow:0 0 0 0 rgba(194,242,111,.75)}100%{box-shadow:0 0 0 14px rgba(194,242,111,0)}}
      @media (prefers-reduced-motion:reduce){#onenotes-ghost *{transition:none!important;animation:none!important}}
    </style><div data-g-halo></div>
    <svg data-g-cursor viewBox="0 0 30 30"><path d="M5 3l18 11.5-8.2 1.6 4.8 8.9-3.3 1.8-4.8-9-6.5 5.4z" fill="#fff" fill-opacity=".92" stroke="#0d0d0d" stroke-width="1.6" stroke-linejoin="round"/><circle cx="5" cy="3" r="2.4" fill="#c2f26f"/></svg>
    <div data-g-tip><b></b><span></span></div>`;
    document.documentElement.appendChild(layer);
    return layer;
  }

  async function ghostTour(sections) {
    let settings = {};
    try { settings = await chrome.storage.local.get(["ghostCursor", "ghostSpeed"]); } catch (_) { return; }
    if (settings.ghostCursor === false || !current()) return;
    const factor = GHOST_SPEED[settings.ghostSpeed] || 1;
    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms * factor));
    // Kart yenilendikten sonra COMED formu birkaç saniyede çizilir.
    for (let i = 0; i < 24 && !findSaveButton(); i += 1) await sleep(500);
    const layer = ghostLayer();
    const cursor = layer.querySelector("[data-g-cursor]");
    const halo = layer.querySelector("[data-g-halo]");
    const tip = layer.querySelector("[data-g-tip]");
    let stopped = false;
    const stop = () => { stopped = true; };
    // Hedef (ve yazısı) her karede yeniden ölçülür: sayfa kayarken de gölge
    // doğru yerde kalır (yumuşak kaydırma bitmeden ölçmek kaydırıyordu).
    let target = null;
    let mark = "";
    let caption = "";
    // Doktor kendi işine başlarsa tur durur (ekranı onunla çekişmeyiz).
    for (const name of ["pointerdown", "keydown", "wheel"]) addEventListener(name, stop, {once: true, capture: true});
    const pointAt = (el) => {
      const rect = visibleRect(el);
      if (!rect) return false;
      const x = rect.left + Math.min(rect.width * 0.5, 70);
      const y = rect.top + rect.height * 0.6;
      cursor.style.opacity = "1";
      cursor.style.transform = `translate(${x}px, ${y}px)`;
      Object.assign(halo.style, {opacity: "1", left: `${rect.left - 8}px`, top: `${rect.top - 6}px`,
        width: `${rect.width + 16}px`, height: `${rect.height + 12}px`});
      tip.querySelector("b").textContent = mark;
      tip.querySelector("span").textContent = caption;
      tip.style.opacity = "1";
      // Yazı imlecin sağ altında; ekranın dibindeyse (alt araç çubuğundaki düğme) üstünde.
      const tipX = Math.max(8, Math.min(innerWidth - 320, x + 26));
      const tipY = y + 60 > innerHeight ? y - 56 : y + 22;
      tip.style.transform = `translate(${tipX}px, ${tipY}px)`;
      return true;
    };
    const track = () => {
      if (!document.getElementById("onenotes-ghost")) return;
      if (target) layer.style.opacity = pointAt(target) ? "1" : "0";
      requestAnimationFrame(track);
    };
    // Başlangıç: balonun yanından çıkar (yazı da oradan, sol üstten değil).
    const start = `translate(${innerWidth - 90}px, ${Math.round(innerHeight * 0.55)}px)`;
    cursor.style.transform = start;
    tip.style.transform = start;
    await sleep(60);
    requestAnimationFrame(track);
    // Bölümler sayfadaki sırasıyla (yukarıdan aşağı) gezilir.
    const stops = [...new Set(sections.flatMap((section) => GHOST_TARGETS[section] || []))]
      .map((label) => ({label, el: findLabel(label)}))
      .filter((item) => item.el)
      .sort((a, b) => (a.el.getBoundingClientRect().top - b.el.getBoundingClientRect().top));
    for (const {label, el} of stops) {
      if (stopped) break;
      el.scrollIntoView({behavior: "smooth", block: "center"});
      [target, mark, caption] = [el, "✓ ", GHOST_CAPTION[label] || label];
      await sleep(1250);
    }
    const save = findSaveButton();
    if (!save) {
      layer.remove();
      return;
    }
    if (!stopped) save.scrollIntoView({behavior: "smooth", block: "center"});
    layer.dataset.final = "1";
    // Sayfa kaydırılsa da gölge düğmenin üstünde kalır (track); doktor düğmeye
    // basınca (ya da 3 dk sonra) kaybolur.
    [target, mark, caption] = [save, SAVE_LABEL, " sizde · kontrol edip basın"];
    const cleanup = () => layer.remove();
    save.addEventListener("pointerdown", cleanup, {once: true});
    setTimeout(cleanup, 180000);
  }

  globalThis.__onenotesGhostTour = (sections) => {
    if (current()) ghostTour(Array.isArray(sections) ? sections : []).catch(() => {});
  };
})();
