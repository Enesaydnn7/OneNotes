/* OneNotes Yönetim Merkezi: hastaneler, doktor hesapları, etkinlik.
   Aynı ekran iki kipte çalışır: "admin" (biz, /admin/yonetim) ve "hospital"
   (hastane yöneticisi, /hastane — yalnız kendi doktorları). */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const state = {hospitals: [], doctors: [], managers: [], today: "", creds: []};
  const ADMIN = document.body.dataset.mode !== "hospital";
  const API = ADMIN ? "/admin/api/yonetim" : "/hastane/api";
  const LOGIN = ADMIN ? "/admin/login" : "/hastane/login";

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => (
      {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]
    ));
  }

  function toast(text, bad = false) {
    const el = $("#toast");
    el.textContent = text;
    el.classList.toggle("bad", bad);
    el.classList.remove("hidden");
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.add("hidden"), bad ? 6000 : 3000);
  }

  async function api(path, options = {}) {
    const init = {
      method: options.method || "GET",
      credentials: "same-origin",
      headers: {"Accept": "application/json", "X-OneNotes-Console": "1"},
    };
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    const response = await fetch(path, init);
    if (response.status === 401) {
      location.href = LOGIN;
      throw new Error("Oturum sona erdi");
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || `İşlem başarısız (${response.status})`);
    return payload;
  }

  const ACTION_LABELS = {
    "hospital.create": "Hastane açıldı", "hospital.update": "Hastane güncellendi",
    "doctor.create": "Doktor hesabı açıldı", "doctor.reset_password": "Doktor şifresi sıfırlandı",
    "doctor.enable": "Doktor hesabı açıldı (yeniden)", "doctor.disable": "Doktor hesabı kapatıldı",
    "doctor.update": "Doktor bilgisi güncellendi", "doctor.unbind_comed": "COMED kimliği sıfırlandı",
    "manager.create": "Hastane yöneticisi açıldı", "manager.reset_password": "Yönetici şifresi sıfırlandı",
    "manager.enable": "Yönetici hesabı açıldı", "manager.disable": "Yönetici hesabı kapatıldı",
    "doctor.ldap_join": "Kurumsal girişle hesap istendi", "doctor.approve": "Doktor hesabı onaylandı",
    "doctor.reject": "Hesap isteği reddedildi", "doctor.sso_join": "Kurum hesabıyla hesap istendi",
  };

  function fmtDate(value) {
    if (!value) return "—";
    return String(value).replace("T", " ").slice(0, 16);
  }

  function licenseBadge(h) {
    if (!h.active) return '<span class="c-badge off">Kapalı</span>';
    if (h.license_until && h.license_until < state.today) return '<span class="c-badge bad">Lisans bitti</span>';
    if (h.license_until) {
      const days = Math.round((new Date(h.license_until) - new Date(state.today)) / 86400000);
      if (days <= 14) return `<span class="c-badge warn">${days} gün kaldı</span>`;
    }
    return '<span class="c-badge ok">Açık</span>';
  }

  function meter(used, limit) {
    if (!limit) return `<div class="c-meter">${used} <span class="c-sub">/ sınırsız</span></div>`;
    const pct = Math.min(100, Math.round((used / limit) * 100));
    return `<div class="c-meter">${used} <span class="c-sub">/ ${limit}</span>
      <div class="c-meter-bar"><span class="${pct >= 100 ? "full" : ""}" style="width:${pct}%"></span></div></div>`;
  }

  // ------------------------------------------------------------ çizim
  function renderSummary(summary) {
    const outOf = (used, limit) => (limit ? `${used} / ${limit}` : String(used));
    if ($("#s-hospitals")) $("#s-hospitals").textContent = summary.hospitals;
    $("#s-doctors").textContent = ADMIN ? summary.doctors : outOf(summary.doctors, summary.seat_limit);
    $("#s-analyses").textContent = ADMIN ? summary.month_analyses
      : outOf(summary.month_analyses, summary.monthly_quota);
    $("#s-transfers").textContent = summary.month_transfers;
    if ($("#s-license")) $("#s-license").textContent = summary.license_until || "süresiz";
    if ($("#d-seats")) {
      const left = summary.seat_limit ? Math.max(0, summary.seat_limit - summary.doctors) : null;
      $("#d-seats").textContent = left === null
        ? "Doktor hesaplarınızı buradan açın; giriş bilgilerini doktorlarınıza siz iletin."
        : `${left} boş doktor koltuğunuz var. Ek koltuk, lisans ve görüşme hakkı için OneNotes ile görüşün.`;
      // Hastane yöneticisi (bilgi işlem) Microsoft onay bağlantısını kendi panelinde görür.
      const own = state.hospitals[0];
      if (!ADMIN && own?.login_mode === "microsoft" && own.sso_consent_url) {
        const note = document.createElement("span");
        note.innerHTML = ` Kurum hesabıyla giriş için Microsoft yöneticiniz bu bağlantıyı bir kez açıp onaylamalı: <a href="${esc(own.sso_consent_url)}" target="_blank" rel="noopener">Microsoft yönetici onayı</a>.`;
        $("#d-seats").appendChild(note);
      }
    }
  }

  function renderHospitals() {
    if (!$("#h-body")) return;
    const q = $("#h-q").value.trim().toLocaleLowerCase("tr-TR");
    const rows = state.hospitals.filter((h) => !q || h.name.toLocaleLowerCase("tr-TR").includes(q));
    $("#h-body").innerHTML = rows.length ? rows.map((h) => `
      <tr class="${h.active ? "" : "off"}">
        <td><div class="c-name">${esc(h.name)}${h.login_mode === "ldap" ? ' <span class="c-badge ok">Kurumsal giriş (LDAP)</span>'
          : h.login_mode === "microsoft" ? ' <span class="c-badge ok">Kurum hesabı (Microsoft)</span>' : ""}</div><div class="c-sub">${esc(h.comed_web_base || "COMED adresi girilmedi")}</div></td>
        <td>${meter(h.active_doctor_count, h.seat_limit)}</td>
        <td>${meter(h.month_analyses, h.monthly_quota)}</td>
        <td>${h.month_transfers}</td>
        <td>${h.license_until ? esc(h.license_until) : '<span class="c-sub">süresiz</span>'}</td>
        <td>${licenseBadge(h)}</td>
        <td><div class="c-row-act">
          <button class="mini-btn" data-act="h-edit" data-id="${h.id}"><i class="bi bi-pencil"></i> Düzenle</button>
          <button class="mini-btn" data-act="h-doctors" data-id="${h.id}"><i class="bi bi-people"></i> Doktorlar</button>
          <button class="mini-btn ${h.active ? "danger" : ""}" data-act="h-toggle" data-id="${h.id}">${h.active ? "Erişimi kapat" : "Erişimi aç"}</button>
        </div></td>
      </tr>`).join("") : '<tr><td colspan="7" class="c-empty">Henüz hastane yok. "Yeni hastane" ile başlayın.</td></tr>';
  }

  function renderDoctors() {
    const hid = $("#d-hospital").value;
    const q = $("#d-q").value.trim().toLocaleLowerCase("tr-TR");
    const rows = state.doctors.filter((d) => (!hid || String(d.hospital_id) === hid)
      && (!q || `${d.display_name} ${d.username}`.toLocaleLowerCase("tr-TR").includes(q)));
    $("#d-body").innerHTML = rows.length ? rows.map((d) => {
      const status = d.pending ? '<span class="c-badge warn">Onay bekliyor</span>'
        : !d.active ? '<span class="c-badge off">Kapalı</span>'
        : !d.hospital_active ? '<span class="c-badge warn">Hastane kapalı</span>'
        : '<span class="c-badge ok">Açık</span>';
      const ldap = d.login_mode === "ldap" || d.login_mode === "microsoft";
      const actions = d.pending ? `
          <button class="mini-btn primary" data-act="d-toggle" data-user="${esc(d.username)}"><i class="bi bi-check2"></i> Onayla</button>
          <button class="mini-btn danger" data-act="d-reject" data-user="${esc(d.username)}">Reddet</button>` : `
          ${ldap ? "" : `<button class="mini-btn" data-act="d-reset" data-user="${esc(d.username)}"><i class="bi bi-key"></i> Şifre sıfırla</button>`}
          ${ADMIN && (d.comed_user_id || d.comed_personnel_id) ? `<button class="mini-btn" data-act="d-unbind" data-user="${esc(d.username)}" title="Doktorun COMED kimliğini sıfırla">COMED'i sıfırla</button>` : ""}
          <button class="mini-btn ${d.active ? "danger" : ""}" data-act="d-toggle" data-user="${esc(d.username)}">${d.active ? "Kapat" : "Aç"}</button>`;
      return `
      <tr class="${d.active ? "" : "off"}">
        <td><div class="c-name">${esc(d.display_name)}</div></td>
        <td><span class="c-mono">${esc(d.username)}</span>${ldap ? '<div class="c-sub">kurumsal giriş</div>' : ""}</td>
        <td class="col-hospital">${esc(d.hospital_name || "—")}</td>
        <td>${fmtDate(d.last_login_at)}${d.last_login_client ? `<div class="c-sub">${esc(d.last_login_client)}</div>` : ""}</td>
        <td>${d.month_analyses} görüşme<div class="c-sub">${d.month_transfers} aktarım</div></td>
        <td>${d.comed_personnel_id ? `<span class="c-mono" title="COMED'de oturum açan personel">#${esc(d.comed_personnel_id)}</span>` : d.comed_user_id ? `<span class="c-mono">#${esc(d.comed_user_id)}</span>` : '<span class="c-sub">ilk girişte öğrenilir</span>'}</td>
        <td>${status}</td>
        <td><div class="c-row-act">${actions}
        </div></td>
      </tr>`;
    }).join("") : '<tr><td colspan="8" class="c-empty">Bu filtrede doktor yok.</td></tr>';
  }

  function renderHospitalSelects() {
    const options = state.hospitals.map((h) => `<option value="${h.id}">${esc(h.name)}${h.active ? "" : " (kapalı)"}</option>`).join("");
    for (const id of ["#d-hospital", "#a-hospital", "#m-hospital"].filter((sel) => $(sel))) {
      const select = $(id);
      const current = select.value;
      select.innerHTML = '<option value="">Tüm hastaneler</option>' + options;
      select.value = current;
    }
    for (const select of $$(".c-hospital-select")) {
      const current = select.value;
      select.innerHTML = options;
      if (current) select.value = current;
    }
  }

  async function load() {
    try {
      const data = await api(`${API}/overview`);
      state.hospitals = data.hospitals;
      state.doctors = data.doctors;
      state.managers = data.managers || [];
      state.ssoReady = data.sso_ready;
      state.today = data.today;
      renderSummary(data.summary);
      // Açık bir form varken seçimleri silmemek için yalnız tablolar çizilir.
      renderHospitalSelects();
      renderHospitals();
      renderDoctors();
      renderManagers();
      $("#c-updated").textContent = `Son güncelleme ${new Date().toLocaleTimeString("tr-TR")}`;
    } catch (error) {
      toast(error.message, true);
    }
  }

  async function loadActivity() {
    const params = new URLSearchParams({limit: "300"});
    if ($("#a-hospital").value) params.set("hospital_id", $("#a-hospital").value);
    if ($("#a-kind").value) params.set("kind", $("#a-kind").value);
    try {
      const data = await api(`${API}/activity?${params}`);
      const names = Object.fromEntries(state.hospitals.map((h) => [h.id, h.name]));
      $("#a-body").innerHTML = data.items.length ? data.items.map((item) => {
        let detail = item.detail || "";
        try {
          const parsed = JSON.parse(detail);
          detail = Object.entries(parsed).map(([k, v]) => (k === "action" ? (ACTION_LABELS[v] || v)
            : `${k}: ${Array.isArray(v) ? v.join(", ") : v}`)).join(" · ");
        } catch (_) { /* düz metin */ }
        return `<tr>
          <td>${fmtDate(item.at)}</td>
          <td class="c-mono">${esc(item.actor)}</td>
          <td class="col-hospital">${esc(names[item.hospital_id] || "—")}</td>
          <td>${esc(item.kind_label)}${item.target ? `<div class="c-sub">${esc(item.target)}</div>` : ""}</td>
          <td class="c-sub">${esc(detail)}</td>
        </tr>`;
      }).join("") : '<tr><td colspan="5" class="c-empty">Kayıt yok.</td></tr>';
    } catch (error) {
      toast(error.message, true);
    }
  }

  // ------------------------------------------------------------ şifre penceresi
  function showCreds(items) {
    state.creds = items;
    $("#cred-list").innerHTML = items.map((c) => `
      <div class="c-cred">
        <div class="c-name">${esc(c.display_name || c.username)}${c.hospital ? ` <span class="c-sub">· ${esc(c.hospital)}</span>` : ""}</div>
        <div>Kullanıcı adı: <code>${esc(c.username)}</code></div>
        <div>${c.password ? `Şifre: <code>${esc(c.password)}</code>` : "Şifre: hastanedeki kendi şifresi (kurumsal giriş)"}</div>
      </div>`).join("");
    $("#cred-csv").classList.toggle("hidden", items.length < 2);
    $("#cred-modal").classList.remove("hidden");
  }

  function credText() {
    return state.creds.map((c) => `${c.display_name || ""}\t${c.username}\t${c.password || "kurumsal giriş"}`).join("\n");
  }

  $("#cred-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(credText());
      toast("Kopyalandı");
    } catch (_) {
      toast("Kopyalanamadı; elle seçip kopyalayın", true);
    }
  });

  $("#cred-csv").addEventListener("click", () => {
    const quote = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [["Ad soyad", "Hastane", "Kullanıcı adı", "Şifre"].map(quote).join(";")]
      .concat(state.creds.map((c) => [c.display_name, c.hospital, c.username, c.password || "kurumsal giriş"].map(quote).join(";")));
    const blob = new Blob(["﻿" + lines.join("\r\n")], {type: "text/csv;charset=utf-8"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `onenotes-hesaplar-${state.today}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  });

  $("#cred-close").addEventListener("click", () => {
    state.creds = [];
    $("#cred-list").innerHTML = "";
    $("#cred-modal").classList.add("hidden");
  });

  // ------------------------------------------------------------ sekmeler
  for (const tab of $$(".c-tab")) {
    tab.addEventListener("click", () => {
      for (const other of $$(".c-tab")) other.classList.toggle("active", other === tab);
      for (const pane of $$(".c-pane")) pane.classList.toggle("hidden", pane.id !== `pane-${tab.dataset.tab}`);
      if (tab.dataset.tab === "activity") loadActivity();
      if (tab.dataset.tab === "reports") loadReports();
    });
  }

  // ------------------------------------------------------------ görüşmeler ve verimlilik (hastane kipi)
  const reports = {items: [], doctors: [], open: null, tab: "doktor", cache: {}};
  // [etiket, renk, simge]; bilinmeyen durum ham adıyla değil "Aktarılmadı" gibi görünmesin diye ayrı ele alınır
  const COMED_LABELS = {
    ready_for_review: ["COMED'e aktarıldı", "ok", "check-circle-fill"],
    completed: ["COMED'e aktarıldı", "ok", "check-circle-fill"],
    queued: ["Aktarılıyor", "info", "arrow-repeat"], filling: ["Aktarılıyor", "info", "arrow-repeat"],
    pending: ["Aktarılıyor", "info", "arrow-repeat"],
    failed: ["Aktarım başarısız", "bad", "exclamation-triangle-fill"],
    removed: ["Karttan silindi", "off", "x-circle"], cancelled: ["İptal edildi", "off", "x-circle"],
  };
  const RISK_TONE = {"yüksek": "bad", "orta": "warn", "düşük": "ok"};
  const SCORE_PARTS = [["empati", "Empati"], ["netlik", "Netlik"], ["dinleme", "Dinleme"], ["verimlilik", "Verimlilik"]];
  const tone = (value) => value < 50 ? "low" : value < 75 ? "mid" : "high";
  const initials = (name) => String(name || "?").replace(/^(dr|doç|prof|uzm)\.?\s+/i, "")
    .split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toLocaleUpperCase("tr-TR");

  function scoreRing(value, label = "") {
    if (value == null) return `<div class="s-ring none"><b>—</b>${label ? `<small>${label}</small>` : ""}</div>`;
    return `<div class="s-ring ${tone(value)}" style="--v:${Math.max(0, Math.min(100, value))}">
      <b>${value}</b>${label ? `<small>${label}</small>` : ""}</div>`;
  }

  function scoreBar(value, label) {
    const width = value == null ? 0 : Math.max(0, Math.min(100, value));
    return `<div class="s-bar"><span class="s-bar-lbl">${label}</span>
      <span class="s-bar-track"><span class="${value == null ? "" : tone(value)}" style="width:${width}%"></span></span>
      <span class="s-bar-val">${value == null ? "—" : value}</span></div>`;
  }

  function comedChip(status) {
    const [label, color, icon] = COMED_LABELS[status] || ["Aktarılmadı", "off", "dash-circle"];
    return `<span class="r-chip ${color}"><i class="bi bi-${icon}"></i> ${label}</span>`;
  }

  function doctorCard(d) {
    const s = d.scores || {};
    return `<article class="perf-card">
      <header class="perf-head">
        <span class="r-avatar">${esc(initials(d.doctor))}</span>
        <div class="perf-who"><div class="c-name">${esc(d.doctor)}</div><div class="c-sub">${esc(d.username)}</div></div>
        ${scoreRing(s.genel, "genel")}
      </header>
      <div class="perf-stats">
        <div><b>${d.count}</b><span>Toplam görüşme</span></div>
        <div><b>${d.month}</b><span>Bu ay</span></div>
        <div><b>${d.transfers}</b><span>COMED aktarımı</span></div>
      </div>
      <div class="perf-bars">${SCORE_PARTS.map(([key, label]) => scoreBar(s[key], label)).join("")}</div>
      <footer class="perf-foot ${d.flags ? "warn" : ""}">${d.flags
        ? `<i class="bi bi-exclamation-circle-fill"></i> ${d.flags} görüşme dikkat istiyor`
        : '<i class="bi bi-check2-circle"></i> Dikkat gerektiren görüşme yok'}</footer>
    </article>`;
  }

  async function loadReports() {
    if (ADMIN || !$("#pane-reports")) return;
    try {
      const data = await api(`${API}/records`);
      reports.items = data.items || [];
      reports.doctors = data.doctors || [];
    } catch (error) {
      toast(error.message, true);
      return;
    }
    const select = $("#r-doctor");
    const chosen = select.value;
    select.innerHTML = '<option value="">Tüm doktorlar</option>' + reports.doctors
      .map((d) => `<option value="${esc(d.username)}">${esc(d.doctor)}</option>`).join("");
    select.value = chosen;
    $("#r-doctors").innerHTML = reports.doctors.length ? reports.doctors.map(doctorCard).join("")
      : '<div class="r-empty"><i class="bi bi-people"></i> Henüz görüşme yapan doktor yok.</div>';
    renderReports();
  }

  function visitRow(r) {
    const [day, time] = fmtDate(r.olusturma).split(" ");
    const risk = r.risk && !["yok", ""].includes(r.risk)
      ? `<span class="r-chip ${RISK_TONE[r.risk] || "warn"}"><i class="bi bi-activity"></i> Risk: ${esc(r.risk)}</span>` : "";
    const open = reports.open === r.id;
    return `<article class="visit ${open ? "open" : ""}">
      <button class="visit-main" data-act="r-open" data-rid="${r.id}" aria-expanded="${open}">
        <span class="visit-date"><b>${esc(day || "—")}</b><small>${esc(time || "")}</small></span>
        <span class="visit-doc"><span class="r-avatar sm">${esc(initials(r.doctor))}</span>${esc(r.doctor)}</span>
        <span class="visit-sum"><span class="visit-text">${esc(r.ozet || "Özet yok")}</span>
          <span class="visit-chips">${risk}${comedChip(r.comed_status)}${r.ses_var
            ? '<span class="r-chip plain"><i class="bi bi-volume-up"></i> Ses kaydı</span>' : ""}</span></span>
        <span class="visit-score">${scoreRing(r.score)}</span>
        <span class="visit-go">${open ? "Kapat" : "Raporu aç"} <i class="bi bi-chevron-${open ? "up" : "down"}"></i></span>
      </button>
      ${open ? `<div id="r-det-${r.id}" class="r-det"></div>` : ""}
    </article>`;
  }

  function renderReports() {
    const who = $("#r-doctor").value;
    const q = $("#r-q").value.trim().toLocaleLowerCase("tr-TR");
    const rows = reports.items.filter((r) => (!who || r.username === who)
      && (!q || `${r.ozet} ${r.doctor}`.toLocaleLowerCase("tr-TR").includes(q)));
    $("#r-count").textContent = reports.items.length ? rows.length : "";
    $("#r-body").innerHTML = rows.length ? rows.map(visitRow).join("")
      : `<div class="r-empty"><i class="bi bi-inbox"></i> ${reports.items.length
        ? "Bu filtrede görüşme yok." : "Henüz görüşme yok."}</div>`;
    if (reports.open) drawReport(reports.open, reports.tab);
  }

  async function openReport(id) {
    reports.open = reports.open === id ? null : id;
    reports.tab = "doktor";
    renderReports();
    if (!reports.open || reports.cache[id]) return;
    try {
      reports.cache[id] = await api(`${API}/records/${id}`);
    } catch (error) {
      reports.cache[id] = {error: error.message};
    }
    if (reports.open === id) drawReport(id, "doktor");
  }

  function drawReport(id, tab) {
    const box = $(`#r-det-${id}`);
    if (!box) return;
    const k = reports.cache[id];
    if (!k) { box.innerHTML = '<div class="det-loading">Yükleniyor…</div>'; return; }
    if (k.error) { box.innerHTML = `<div class="det-loading">${esc(k.error)}</div>`; return; }
    reports.tab = tab;
    const tabs = [["doktor", "AI epikriz", "file-medical"], ["yonetim", "Yönetici raporu", "shield-check"],
      ["hasta", "Hasta özeti", "person-heart"], ["transkript", "Görüşme metni", "chat-left-text"]];
    const keepAudio = box.querySelector("audio");
    box.innerHTML = `
      ${k.ses_var ? '<div class="det-audio"><span class="da-lbl"><i class="bi bi-volume-up"></i> Görüşme ses kaydı</span><span class="r-audio"></span></div>' : ""}
      <div class="det-tabs">${tabs.map(([key, label, icon]) => `<button class="det-tab ${key === tab ? "active" : ""}"
        data-act="r-tab" data-rid="${id}" data-tab-name="${key}"><i class="bi bi-${icon}"></i> ${label}</button>`).join("")}</div>
      <div class="det-body">${bodyHTML(k, tab)}</div>`;
    const slot = box.querySelector(".r-audio");
    if (!slot) return;
    if (keepAudio) {
      slot.replaceWith(keepAudio);
      return;
    }
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.preload = "metadata";
    audio.src = `${API}/records/${id}/audio`;
    slot.replaceWith(audio);
    prepareAudioTimeline(audio);
  }

  if (!ADMIN && $("#pane-reports")) {
    $("#r-q").addEventListener("input", renderReports);
    $("#r-doctor").addEventListener("change", renderReports);
    $("#pane-reports").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-act]");
      if (!button) return;
      if (button.dataset.act === "r-open") openReport(Number(button.dataset.rid));
      if (button.dataset.act === "r-tab") drawReport(Number(button.dataset.rid), button.dataset.tabName);
    });
  }


  function openTab(name) {
    $(`.c-tab[data-tab="${name}"]`).click();
  }

  // ------------------------------------------------------------ hastane formu (yalnız bizim kip)
  const hForm = $("#h-form");
  if (hForm) {

  function openHospitalForm(h = null) {
    hForm.reset();
    $("#h-form-title").textContent = h ? `${h.name} — düzenle` : "Yeni hastane";
    hForm.elements.id.value = h ? h.id : "";
    if (h) {
      for (const key of ["name", "comed_web_base", "comed_api_base", "seat_limit", "monthly_quota", "notes",
        "ldap_url", "ldap_user_format", "ldap_base_dn", "ldap_group", "ldap_ca_pem", "sso_domain"]) {
        hForm.elements[key].value = h[key] ?? "";
      }
      hForm.elements.license_until.value = h.license_until || "";
      hForm.elements.active.checked = Boolean(h.active);
      hForm.elements.login_mode.value = h.login_mode || "password";
      hForm.elements.ldap_auto_join.checked = Boolean(h.ldap_auto_join);
      hForm.elements.sso_auto_join.checked = Boolean(h.ldap_auto_join);
    }
    $("#h-sso-link").value = (h && h.sso_consent_url) || "";
    syncLdapFields();
    $("#h-ldap-result").textContent = "Önce kaydedin; deneme kimseyle giriş yapmaz, yalnız şifreli bağlantıyı ve sertifikayı sınar.";
    $("#h-ldap-result").className = "c-sub";
    hForm.classList.remove("hidden");
    hForm.elements.name.focus();
  }

  function syncLdapFields() {
    const mode = hForm.elements.login_mode.value;
    $("#h-ldap").classList.toggle("hidden", mode !== "ldap");
    $("#h-sso").classList.toggle("hidden", mode !== "microsoft");
    $("#h-ldap-test").disabled = !hForm.elements.id.value;
    $("#h-sso-consent").classList.toggle("hidden", !$("#h-sso-link").value);
    $("#h-sso-off").classList.toggle("hidden", state.ssoReady !== false);
  }
  $("#h-sso-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("#h-sso-link").value);
      toast("Onay bağlantısı kopyalandı");
    } catch (_) {
      $("#h-sso-link").select();
      toast("Kopyalanamadı; bağlantıyı seçip elle kopyalayın", true);
    }
  });
  hForm.elements.login_mode.addEventListener("change", syncLdapFields);
  $("#h-ldap-test").addEventListener("click", async () => {
    const out = $("#h-ldap-result");
    out.className = "c-sub";
    out.textContent = "Deneniyor…";
    try {
      const result = await api(`${API}/hospitals/${hForm.elements.id.value}/ldap-test`, {method: "POST", body: {}});
      out.className = result.ok ? "ok" : "bad";
      out.textContent = result.ok ? `Bağlantı tamam — ${result.message}` : `Bağlanılamadı — ${result.message}`;
    } catch (error) {
      out.className = "bad";
      out.textContent = error.message;
    }
  });

  $("#h-new").addEventListener("click", () => openHospitalForm());
  $("#h-cancel").addEventListener("click", () => hForm.classList.add("hidden"));

  hForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const f = hForm.elements;
    const body = {
      name: f.name.value, comed_web_base: f.comed_web_base.value, comed_api_base: f.comed_api_base.value,
      seat_limit: Number(f.seat_limit.value || 0), monthly_quota: Number(f.monthly_quota.value || 0),
      license_until: f.license_until.value || null, notes: f.notes.value, active: f.active.checked,
      login_mode: f.login_mode.value, ldap_url: f.ldap_url.value, ldap_user_format: f.ldap_user_format.value,
      ldap_base_dn: f.ldap_base_dn.value, ldap_group: f.ldap_group.value, ldap_ca_pem: f.ldap_ca_pem.value,
      // "Onay bekleyen hesap" iki kurum girişi için de aynı ayar.
      ldap_auto_join: f.login_mode.value === "microsoft" ? f.sso_auto_join.checked : f.ldap_auto_join.checked,
      sso_domain: f.sso_domain.value,
    };
    try {
      if (f.id.value) {
        await api(`${API}/hospitals/${f.id.value}`, {method: "PUT", body});
        toast("Hastane güncellendi");
      } else {
        await api(`${API}/hospitals`, {method: "POST", body});
        toast("Hastane eklendi");
      }
      hForm.classList.add("hidden");
      await load();
    } catch (error) {
      toast(error.message, true);
    }
  });

  $("#h-q").addEventListener("input", renderHospitals);

  $("#h-body").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const h = state.hospitals.find((item) => String(item.id) === button.dataset.id);
    if (!h) return;
    if (button.dataset.act === "h-edit") openHospitalForm(h);
    if (button.dataset.act === "h-doctors") {
      $("#d-hospital").value = String(h.id);
      openTab("doctors");
      renderDoctors();
    }
    if (button.dataset.act === "h-toggle") {
      const verb = h.active ? "kapatılsın" : "açılsın";
      if (!confirm(`${h.name} için OneNotes erişimi ${verb} mı?${h.active ? " Bütün doktorlarının oturumu düşer." : ""}`)) return;
      try {
        await api(`${API}/hospitals/${h.id}`, {method: "PUT", body: {...h, active: !h.active}});
        await load();
      } catch (error) {
        toast(error.message, true);
      }
    }
  });
  }

  // ------------------------------------------------------------ doktor formları
  function openForm(id, filter = "#d-hospital") {
    for (const other of ["#d-form", "#d-bulk", "#m-form"].filter((sel) => $(sel))) $(other).classList.add("hidden");
    const form = $(id);
    form.reset();
    renderHospitalSelects();
    if ($(filter)?.value) form.elements.hospital_id.value = $(filter).value;
    syncLoginLabels(form);
    form.classList.remove("hidden");
  }

  /* Kurumsal girişli hastanede şifre üretilmez; kullanıcı adı dizindeki addır. */
  function syncLoginLabels(form) {
    const hospital = state.hospitals.find((h) => String(h.id) === String(form.elements.hospital_id?.value));
    const mode = hospital?.login_mode || "password";
    const ldap = mode === "ldap" || mode === "microsoft";
    for (const el of $$("[data-ldap-label]", form)) {
      if (el.dataset.plainLabel === undefined) el.dataset.plainLabel = el.innerHTML;
      el.innerHTML = mode === "microsoft" ? (el.dataset.msLabel || el.dataset.ldapLabel)
        : ldap ? el.dataset.ldapLabel : el.dataset.plainLabel;
    }
    if (form.elements.username) form.elements.username.placeholder = mode === "microsoft" ? "ayse.yilmaz@hastane.com" : "ayse.yilmaz";
    for (const el of $$("[data-ldap-only]", form)) el.classList.toggle("hidden", !ldap);
    if (form.elements.username) form.elements.username.required = ldap;
  }
  for (const id of ["#d-form", "#d-bulk"]) {
    $(id).elements.hospital_id.addEventListener("change", () => syncLoginLabels($(id)));
  }

  $("#d-new-open").addEventListener("click", () => {
    if (!state.hospitals.length) return toast("Önce bir hastane ekleyin", true);
    openForm("#d-form");
  });
  $("#d-bulk-open").addEventListener("click", () => {
    if (!state.hospitals.length) return toast("Önce bir hastane ekleyin", true);
    openForm("#d-bulk");
  });
  for (const button of $$("[data-close]")) {
    button.addEventListener("click", () => $(`#${button.dataset.close}`).classList.add("hidden"));
  }

  $("#d-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const f = event.target.elements;
    try {
      const created = await api(`${API}/doctors`, {method: "POST", body: {
        hospital_id: Number(f.hospital_id.value), display_name: f.display_name.value,
        username: f.username.value.trim() || null,
      }});
      event.target.classList.add("hidden");
      showCreds([created]);
      await load();
    } catch (error) {
      toast(error.message, true);
    }
  });

  $("#d-bulk").addEventListener("submit", async (event) => {
    event.preventDefault();
    const f = event.target.elements;
    try {
      const result = await api(`${API}/doctors/bulk`, {method: "POST", body: {
        hospital_id: Number(f.hospital_id.value), names: f.names.value,
      }});
      event.target.classList.add("hidden");
      showCreds(result.items);
      await load();
    } catch (error) {
      toast(error.message, true);
    }
  });

  $("#d-hospital").addEventListener("change", renderDoctors);
  $("#d-q").addEventListener("input", renderDoctors);

  $("#d-body").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const d = state.doctors.find((item) => item.username === button.dataset.user);
    if (!d) return;
    const path = `${API}/doctors/${encodeURIComponent(d.username)}`;
    try {
      if (button.dataset.act === "d-reset") {
        if (!confirm(`${d.display_name} için yeni şifre üretilsin mi? Eski şifre ve açık oturumları geçersiz olur.`)) return;
        const result = await api(`${path}/reset-password`, {method: "POST", body: {}});
        showCreds([{...result, display_name: d.display_name, hospital: d.hospital_name}]);
      }
      if (button.dataset.act === "d-toggle") {
        if (d.active && !confirm(`${d.display_name} hesabı kapatılsın mı? Panel, eklenti ve mobil oturumları hemen düşer.`)) return;
        await api(`${path}/active`, {method: "POST", body: {active: !d.active}});
        toast(d.pending ? "Hesap onaylandı" : d.active ? "Hesap kapatıldı" : "Hesap açıldı");
      }
      if (button.dataset.act === "d-reject") {
        if (!confirm(`${d.display_name} hesap isteği reddedilsin mi? Hesap kapalı kalır.`)) return;
        await api(`${path}/active`, {method: "POST", body: {active: false}});
        toast("İstek reddedildi");
      }
      if (button.dataset.act === "d-unbind") {
        if (!confirm("Doktorun COMED kimliği sıfırlansın mı? Bir sonraki aktarımda yeniden öğrenilir.")) return;
        await api(`${path}/unbind-comed`, {method: "POST", body: {}});
        toast("COMED kimliği sıfırlandı");
      }
      await load();
    } catch (error) {
      toast(error.message, true);
    }
  });

  // ------------------------------------------------------------ hastane yöneticileri (yalnız bizim kip)
  function renderManagers() {
    if (!$("#m-body")) return;
    const hid = $("#m-hospital").value;
    const rows = state.managers.filter((m) => !hid || String(m.hospital_id) === hid);
    $("#m-body").innerHTML = rows.length ? rows.map((m) => `
      <tr class="${m.active ? "" : "off"}">
        <td><div class="c-name">${esc(m.display_name)}</div></td>
        <td class="c-mono">${esc(m.username)}</td>
        <td>${esc(m.hospital_name)}</td>
        <td>${fmtDate(m.last_login_at)}</td>
        <td>${m.active ? '<span class="c-badge ok">Açık</span>' : '<span class="c-badge off">Kapalı</span>'}</td>
        <td><div class="c-row-act">
          <button class="mini-btn" data-act="m-reset" data-user="${esc(m.username)}"><i class="bi bi-key"></i> Şifre sıfırla</button>
          <button class="mini-btn ${m.active ? "danger" : ""}" data-act="m-toggle" data-user="${esc(m.username)}">${m.active ? "Kapat" : "Aç"}</button>
        </div></td>
      </tr>`).join("") : '<tr><td colspan="6" class="c-empty">Hastane yöneticisi yok. "Yönetici ekle" ile açın.</td></tr>';
  }

  if ($("#m-form")) {
    $("#m-hospital").addEventListener("change", renderManagers);
    $("#m-new-open").addEventListener("click", () => {
      if (!state.hospitals.length) return toast("Önce bir hastane ekleyin", true);
      openForm("#m-form", "#m-hospital");
    });
    $("#m-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const f = event.target.elements;
      try {
        const created = await api(`${API}/hospitals/${Number(f.hospital_id.value)}/managers`, {method: "POST", body: {
          display_name: f.display_name.value, username: f.username.value.trim() || null,
        }});
        event.target.classList.add("hidden");
        showCreds([created]);
        await load();
      } catch (error) {
        toast(error.message, true);
      }
    });
    $("#m-body").addEventListener("click", async (event) => {
      const button = event.target.closest("button[data-act]");
      if (!button) return;
      const m = state.managers.find((item) => item.username === button.dataset.user);
      if (!m) return;
      const path = `${API}/managers/${encodeURIComponent(m.username)}`;
      try {
        if (button.dataset.act === "m-reset") {
          if (!confirm(`${m.display_name} için yeni şifre üretilsin mi? Eski şifre ve açık oturumu geçersiz olur.`)) return;
          const result = await api(`${path}/reset-password`, {method: "POST", body: {}});
          showCreds([{...result, display_name: m.display_name, hospital: m.hospital_name}]);
        }
        if (button.dataset.act === "m-toggle") {
          if (m.active && !confirm(`${m.display_name} hesabı kapatılsın mı? Hastane paneli oturumu hemen düşer.`)) return;
          await api(`${path}/active`, {method: "POST", body: {active: !m.active}});
          toast(m.active ? "Hesap kapatıldı" : "Hesap açıldı");
        }
        await load();
      } catch (error) {
        toast(error.message, true);
      }
    });
  }

  $("#a-refresh").addEventListener("click", loadActivity);
  $("#a-hospital").addEventListener("change", loadActivity);
  $("#a-kind").addEventListener("change", loadActivity);

  // Kendiliğinden yenileme: görüşme ve aktarımlar sayfa açıkken de görünsün.
  async function refreshAll() {
    await load();
    if (!$("#pane-activity").classList.contains("hidden")) await loadActivity();
    // Açık rapor okunurken liste yenilenip kapanmasın.
    if ($("#pane-reports") && !$("#pane-reports").classList.contains("hidden") && !reports.open) await loadReports();
  }
  $("#c-refresh").addEventListener("click", refreshAll);
  setInterval(() => {
    if (document.visibilityState === "visible") refreshAll();
  }, 20000);

  load();
})();
