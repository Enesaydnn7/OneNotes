/* Admin paneli · Asistan.
   Solda sohbet geçmişi ve maliyet, üstte açık sohbet sekmeleri, ortada sohbet.
   Cevap satır satır (NDJSON) akar; "Durdur" isteği keser, sunucu yazılan kısmı saklar.
   Açık sekmeler tarayıcıda hatırlanır (localStorage), sohbetlerin kendisi sunucuda. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const WRITE = {"X-OneNotes-Console": "1", "Content-Type": "application/json"};
  const TABS_KEY = "onenotes.asistan.sekmeler";
  const MODEL_KEY = "onenotes.asistan.model";
  const DRAFT = "yeni";
  const SUGGESTIONS = [
    ["Müşteri sorusu", "Müşteri \"LDAP ile giriş olur mu?\" diye soruyor. Ne diyeyim?"],
    ["Panel işi", "Yeni bir hastaneyi Microsoft (Entra) girişiyle nasıl eklerim? Adım adım anlat."],
    ["Güvenlik", "Hastanenin bilgi işlemi verilerin nerede ve nasıl saklandığını soruyor."],
    ["COMED", "COMED'e aktarım nasıl çalışıyor, doktor ne yapıyor?"],
    ["Maliyet", "Bir görüşmenin bize yapay zekâ maliyeti ne kadar?"],
    ["Sorun giderme", "Eklenti kartı COMED'de görünmüyor. Ne kontrol etmeliyim?"],
  ];

  const state = {
    list: [],               // soldaki sohbetler (sunucudan)
    convos: new Map(),      // id -> {sohbet, mesajlar, loaded, stream}
    tabs: [DRAFT],
    active: DRAFT,
    ready: false,           // API anahtarı var mı
    status: null,
  };

  // ------------------------------------------------------------ yardımcılar
  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (c) => (
      {"&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"}[c]));
  }

  async function api(path, options = {}) {
    const method = options.method || "GET";
    const response = await fetch(path, {
      credentials: "same-origin", ...options,
      headers: method === "GET" ? {} : WRITE,
    });
    if (response.status === 401) {
      location.href = "/admin/login";
      throw new Error("Oturum kapandı");
    }
    if (!response.ok) throw new Error(await errorText(response));
    return response.json();
  }

  async function errorText(response) {
    try {
      const body = await response.json();
      if (typeof body.detail === "string") return body.detail;
      if (Array.isArray(body.detail) && body.detail[0]) return body.detail[0].msg || "Geçersiz istek";
    } catch (_) { /* gövde JSON değil */ }
    return `İstek başarısız (${response.status})`;
  }

  function usd(value) {
    const n = Number(value) || 0;
    const digits = n === 0 ? 2 : n < 0.1 ? 4 : 2;
    return "$" + n.toLocaleString("tr-TR", {minimumFractionDigits: digits, maximumFractionDigits: digits});
  }

  const num = (value) => (Number(value) || 0).toLocaleString("tr-TR");

  function dayGroup(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "Daha eski";
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    const days = Math.floor((start - new Date(date.getFullYear(), date.getMonth(), date.getDate())) / 864e5);
    if (days <= 0) return "Bugün";
    if (days === 1) return "Dün";
    if (days < 7) return "Son 7 gün";
    if (days < 30) return "Son 30 gün";
    return "Daha eski";
  }

  function shortTime(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    const today = dayGroup(iso) === "Bugün";
    return today ? date.toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit"})
      : date.toLocaleDateString("tr-TR", {day: "numeric", month: "short"});
  }

  function storeTabs() {
    try {
      localStorage.setItem(TABS_KEY, JSON.stringify({tabs: state.tabs, active: state.active}));
    } catch (_) { /* gizli pencere vb. */ }
  }

  function loadTabs() {
    try {
      const saved = JSON.parse(localStorage.getItem(TABS_KEY) || "null");
      if (saved && Array.isArray(saved.tabs)) return saved;
    } catch (_) { /* yok say */ }
    return null;
  }

  // ------------------------------------------------------------ markdown
  /* Asistanın cevapları Markdown. Önce her şey kaçışlanır, sonra yalnız bilinen
     biçimler etikete çevrilir: cevaptaki HTML hiçbir zaman sayfaya karışmaz. */
  function inline(text) {
    const codes = [];
    let html = String(text).replace(/`([^`]+)`/g, (_, code) => {
      codes.push(code);
      return `\u0000${codes.length - 1}\u0000`;
    });
    html = esc(html)
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
        (_, label, url) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\*)/g, "$1<em>$2</em>");
    return html.replace(/\u0000(\d+)\u0000/g, (_, index) => `<code>${esc(codes[Number(index)])}</code>`);
  }

  const RE_FENCE = /^\s*```/;
  const RE_HEADING = /^(#{1,4})\s+(.*)$/;
  const RE_RULE = /^\s*(-{3,}|\*{3,}|_{3,})\s*$/;
  const RE_ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
  const RE_ROW = /^\s*\|.*\|\s*$/;
  const RE_TABLE_SEP = /^\s*\|?\s*:?-{3,}/;
  const RE_QUOTE = /^\s*>\s?/;

  function startsBlock(line, next) {
    return RE_FENCE.test(line) || RE_HEADING.test(line) || RE_RULE.test(line) || RE_ITEM.test(line)
      || RE_QUOTE.test(line) || (RE_ROW.test(line) && next !== undefined && RE_TABLE_SEP.test(next));
  }

  function renderItems(items) {
    let html = "";
    const stack = [];
    for (const item of items) {
      const tag = item.ordered ? "ol" : "ul";
      while (stack.length && item.indent < stack[stack.length - 1].indent) {
        html += `</li></${stack.pop().tag}>`;
      }
      const top = stack[stack.length - 1];
      if (!top || item.indent > top.indent) {
        html += `<${tag}>`;
        stack.push({indent: item.indent, tag});
      } else {
        html += "</li>";
      }
      html += `<li>${item.html}`;
    }
    while (stack.length) html += `</li></${stack.pop().tag}>`;
    return html;
  }

  function md(source) {
    const lines = String(source || "").replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      let match;
      if (RE_FENCE.test(line)) {
        const code = [];
        i += 1;
        while (i < lines.length && !RE_FENCE.test(lines[i])) code.push(lines[i++]);
        i += 1;
        out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
      } else if (!line.trim()) {
        i += 1;
      } else if ((match = line.match(RE_HEADING))) {
        const level = Math.min(match[1].length + 1, 4);  // cevapta # bile küçük başlık
        out.push(`<h${level}>${inline(match[2])}</h${level}>`);
        i += 1;
      } else if (RE_RULE.test(line)) {
        out.push("<hr>");
        i += 1;
      } else if (RE_ROW.test(line) && i + 1 < lines.length && RE_TABLE_SEP.test(lines[i + 1])) {
        const rows = [];
        while (i < lines.length && RE_ROW.test(lines[i])) rows.push(lines[i++]);
        const cells = (row) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
        const head = cells(rows[0]).map((c) => `<th>${inline(c)}</th>`).join("");
        const body = rows.slice(2).map((row) => `<tr>${cells(row).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("");
        out.push(`<div class="as-table"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`);
      } else if (RE_QUOTE.test(line)) {
        const quoted = [];
        while (i < lines.length && RE_QUOTE.test(lines[i])) quoted.push(lines[i++].replace(RE_QUOTE, ""));
        out.push(`<blockquote>${md(quoted.join("\n"))}</blockquote>`);
      } else if (RE_ITEM.test(line)) {
        const items = [];
        while (i < lines.length) {
          const current = lines[i];
          const item = current.match(RE_ITEM);
          if (item) {
            items.push({indent: item[1].replace(/\t/g, "  ").length, ordered: /\d/.test(item[2]), html: inline(item[3])});
            i += 1;
          } else if (current.trim() && /^\s+/.test(current) && items.length) {
            items[items.length - 1].html += "<br>" + inline(current.trim());
            i += 1;
          } else if (!current.trim() && i + 1 < lines.length && RE_ITEM.test(lines[i + 1])) {
            i += 1;  // maddeler arasındaki boş satır
          } else {
            break;
          }
        }
        out.push(renderItems(items));
      } else {
        const para = [];
        while (i < lines.length && lines[i].trim() && !(para.length && startsBlock(lines[i], lines[i + 1]))) {
          para.push(inline(lines[i].trim()));
          i += 1;
        }
        out.push(`<p>${para.join("<br>")}</p>`);
      }
    }
    return out.join("");
  }

  // ------------------------------------------------------------ sol liste
  function renderList() {
    const query = $("as-q").value.trim().toLocaleLowerCase("tr-TR");
    const items = state.list.filter((s) => !query || (s.baslik || "").toLocaleLowerCase("tr-TR").includes(query));
    if (!items.length) {
      $("as-list").innerHTML = `<div class="as-list-empty">${query ? "Eşleşen sohbet yok." : "Henüz sohbet yok."}</div>`;
      return;
    }
    let group = "";
    $("as-list").innerHTML = items.map((s) => {
      const head = dayGroup(s.updated_at);
      const label = head !== group ? `<div class="as-group">${head}</div>` : "";
      group = head;
      const busy = state.convos.get(s.id)?.stream ? " · yazıyor…" : "";
      return `${label}<div class="as-item${s.id === state.active ? " active" : ""}" role="listitem" data-open="${s.id}">
        <span class="as-item-t" data-title="${s.id}">${esc(s.baslik || "Yeni sohbet")}</span>
        <span class="as-item-m">${shortTime(s.updated_at)} · ${usd(s.cost_usd)}${busy}</span>
        <span class="as-item-x">
          <button class="as-icon-btn" type="button" data-rename="${s.id}" title="Yeniden adlandır" aria-label="Yeniden adlandır"><i class="bi bi-pencil"></i></button>
          <button class="as-icon-btn" type="button" data-delete="${s.id}" title="Sil" aria-label="Sohbeti sil"><i class="bi bi-trash3"></i></button>
        </span></div>`;
    }).join("");
  }

  function upsertList(sohbet) {
    if (!sohbet) return;
    const index = state.list.findIndex((s) => s.id === sohbet.id);
    if (index >= 0) state.list.splice(index, 1);
    state.list.unshift(sohbet);
    state.list.sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)));
  }

  function renderCost(cost) {
    if (!cost) return;
    $("c-today").textContent = usd(cost.bugun.usd);
    $("c-month").textContent = usd(cost.bu_ay.usd);
    $("c-total").textContent = usd(cost.toplam.usd);
    const count = cost.toplam.cevap;
    $("c-sub").textContent = count
      ? `${num(count)} cevap · ortalama ${usd(cost.toplam.usd / count)} / cevap`
      : "Henüz cevap yok.";
  }

  // ------------------------------------------------------------ sekmeler
  function tabTitle(id) {
    if (id === DRAFT) return "Yeni sohbet";
    const convo = state.convos.get(id);
    const item = state.list.find((s) => s.id === id);
    return (convo?.sohbet?.baslik || item?.baslik || "Yeni sohbet");
  }

  function renderTabs() {
    $("as-tabs").innerHTML = state.tabs.map((id) => {
      const busy = id !== DRAFT && state.convos.get(id)?.stream;
      return `<div class="as-tab${id === state.active ? " active" : ""}" role="tab" aria-selected="${id === state.active}" data-tab="${id}" title="${esc(tabTitle(id))}">
        ${busy ? '<span class="as-tab-dot" aria-label="yazıyor"></span>' : ""}
        <span class="as-tab-t">${esc(tabTitle(id))}</span>
        <button class="as-tab-x" type="button" data-close="${id}" aria-label="Sekmeyi kapat"><i class="bi bi-x-lg"></i></button>
      </div>`;
    }).join("");
  }

  async function activate(id) {
    state.active = id;
    if (!state.tabs.includes(id)) state.tabs.push(id);
    storeTabs();
    $("as-shell").classList.remove("side-open");
    renderTabs();
    renderList();
    renderChat();
    syncComposer();
    if (id !== DRAFT) {
      const convo = state.convos.get(id);
      if (!convo || !convo.loaded) await loadConvo(id);
    }
    $("as-input").focus();
  }

  async function loadConvo(id) {
    try {
      const data = await api(`/admin/api/asistan/sohbetler/${id}`);
      const previous = state.convos.get(id);
      state.convos.set(id, {sohbet: data.sohbet, mesajlar: data.mesajlar, loaded: true, stream: previous?.stream || null});
    } catch (err) {
      // Silinmiş sohbet: sekmesi kapanır.
      closeTab(id);
      return;
    }
    if (state.active === id) {
      renderTabs();
      renderChat();
    }
  }

  function closeTab(id) {
    const index = state.tabs.indexOf(id);
    if (index < 0) return;
    state.convos.get(id)?.stream?.controller?.abort();
    state.tabs.splice(index, 1);
    if (!state.tabs.length) state.tabs.push(DRAFT);
    if (state.active === id) {
      activate(state.tabs[Math.min(index, state.tabs.length - 1)]);
    } else {
      storeTabs();
      renderTabs();
    }
  }

  function newChat() {
    if (!state.tabs.includes(DRAFT)) state.tabs.push(DRAFT);
    activate(DRAFT);
  }

  // ------------------------------------------------------------ sohbet
  function messageHTML(m) {
    if (m.rol === "user") {
      return `<div class="as-msg user"><div class="as-bubble">${esc(m.metin)}</div></div>`;
    }
    const error = m.durum === "hata";
    const tokensIn = (m.input_tokens || 0) + (m.cache_read_tokens || 0) + (m.cache_write_tokens || 0);
    const detail = `Giriş ${num(m.input_tokens)} · önbellekten ${num(m.cache_read_tokens)} · önbelleğe yazılan ${num(m.cache_write_tokens)} · çıkış ${num(m.output_tokens)} token`;
    const meta = error ? "" : `<div class="as-meta">
        <span>${esc(m.model || "")}</span><span>·</span>
        <span>${((m.sure_ms || 0) / 1000).toLocaleString("tr-TR", {maximumFractionDigits: 1})} sn</span><span>·</span>
        <span title="${esc(detail)}">${num(tokensIn)} giriş / ${num(m.output_tokens)} çıkış token</span><span>·</span>
        <span title="Bu cevabın Claude API maliyeti">${usd(m.cost_usd)}</span>
        <span class="as-meta-sep"></span>
        <button class="as-act" type="button" data-copy="${m.id}" title="Kopyala"><i class="bi bi-clipboard"></i></button>
        <button class="as-act${m.geri_bildirim === 1 ? " on" : ""}" type="button" data-fb="${m.id}" data-value="1" title="İşe yaradı"><i class="bi bi-hand-thumbs-up"></i></button>
        <button class="as-act${m.geri_bildirim === -1 ? " on down" : ""}" type="button" data-fb="${m.id}" data-value="-1" title="Yanlış ya da eksik"><i class="bi bi-hand-thumbs-down"></i></button>
      </div>`;
    const note = m.durum === "yarim" ? '<div class="as-note"><i class="bi bi-exclamation-circle"></i> Cevap yarıda kaldı.</div>' : "";
    return `<div class="as-msg assistant${error ? " as-msg-error" : ""}"><div class="as-avatar"><i class="bi bi-stars"></i></div>
      <div class="as-body"><div class="as-md">${error ? `<p><i class="bi bi-exclamation-triangle"></i> ${esc(m.metin)}</p>` : md(m.metin)}</div>${note}${meta}</div></div>`;
  }

  function liveHTML(stream) {
    const body = stream.text
      ? md(stream.text) + '<span class="as-caret"></span>'
      : '<div class="as-thinking"><span></span><span></span><span></span> Düşünüyor…</div>';
    const error = stream.error ? `<div class="as-note"><i class="bi bi-exclamation-triangle"></i> ${esc(stream.error)}</div>` : "";
    return `<div class="as-msg assistant" id="as-live"><div class="as-avatar"><i class="bi bi-stars"></i></div>
      <div class="as-body"><div class="as-md" id="as-live-md">${body}</div>${error}</div></div>`;
  }

  function nearBottom() {
    const chat = $("as-chat");
    return chat.scrollHeight - chat.scrollTop - chat.clientHeight < 120;
  }

  function scrollBottom() {
    const chat = $("as-chat");
    chat.scrollTop = chat.scrollHeight;
  }

  function renderChat() {
    const chat = $("as-chat");
    const convo = state.active === DRAFT ? null : state.convos.get(state.active);
    if (!convo || (!convo.mesajlar.length && !convo.stream)) {
      if (convo && !convo.loaded) {
        chat.innerHTML = '<div class="as-thread"><div class="as-thinking"><span></span><span></span><span></span> Yükleniyor…</div></div>';
        return;
      }
      chat.innerHTML = "";
      chat.appendChild($("tpl-empty").content.cloneNode(true));
      $("as-suggest").innerHTML = SUGGESTIONS.map(([tag, text], index) =>
        `<button class="as-sug" type="button" data-suggest="${index}"><small>${esc(tag)}</small>${esc(text)}</button>`).join("");
      return;
    }
    chat.innerHTML = `<div class="as-thread">${convo.mesajlar.map(messageHTML).join("")}${convo.stream ? liveHTML(convo.stream) : ""}</div>`;
    scrollBottom();
  }

  let liveTimer = null;
  function renderLive(id) {
    if (state.active !== id || liveTimer) return;
    liveTimer = setTimeout(() => {
      liveTimer = null;
      const convo = state.convos.get(id);
      const live = $("as-live");
      if (state.active !== id || !convo?.stream || !live) return;
      const stick = nearBottom();
      live.outerHTML = liveHTML(convo.stream);
      if (stick) scrollBottom();
    }, 40);
  }

  function syncComposer() {
    const convo = state.active === DRAFT ? null : state.convos.get(state.active);
    const busy = Boolean(convo?.stream);
    $("as-send").classList.toggle("hidden", busy);
    $("as-stop").classList.toggle("hidden", !busy);
    $("as-stop").disabled = Boolean(convo?.stream?.stopping);
    $("as-send").disabled = !state.ready;
    $("as-input").disabled = !state.ready;
  }

  function autosize() {
    const input = $("as-input");
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 220) + "px";
  }

  async function send(text) {
    text = String(text || "").trim();
    if (!text || !state.ready) return;
    let id = state.active;
    if (id !== DRAFT && state.convos.get(id)?.stream) return;
    $("as-input").value = "";
    autosize();
    if (id === DRAFT) {
      let sohbet;
      try {
        sohbet = await api("/admin/api/asistan/sohbetler", {method: "POST"});
      } catch (err) {
        showBanner(err.message);
        $("as-input").value = text;
        return;
      }
      id = sohbet.id;
      state.convos.set(id, {sohbet, mesajlar: [], loaded: true, stream: null});
      state.tabs[state.tabs.indexOf(DRAFT)] = id;
      state.active = id;
      upsertList(sohbet);
      storeTabs();
    }
    const convo = state.convos.get(id);
    const pending = {id: "bekleyen", rol: "user", metin: text};
    convo.mesajlar.push(pending);
    const controller = new AbortController();
    convo.stream = {text: "", error: "", controller};
    renderTabs();
    renderList();
    renderChat();
    syncComposer();

    let finished = false;
    try {
      const response = await fetch(`/admin/api/asistan/sohbetler/${id}/mesaj`, {
        method: "POST", credentials: "same-origin", headers: WRITE,
        body: JSON.stringify({metin: text, model: $("as-model").value || null}), signal: controller.signal,
      });
      if (response.status === 401) {
        location.href = "/admin/login";
        return;
      }
      if (!response.ok) {
        const message = await errorText(response);
        convo.mesajlar = convo.mesajlar.filter((m) => m !== pending);
        convo.stream = null;
        if (state.active === id) $("as-input").value = text;
        showBanner(message);
        finished = true;
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const {value, done} = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, {stream: true});
        let cut;
        while ((cut = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, cut).trim();
          buffer = buffer.slice(cut + 1);
          if (line) finished = handleEvent(id, JSON.parse(line)) || finished;
        }
      }
    } catch (err) {
      if (err.name !== "AbortError" && convo.stream) convo.stream.error = "Bağlantı koptu: " + err.message;
    } finally {
      if (!finished) {
        // Durduruldu ya da bağlantı koptu: sunucu yazılan kısmı kaydetti, oradan oku.
        convo.stream = null;
        setTimeout(() => loadConvo(id).then(refreshSide).then(() => refreshStatus().catch(() => {})), 700);
      }
      renderTabs();
      renderList();
      if (state.active === id) {
        renderChat();
        syncComposer();
      }
    }
  }

  function handleEvent(id, event) {
    const convo = state.convos.get(id);
    if (!convo) return false;
    if (event.t === "basladi") {
      const index = convo.mesajlar.findIndex((m) => m.id === "bekleyen");
      if (index >= 0) convo.mesajlar[index] = event.soru;
      const item = state.list.find((s) => s.id === id);
      if (item && !item.baslik) {
        refreshSide();
      }
    } else if (event.t === "metin" && convo.stream) {
      convo.stream.text += event.d;
      renderLive(id);
    } else if (event.t === "hata" && convo.stream) {
      convo.stream.error = event.d;
    } else if (event.t === "son") {
      convo.mesajlar.push(event.mesaj);
      convo.sohbet = event.sohbet || convo.sohbet;
      convo.stream = null;
      upsertList(event.sohbet);
      renderCost(event.maliyet);
      return true;
    }
    return false;
  }

  /* Sunucuya "durdur" denir: cevap orada kesilir, yazılan kısım kaydedilip akış
     normal biter. Sunucu birkaç saniyede bitirmezse (ör. hâlâ düşünüyor) istek kesilir. */
  async function stop() {
    const id = state.active;
    const convo = state.convos.get(id);
    if (!convo?.stream || convo.stream.stopping) return;
    convo.stream.stopping = true;
    $("as-stop").disabled = true;
    const stream = convo.stream;
    try {
      await api(`/admin/api/asistan/sohbetler/${id}/durdur`, {method: "POST"});
    } catch (_) { /* aşağıdaki kesme yeter */ }
    setTimeout(() => {
      if (convo.stream === stream) stream.controller.abort();
    }, 4000);
  }

  async function refreshSide() {
    try {
      const data = await api("/admin/api/asistan/sohbetler");
      state.list = data.sohbetler;
      for (const s of state.list) {
        const convo = state.convos.get(s.id);
        if (convo) convo.sohbet = s;
      }
      renderList();
      renderTabs();
    } catch (_) { /* bir sonraki yenilemede */ }
  }

  // ------------------------------------------------------------ eylemler
  async function copyMessage(id) {
    const convo = state.convos.get(state.active);
    const message = convo?.mesajlar.find((m) => String(m.id) === String(id));
    if (!message) return;
    try {
      await navigator.clipboard.writeText(message.metin);
    } catch (_) {
      const area = document.createElement("textarea");
      area.value = message.metin;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    flash(`[data-copy="${id}"]`, "bi-check2");
  }

  function flash(selector, icon) {
    const button = document.querySelector(selector);
    const i = button?.querySelector("i");
    if (!i) return;
    const old = i.className;
    i.className = "bi " + icon;
    setTimeout(() => { i.className = old; }, 1400);
  }

  async function feedback(id, value) {
    const convo = state.convos.get(state.active);
    const message = convo?.mesajlar.find((m) => String(m.id) === String(id));
    if (!message) return;
    const next = message.geri_bildirim === value ? 0 : value;
    try {
      await api(`/admin/api/asistan/mesajlar/${id}/geri-bildirim`, {method: "POST", body: JSON.stringify({deger: next})});
      message.geri_bildirim = next;
      renderChat();
    } catch (err) {
      showBanner(err.message);
    }
  }

  function startRename(id) {
    const span = document.querySelector(`[data-title="${id}"]`);
    if (!span) return;
    const item = state.list.find((s) => s.id === id);
    const input = document.createElement("input");
    input.className = "as-rename";
    input.value = item?.baslik || "";
    input.maxLength = 120;
    input.style.cssText = "width:100%;border:1px solid var(--ink);border-radius:6px;padding:2px 6px;font:inherit;font-size:13px";
    span.replaceWith(input);
    input.focus();
    input.select();
    let done = false;
    const finish = async (save) => {
      if (done) return;
      done = true;
      const title = input.value.trim();
      if (save && title && title !== item?.baslik) {
        try {
          const sohbet = await api(`/admin/api/asistan/sohbetler/${id}`, {method: "PATCH", body: JSON.stringify({baslik: title})});
          if (item) item.baslik = sohbet.baslik;
          const convo = state.convos.get(id);
          if (convo) convo.sohbet = sohbet;
        } catch (err) {
          showBanner(err.message);
        }
      }
      renderList();
      renderTabs();
    };
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") finish(true);
      if (event.key === "Escape") finish(false);
    });
    input.addEventListener("blur", () => finish(true));
    input.addEventListener("click", (event) => event.stopPropagation());
  }

  async function removeChat(id) {
    const item = state.list.find((s) => s.id === id);
    if (!confirm(`"${item?.baslik || "Bu sohbet"}" silinsin mi? Maliyeti toplamda kalır.`)) return;
    try {
      await api(`/admin/api/asistan/sohbetler/${id}`, {method: "DELETE"});
    } catch (err) {
      showBanner(err.message);
      return;
    }
    state.list = state.list.filter((s) => s.id !== id);
    closeTab(id);
    state.convos.delete(id);
    renderList();
  }

  // ------------------------------------------------------------ durum, ayarlar
  function showBanner(message, withButton = false) {
    const banner = $("as-banner");
    if (!message) {
      banner.classList.add("hidden");
      return;
    }
    banner.innerHTML = `<i class="bi bi-exclamation-circle"></i><span>${esc(message)}</span>`
      + (withButton ? '<button class="mini-btn primary" type="button" data-open-settings="1">Anahtarı gir</button>'
        : '<button class="as-icon-btn" type="button" data-hide-banner="1" aria-label="Kapat"><i class="bi bi-x-lg"></i></button>');
    banner.classList.remove("hidden");
  }

  function applyStatus(status) {
    state.status = status;
    state.ready = Boolean(status.anahtar.var);
    const dot = $("as-key-dot");
    dot.className = "as-key-dot " + (state.ready ? "ok" : "bad");
    dot.title = state.ready ? "API anahtarı tanımlı" : "API anahtarı yok";
    if (!state.ready) {
      showBanner("Asistan'ın çalışması için Claude API anahtarı gerekli. Ayarlar'dan anahtarı yapıştırın.", true);
    } else if ($("as-banner").querySelector("[data-open-settings]")) {
      showBanner("");
    }
    renderCost(status.maliyet);
    renderModels(status);
    syncComposer();
    renderSettings();
  }

  function renderModels(status) {
    const select = $("as-model");
    const models = status.modeller || [];
    if (!models.length || select.options.length) return;
    let saved = "";
    try {
      saved = localStorage.getItem(MODEL_KEY) || "";
    } catch (_) { /* yok say */ }
    select.innerHTML = models.map((m) =>
      `<option value="${esc(m.id)}">${esc(m.ad)} · ${esc(m.aciklama)}</option>`).join("");
    select.value = models.some((m) => m.id === saved) ? saved : status.varsayilan_model;
  }

  async function refreshStatus() {
    applyStatus(await api("/admin/api/asistan/durum"));
  }

  function renderSettings() {
    const status = state.status;
    if (!status) return;
    const key = status.anahtar;
    $("k-state").innerHTML = key.var
      ? `<i class="bi bi-check-circle-fill" style="color:#3fa34d"></i> Tanımlı · <b>…${esc(key.son4)}</b> · ${key.kaynak === "env" ? "sunucu ayarlarından (.env)" : "panelden girildi"}`
      : '<i class="bi bi-x-circle-fill" style="color:#e0533d"></i> Tanımlı değil — asistan cevap veremez.';
    $("k-edit").classList.toggle("hidden", key.kaynak === "env");
    $("k-note").classList.toggle("hidden", key.kaynak === "env");
    $("k-delete").classList.toggle("hidden", !(key.var && key.kaynak === "panel"));
    const price = status.fiyat;
    const effort = {low: "düşük", medium: "orta", high: "yüksek", xhigh: "çok yüksek", max: "en yüksek"}[status.effort] || status.effort;
    const rows = (status.modeller || []).map((m) => `<li>${esc(m.ad)} — ${esc(m.aciklama)}`
      + `<span>${m.fiyat ? `giriş $${m.fiyat.in} · çıkış $${m.fiyat.out} / 1M` : ""}</span></li>`).join("");
    $("m-model").innerHTML = `Varsayılan <b>${esc(status.model)}</b> · düşünme düzeyi ${esc(effort)}. `
      + "Model, yazma kutusunun altından değiştirilir (tarayıcı son seçimi hatırlar)."
      + (rows ? `<ul class="as-docs" style="margin-top:8px">${rows}</ul>` : "")
      + (price ? '<span class="as-set-note">Bilgi bankası her saat ilk soruda önbelleğe yazılır (o soru pahalıdır); aynı saat içindeki sorular çok daha ucuzdur. Model değiştirmek önbelleği yeniden yazdırır.</span>' : "");
    const check = status.kontrol_noktasi || {};
    const trDay = (iso) => (iso ? new Date(iso + "T00:00:00").toLocaleDateString("tr-TR", {day: "numeric", month: "long", year: "numeric"}) : "—");
    $("m-check").innerHTML = `<b>Kontrol noktası</b> · bilgi bankası ${esc(trDay(check.bilgi_bankasi))}`
      + ` · son yayın kaydı ${esc(trDay(check.son_kayit_tarihi))}`
      + (check.son_kayit ? `<br><span class="as-set-note">Son ${esc(String(12))} yayın kaydı (CHANGELOG) her soruda kendiliğinden eklenir. En son: ${esc(check.son_kayit)}</span>` : "")
      + (check.geride ? '<br><span class="as-set-msg bad">Bilgi bankası en son yayının gerisinde; güncellenmeli.</span>' : "");
    $("m-docs").innerHTML = status.belgeler.length
      ? status.belgeler.map((b) => `<li>${esc(b.baslik)}<span>${num(b.kelime)} kelime</span></li>`).join("")
      : '<li>Belge yok</li>';
  }

  async function saveKey() {
    const value = $("k-input").value.trim();
    const msg = $("k-msg");
    if (!value) return;
    msg.className = "as-set-msg";
    msg.textContent = "Anahtar deneniyor…";
    $("k-save").disabled = true;
    try {
      await api("/admin/api/asistan/anahtar", {method: "PUT", body: JSON.stringify({anahtar: value})});
      $("k-input").value = "";
      msg.className = "as-set-msg ok";
      msg.textContent = "Anahtar çalışıyor ve kaydedildi. Asistan hazır.";
      await refreshStatus();
    } catch (err) {
      msg.className = "as-set-msg bad";
      msg.textContent = err.message;
    } finally {
      $("k-save").disabled = false;
    }
  }

  async function deleteKey() {
    if (!confirm("API anahtarı kaldırılsın mı? Asistan, yeni anahtar girilene kadar cevap veremez.")) return;
    try {
      await api("/admin/api/asistan/anahtar", {method: "DELETE"});
      $("k-msg").className = "as-set-msg";
      $("k-msg").textContent = "Anahtar kaldırıldı.";
      await refreshStatus();
    } catch (err) {
      $("k-msg").className = "as-set-msg bad";
      $("k-msg").textContent = err.message;
    }
  }

  function openSettings() {
    $("k-msg").textContent = "";
    renderSettings();
    $("as-dialog").showModal();
    if (!state.ready) $("k-input").focus();
    refreshStatus().catch(() => {});
  }

  // ------------------------------------------------------------ olaylar
  document.addEventListener("click", (event) => {
    const target = event.target.closest("button, [data-open], [data-tab]");
    if (!target) return;
    const d = target.dataset;
    if (d.close) {
      event.stopPropagation();
      closeTab(d.close === DRAFT ? DRAFT : Number(d.close));
    } else if (d.rename) {
      event.stopPropagation();
      startRename(Number(d.rename));
    } else if (d.delete) {
      event.stopPropagation();
      removeChat(Number(d.delete));
    } else if (d.open) {
      activate(Number(d.open));
    } else if (d.tab) {
      activate(d.tab === DRAFT ? DRAFT : Number(d.tab));
    } else if (d.suggest) {
      send(SUGGESTIONS[Number(d.suggest)][1]);
    } else if (d.copy) {
      copyMessage(d.copy);
    } else if (d.fb) {
      feedback(d.fb, Number(d.value));
    } else if (d.openSettings) {
      openSettings();
    } else if (d.hideBanner) {
      showBanner("");
    }
  });

  $("as-new").addEventListener("click", newChat);
  $("as-tab-new").addEventListener("click", newChat);
  $("as-settings").addEventListener("click", openSettings);
  $("as-side-toggle").addEventListener("click", () => $("as-shell").classList.toggle("side-open"));
  $("as-q").addEventListener("input", renderList);
  $("as-stop").addEventListener("click", stop);
  $("k-save").addEventListener("click", saveKey);
  $("k-delete").addEventListener("click", deleteKey);
  $("k-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      saveKey();
    }
  });
  $("as-form").addEventListener("submit", (event) => {
    event.preventDefault();
    send($("as-input").value);
  });
  $("as-input").addEventListener("input", autosize);
  $("as-model").addEventListener("change", () => {
    try {
      localStorage.setItem(MODEL_KEY, $("as-model").value);
    } catch (_) { /* yok say */ }
  });
  $("as-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      send($("as-input").value);
    }
  });

  // ------------------------------------------------------------ başlangıç
  async function init() {
    const [status, list] = await Promise.all([
      api("/admin/api/asistan/durum"),
      api("/admin/api/asistan/sohbetler"),
    ]);
    state.list = list.sohbetler;
    const known = new Set(state.list.map((s) => s.id));
    const saved = loadTabs();
    if (saved) {
      state.tabs = saved.tabs.filter((id) => id === DRAFT || known.has(id));
      if (!state.tabs.length) state.tabs = [DRAFT];
      state.active = state.tabs.includes(saved.active) ? saved.active : state.tabs[0];
    }
    applyStatus(status);
    renderList();
    await activate(state.active);
  }

  init().catch((err) => showBanner("Asistan yüklenemedi: " + err.message));
})();
