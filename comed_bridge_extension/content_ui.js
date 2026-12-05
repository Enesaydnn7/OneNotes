/* OneNotes COMED sayfası görünüm eklentileri (content.js kurye kalsın diye ayrı).

   1) Balonu küçült / gizle (ChatGPT eklentisindeki gibi): balonun üstüne gelince
      çıkan "–" balonu kenarda küçük bir sekmeye indirir, "×" bu sekmede ya da her
      yerde gizler. Seçim depoda durur (bubbleMode); ayarlar sayfası aynı anahtarı
      değiştirir. Balonu content.js çizer; burası yalnız düğmeleri bağlar.

   2) Gölge fare: aktarım COMED'e API ile yazar ve kart yenilenir; doktor neyin
      değiştiğini aramasın diye yarı saydam bir fare yazılan bölümleri sırayla
      gösterir, istem eklendiyse Tetkik/Hizmet/İlaç İstem ekranlarını sırayla açıp
      eklenen satırları gösterir ve sonunda "Kaydet ve İmzala" düğmesinin ÜSTÜNDE
      BEKLER. Katman pointer-events:none. Gölge fare YALNIZ ekran açıp kapatan üç
      düğmeye basar (istem çubuğu oku, menüdeki istem adı, "Geri"; navClick
      denetler); kaydetmek, imzalamak, istem eklemek/silmek her zaman doktordadır.
      Doktor fareyi ya da klavyeyi kullanınca tur durur. Ayarlardan kapatılabilir. */
(() => {
  // Eklenti yenilenince eski kopya sahipsiz kalır; yalnız son kopya çalışır. Jeton
  // sayfaya yazılır: yenilenen eklentinin kopyası ayrı bir JS dünyasında çalışır,
  // globalThis'i paylaşmaz (26 Kasım: iki kopya balonu sırayla kurdu, gidip geldi).
  const TOKEN = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  document.documentElement.dataset.onenotesUi = TOKEN;
  const alive = () => { try { return Boolean(chrome.runtime?.id); } catch (_) { return false; } };
  const current = () => document.documentElement.dataset.onenotesUi === TOKEN && alive();
  // İki balon aynı davranır: COMED sayfasındaki işlem balonu (content.js çizer)
  // ve doktor panelindeki bağlantı balonu (doctor_bridge.js çizer).
  const BOX_ID = "onenotes-comed-bridge";
  const PANEL_BOX_ID = "onenotes-panel-bridge";
  const BUBBLE_MODE_KEY = "bubbleMode";
  const BUBBLE_POS_KEY = "bubblePos";
  const BUBBLE_TAB_HIDDEN_KEY = "onenotes-bubble-hidden-tab";
  const MODES = ["full", "mini", "hidden"];
  const EDGE = 20;
  let bubbleMode = "full";
  // Konum bütün sekmelerde ortak: hangi kenar ve yükseklik (ekran yüksekliğine oran).
  let bubblePos = {side: "right", y: 0.62};

  // ------------------------------------------------------------ balon
  function tabHidden() {
    try { return sessionStorage.getItem(BUBBLE_TAB_HIDDEN_KEY) === "1"; } catch (_) { return false; }
  }

  function boxes() {
    return [BOX_ID, PANEL_BOX_ID].map((id) => document.getElementById(id)).filter(Boolean);
  }

  function place(box) {
    const mode = tabHidden() ? "hidden" : bubbleMode;
    box.dataset.mode = mode;
    box.dataset.side = bubblePos.side;
    if (box.dataset.dragging === "1" || mode === "hidden") return;
    const height = box.getBoundingClientRect().height || 52;
    const top = Math.max(64, Math.min(innerHeight - height - 12, bubblePos.y * innerHeight - height / 2));
    const edge = mode === "mini" ? "0px" : `${EDGE}px`;
    Object.assign(box.style, {top: `${Math.round(top)}px`, bottom: "auto",
      left: bubblePos.side === "left" ? edge : "auto", right: bubblePos.side === "left" ? "auto" : edge});
  }

  function applyAll() {
    boxes().forEach(place);
  }

  function save(values) {
    try { chrome.storage.local.set(values); } catch (_) { /* sahipsiz kopya */ }
  }

  function setBubbleMode(mode) {
    bubbleMode = MODES.includes(mode) ? mode : "full";
    applyAll();
    save({[BUBBLE_MODE_KEY]: bubbleMode});
  }

  /* Balon her yöne sürüklenir; bırakınca yakın kenara (sağ ya da sol) yapışır,
     yüksekliği kalır. Sürüklemeden sonraki tıklama yutulur (günlük açılmasın). */
  function draggable(box, handle) {
    let drag = null;
    let swallowClick = false;
    handle.addEventListener("pointerdown", (event) => {
      if (!current() || (event.button != null && event.button !== 0)) return;
      const rect = box.getBoundingClientRect();
      drag = {x: event.clientX, y: event.clientY, dx: event.clientX - rect.left, dy: event.clientY - rect.top, moved: false};
      handle.setPointerCapture?.(event.pointerId);
    });
    handle.addEventListener("pointermove", (event) => {
      if (!drag) return;
      if (!drag.moved && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 6) return;
      drag.moved = true;
      box.dataset.dragging = "1";
      const rect = box.getBoundingClientRect();
      Object.assign(box.style, {right: "auto", bottom: "auto",
        left: `${Math.max(0, Math.min(innerWidth - rect.width, event.clientX - drag.dx))}px`,
        top: `${Math.max(0, Math.min(innerHeight - rect.height, event.clientY - drag.dy))}px`});
    });
    const finish = (event) => {
      if (!drag) return;
      const start = drag;
      drag = null;
      box.dataset.dragging = "0";
      // Hızlı sürüklemede son hareket olayı gelmeyebilir: bırakılan noktaya göre karar ver.
      const moved = start.moved || (event && Math.hypot(event.clientX - start.x, event.clientY - start.y) >= 6);
      if (!moved) return;
      swallowClick = true;
      setTimeout(() => { swallowClick = false; }, 50);
      const rect = box.getBoundingClientRect();
      const centerX = event ? event.clientX - start.dx + rect.width / 2 : rect.left + rect.width / 2;
      const centerY = event ? event.clientY - start.dy + rect.height / 2 : rect.top + rect.height / 2;
      bubblePos = {side: centerX < innerWidth / 2 ? "left" : "right",
        y: Math.max(0.08, Math.min(0.95, centerY / innerHeight))};
      applyAll();
      save({[BUBBLE_POS_KEY]: bubblePos});
    };
    handle.addEventListener("pointerup", finish);
    handle.addEventListener("pointercancel", () => finish(null));
    box.addEventListener("click", (event) => {
      if (!swallowClick) return;
      event.stopImmediatePropagation();
      event.preventDefault();
    }, true);
  }

  // Doktor panelindeki balonda da küçült / gizle düğmeleri ve kenar görünümü.
  const PANEL_STYLE = `
    #onenotes-panel-bridge [data-onenotes-ctl]{position:absolute;right:4px;bottom:100%;padding-bottom:7px;display:flex;gap:6px;opacity:0;transform:translateY(4px);transition:opacity .15s,transform .15s;pointer-events:none}
    #onenotes-panel-bridge:hover [data-onenotes-ctl],#onenotes-panel-bridge [data-onenotes-ctl]:focus-within,#onenotes-panel-bridge[data-menu="1"] [data-onenotes-ctl]{opacity:1;transform:none;pointer-events:auto}
    #onenotes-panel-bridge [data-onenotes-ctl] button{width:24px;height:24px;min-width:24px;max-width:24px;padding:0;border-radius:50%;border:1px solid #e3e3df;background:#fff;color:#0d0d0d;display:grid;place-items:center;cursor:pointer;box-shadow:0 3px 10px #0d0d0d26}
    #onenotes-panel-bridge [data-onenotes-ctl] button:hover{background:#0d0d0d;color:#fff}
    #onenotes-panel-bridge [data-onenotes-hide-menu]{position:absolute;right:0;bottom:calc(100% + 36px);width:236px;background:#fff;color:#0d0d0d;border:1px solid #e6e6e2;border-radius:14px;box-shadow:0 18px 44px #0d0d0d33;padding:6px;display:none}
    #onenotes-panel-bridge[data-menu="1"] [data-onenotes-hide-menu]{display:block}
    #onenotes-panel-bridge [data-onenotes-hide-menu] button{display:block;width:100%;max-width:none;height:auto;text-align:left;border:0;background:none;border-radius:9px;padding:9px 10px;font:600 13px system-ui;color:#0d0d0d;cursor:pointer;box-shadow:none}
    #onenotes-panel-bridge [data-onenotes-hide-menu] button:hover{background:#f2f2ef}
    #onenotes-panel-bridge [data-onenotes-hide-menu] small{display:block;padding:6px 10px 4px;color:#6b6b66;font:500 11.5px system-ui}
    #onenotes-panel-bridge > button{cursor:grab;touch-action:none}
    #onenotes-panel-bridge[data-dragging="1"] > button{cursor:grabbing;transition:none}
    #onenotes-panel-bridge[data-mode="hidden"]{display:none !important}
    #onenotes-panel-bridge[data-mode="mini"] > button{min-width:34px;max-width:34px !important;height:44px;border-radius:22px 0 0 22px}
    #onenotes-panel-bridge[data-mode="mini"] > button [data-mark]{width:34px;min-width:34px}
    #onenotes-panel-bridge[data-mode="mini"] > button [data-label],#onenotes-panel-bridge[data-mode="mini"] [data-onenotes-min]{display:none}
    #onenotes-panel-bridge[data-side="left"][data-mode="mini"] > button{border-radius:0 22px 22px 0}
    #onenotes-panel-bridge[data-side="left"] [data-onenotes-ctl]{right:auto;left:4px}
    #onenotes-panel-bridge[data-side="left"] [data-onenotes-hide-menu]{right:auto;left:0}`;
  const CONTROLS = '<div data-onenotes-ctl><button data-onenotes-min type="button" title="Küçült" aria-label="Balonu küçült"><svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M6 12h12" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg></button><button data-onenotes-hide type="button" title="Gizle" aria-label="Balonu gizle"><svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg></button></div><div data-onenotes-hide-menu role="menu"><button data-onenotes-hide-tab type="button" role="menuitem">Bu sekmede gizle</button><button data-onenotes-hide-all type="button" role="menuitem">Her yerde gizle</button><button data-onenotes-hide-cancel type="button" role="menuitem" style="color:#6b6b66">Vazgeç</button><small>Geri açmak için: eklenti simgesi › ayarlar (⚙) › Balon.</small></div>';

  function bind(box) {
    if (box.dataset.uiBound === TOKEN) return;
    box.dataset.uiBound = TOKEN;
    const panel = box.id === PANEL_BOX_ID;
    if (panel && !box.querySelector("[data-onenotes-ctl]")) {
      const style = document.createElement("style");
      style.textContent = PANEL_STYLE;
      box.append(style);
      box.insertAdjacentHTML("beforeend", CONTROLS);
    }
    const handle = panel ? box.querySelector(":scope > button") : box.querySelector("[data-onenotes-log-orb]");
    const on = (selector, handler) => box.querySelector(selector)?.addEventListener("click", (event) => {
      if (current()) handler(event);
    });
    const closeLog = () => {
      box.querySelector("[data-onenotes-log-panel]")?.setAttribute("aria-hidden", "true");
      box.querySelector("[data-onenotes-log-orb]")?.setAttribute("aria-expanded", "false");
    };
    // Küçük balona tıklamak onu yeniden açar (content.js bu tıklamada günlüğü açmaz).
    handle?.addEventListener("click", () => { if (current() && box.dataset.mode === "mini") setBubbleMode("full"); });
    on("[data-onenotes-min]", () => { closeLog(); setBubbleMode("mini"); });
    on("[data-onenotes-hide]", () => { box.dataset.menu = box.dataset.menu === "1" ? "0" : "1"; });
    on("[data-onenotes-hide-cancel]", () => { box.dataset.menu = "0"; });
    on("[data-onenotes-hide-tab]", () => {
      try { sessionStorage.setItem(BUBBLE_TAB_HIDDEN_KEY, "1"); } catch (_) { /* yoksay */ }
      box.dataset.menu = "0";
      applyAll();
    });
    on("[data-onenotes-hide-all]", () => { box.dataset.menu = "0"; setBubbleMode("hidden"); });
    if (handle) draggable(box, handle);
    place(box);
  }

  // Balonlar sayfa açılınca ve COMED sayfayı yeniden çizdiğinde yeniden kurulur.
  const watch = () => {
    if (!current()) return;
    boxes().forEach(bind);
  };
  setInterval(watch, 700);
  watch();
  addEventListener("resize", () => { if (current()) applyAll(); });

  try {
    chrome.storage.local.get([BUBBLE_MODE_KEY, BUBBLE_POS_KEY], (value) => {
      if (chrome.runtime.lastError || !current()) return;
      bubbleMode = MODES.includes(value?.[BUBBLE_MODE_KEY]) ? value[BUBBLE_MODE_KEY] : "full";
      if (value?.[BUBBLE_POS_KEY]?.side) bubblePos = value[BUBBLE_POS_KEY];
      applyAll();
    });
    // Ayarlar sayfasında ya da başka sekmede değişince bu sekmedeki balon da anında değişir.
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area !== "local" || !current()) return;
      if (changes[BUBBLE_POS_KEY]) bubblePos = changes[BUBBLE_POS_KEY].newValue || {side: "right", y: 0.62};
      if (changes[BUBBLE_MODE_KEY]) {
        bubbleMode = MODES.includes(changes[BUBBLE_MODE_KEY].newValue) ? changes[BUBBLE_MODE_KEY].newValue : "full";
        // Ayarlardan "göster" denince bu sekmedeki gizleme de kalkar.
        if (bubbleMode !== "hidden") {
          try { sessionStorage.removeItem(BUBBLE_TAB_HIDDEN_KEY); } catch (_) { /* yoksay */ }
        }
      }
      if (changes[BUBBLE_POS_KEY] || changes[BUBBLE_MODE_KEY]) applyAll();
    });
  } catch (_) {
    // Eklenti yenilendiyse bu kopya sahipsizdir.
  }

  // ------------------------------------------------------------ gölge fare
  const GHOST_TARGETS = {
    "Muayene": ["Yakınması", "Öykü", "Fizik Muayene", "Fizik Muayene Bulguları", "İzlem ve Plan"],
    "Tanı": ["Tanılar"],
    "Özgeçmiş": ["Özgeçmiş"],
    "Soygeçmiş": ["Soygeçmiş"],
  };
  const GHOST_CAPTION = {
    "Yakınması": "Şikâyet ve başlangıç yazıldı", "Öykü": "Öykü yazıldı", "Fizik Muayene": "Fizik muayene yazıldı", "Fizik Muayene Bulguları": "Fizik muayene yazıldı",
    "İzlem ve Plan": "Tedavi ve plan yazıldı", "Tanılar": "Tanılar eklendi", "Özgeçmiş": "Özgeçmiş işlendi",
    "Soygeçmiş": "Soygeçmiş işlendi",
  };
  // Form turundan sonra eklenen istemlerin ekranları sırayla açılıp gösterilir.
  // `types`: alttaki istem tablosunun "İstem Tipi" sütunu (İlaç ekranında sütun yok).
  const ORDER_SCREENS = [
    {menu: "Tetkik İstem", sections: ["Laboratuvar", "Radyoloji"], types: ["Laboratuvar", "Radyoloji"]},
    {menu: "Hizmet İstem", sections: ["Hizmet"], types: ["Hizmet"]},
    {menu: "İlaç İstem", sections: ["İlaç"], types: null},
  ];
  const ORDER_ROWS_MAX = 8;
  const SAVE_LABEL = "Kaydet ve İmzala";
  // Normal = 25 Kasım'dan beri kullanılan hız. Çarpan hem durak bekleyişlerine hem
  // imlecin kayma/çerçeve geçiş süresine uygulanır (önceden yalnız bekleyişe; imleç
  // her hızda aynı kaydığı için "Hızlı"da hedefe varmadan geçiyordu, 3 Aralık).
  const GHOST_SPEED = {slow: 1.8, normal: 1, fast: 0.5};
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

  /* İstem ekranları. COMED'de ekranlar alt "istem" çubuğundan açılır (adres
     ?app-action=action-order-study/-procedure/-drug olur) ve "Geri" ile
     kapanır; form kaybolmaz. Gölge fare yalnız bu açma/kapama düğmelerine
     basar, istem ekranında hiçbir şeye dokunmaz. */
  const orderModal = () => [...document.querySelectorAll(".co-modal")].find((modal) => visibleRect(modal)) || null;
  const backButton = () => [...document.querySelectorAll('.co-modal [data-test="co-button-Geri"]')]
    .find((button) => visibleRect(button)) || null;
  const menuOpener = () => document.querySelector('[data-test="co-button-icon-action-button-up"]');
  const menuItem = (name) => [...document.querySelectorAll(".co-app-action-bar-settings__group .setting")]
    .find((item) => shownText(item) === name && visibleRect(item)) || null;

  /** Gölge farenin tek tıklaması: yalnız istem ekranını açan/kapatan düğmeler. */
  function navClick(el) {
    const allowed = Boolean(el) && (el.matches('[data-test="co-button-icon-action-button-up"]')
      || el.matches('.co-modal [data-test="co-button-Geri"]')
      || (el.matches(".co-app-action-bar-settings__group .setting")
        && ORDER_SCREENS.some((screen) => screen.menu === shownText(el))));
    if (allowed) el.click();
    return allowed;
  }

  /** Açık istem ekranının alttaki istem tablosu (üstteki katalog tablosu değil). */
  function orderTable() {
    return [...document.querySelectorAll(".order table.co-table")]
      .filter((table) => /İstem Bilgisi/.test(table.querySelector("thead")?.innerText || table.rows[0]?.innerText || ""))
      .pop() || null;
  }

  function orderRows(types) {
    const table = orderTable();
    if (!table) return [];
    return [...table.querySelectorAll("tbody tr.co-table__row")].filter((row) => {
      const cells = [...row.cells].map((cell) => shownText(cell));
      return cells.some(Boolean) && (!types || cells.some((text) => types.includes(text)));
    });
  }

  /** Satırdaki istemin adı: tip ve sayı hücrelerinden sonraki ilk hücrenin ilk satırı. */
  function orderName(row, types) {
    for (const cell of row.cells) {
      const first = (cell.innerText || "").split("\n").map((line) => line.trim()).find(Boolean) || "";
      if (first && !(types || []).includes(first) && !/^\d+$/.test(first)) return first.slice(0, 70);
    }
    return "";
  }

  function ghostLayer() {
    document.getElementById("onenotes-ghost")?.remove();
    const layer = document.createElement("div");
    layer.id = "onenotes-ghost";
    layer.setAttribute("aria-hidden", "true");
    layer.innerHTML = `<style>
      #onenotes-ghost{position:fixed;inset:0;z-index:2147483646;pointer-events:none}
      #onenotes-ghost *{pointer-events:none;box-sizing:border-box}
      #onenotes-ghost [data-g-halo]{position:fixed;border-radius:12px;border:2px solid #c2f26f;background:rgba(194,242,111,.14);box-shadow:0 0 0 6px rgba(194,242,111,.22);opacity:0;transition:all var(--g-halo,.45s) cubic-bezier(.22,1,.36,1)}
      #onenotes-ghost [data-g-cursor]{position:fixed;left:0;top:0;width:30px;height:30px;transition:transform var(--g-move,.75s) cubic-bezier(.22,1,.36,1),opacity .3s;opacity:0;filter:drop-shadow(0 6px 10px rgba(13,13,13,.35))}
      #onenotes-ghost [data-g-tip]{position:fixed;left:0;top:0;max-width:300px;padding:7px 11px;border-radius:10px;background:#0d0d0d;color:#fff;font:600 12.5px system-ui;white-space:nowrap;opacity:0;transition:transform var(--g-move,.75s) cubic-bezier(.22,1,.36,1),opacity .25s}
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
    // Hız tur sırasında da değişebilir (5 Aralık): doktor yan paneldeki kaplumbağa/
    // tavşan düğmesine basınca kalan beklemeler ve imlecin kayma süresi hemen uyar.
    let factor = GHOST_SPEED[settings.ghostSpeed] || 1;
    let layer = null;
    const applySpeed = () => {
      layer?.style.setProperty("--g-move", `${0.75 * factor}s`);
      layer?.style.setProperty("--g-halo", `${0.45 * factor}s`);
    };
    const onSpeed = (changes, area) => {
      if (area !== "local" || !changes.ghostSpeed) return;
      factor = GHOST_SPEED[changes.ghostSpeed.newValue] || 1;
      applySpeed();
    };
    try { chrome.storage.onChanged.addListener(onSpeed); } catch (_) { /* yine sabit hızla çalışır */ }
    // Bekleme küçük adımlarla sayılır; her adımda o anki hız kullanılır.
    const sleep = async (ms) => {
      let left = ms;
      while (left > 0 && !stopped) {
        const step = Math.min(50, left * factor);
        await new Promise((resolve) => setTimeout(resolve, step));
        left -= step / factor;
      }
    };
    // Kart yenilendikten sonra COMED formu birkaç saniyede çizilir.
    for (let i = 0; i < 24 && !findSaveButton(); i += 1) await new Promise((resolve) => setTimeout(resolve, 500));
    // COMED "Kaydet ve İmzala"yı form bölümlerinden önce çiziyor; bölüm başlıkları
    // gelmeden tur başlarsa hiçbir durak bulunmaz ve gölge doğrudan düğmeye gider
    // (25 Kasım canlı). Başlıklar görünene kadar (en çok ~12 sn) bekle.
    const labels = [...new Set(sections.flatMap((section) => GHOST_TARGETS[section] || []))];
    for (let i = 0; i < 24 && labels.length && !labels.some((label) => findLabel(label)); i += 1) {
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    layer = ghostLayer();
    applySpeed();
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
    const stops = labels
      .map((label) => ({label, el: findLabel(label)}))
      .filter((item) => item.el)
      .sort((a, b) => (a.el.getBoundingClientRect().top - b.el.getBoundingClientRect().top));
    for (const {label, el} of stops) {
      if (stopped) break;
      el.scrollIntoView({behavior: "smooth", block: "center"});
      [target, mark, caption] = [el, "✓ ", GHOST_CAPTION[label] || label];
      await sleep(1250);
    }
    // Sonra eklenen istemlerin ekranları: aç, satırları göster, "Geri" ile kapat.
    const waitFor = async (check, ms) => {
      for (let waited = 0; waited < ms && !stopped; waited += 250) {
        const value = check();
        if (value) return value;
        await new Promise((resolve) => setTimeout(resolve, 250));
      }
      return stopped ? null : check();
    };
    const showOrderScreen = async ({menu, types}) => {
      if (!document.querySelector(".co-app-action-bar-settings.open")) {
        const opener = menuOpener();
        if (!opener) return false;
        [target, mark, caption] = [opener, "", "İstemler"];
        await sleep(1000);
        if (stopped) return false;
        navClick(opener);
      }
      const item = await waitFor(() => menuItem(menu), 3000);
      if (!item) return false;
      [target, mark, caption] = [item, "", menu];
      await sleep(1000);
      if (stopped) return false;
      navClick(item);
      if (!await waitFor(backButton, 6000)) return false;
      const rows = await waitFor(() => (orderRows(types).length ? orderRows(types) : null), 8000) || [];
      const table = orderTable();
      if (table && !stopped) {
        table.scrollIntoView({behavior: "smooth", block: "center"});
        [target, mark, caption] = [table, "✓ ", `${menu}: ${rows.length} istem`];
        await sleep(1100);
      }
      for (const row of rows.slice(0, ORDER_ROWS_MAX)) {
        if (stopped) break;
        row.scrollIntoView({behavior: "smooth", block: "center"});
        [target, mark, caption] = [row, "✓ ", orderName(row, types)];
        await sleep(900);
      }
      // Doktor ekranda bir şeye bastıysa ekran açık kalır, ona bırakılır.
      const back = backButton();
      if (stopped || !back) return false;
      [target, mark, caption] = [back, "", "Geri · ekranı kapatıyorum"];
      await sleep(1100);
      if (stopped) return false;
      navClick(back);
      return Boolean(await waitFor(() => !backButton(), 4000));
    };
    for (const screen of ORDER_SCREENS.filter((s) => s.sections.some((name) => sections.includes(name)))) {
      if (stopped || !await showOrderScreen(screen)) break;
    }
    if (!stopped) navClick(backButton());
    const save = findSaveButton();
    if (!save) {
      layer.remove();
      return;
    }
    if (!stopped) save.scrollIntoView({behavior: "smooth", block: "center"});
    layer.dataset.final = "1";
    // Sayfa kaydırılsa da gölge düğmenin üstünde kalır (track). Doktor sayfada
    // herhangi bir yere basınca (ya da 3 dk sonra) kaybolur: 25 Kasım'da Hizmet
    // İstem penceresi açılınca balon boş yerde asılı kalıyordu.
    [target, mark, caption] = [save, SAVE_LABEL, " sizde · kontrol edip basın"];
    const cleanup = () => {
      layer.remove();
      try { chrome.storage.onChanged.removeListener(onSpeed); } catch (_) { /* yok say */ }
    };
    addEventListener("pointerdown", cleanup, {once: true, capture: true});
    setTimeout(cleanup, 180000);
  }

  globalThis.__onenotesGhostTour = (sections) => {
    if (current()) ghostTour(Array.isArray(sections) ? sections : []).catch(() => {});
  };
})();
