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
  // Tek giriş (30 Kasım): oturum düşünce herkes /giris'e döner.
  const LOGIN = "/giris";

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
    "doctor.enable": "Doktor hesabı aktifleştirildi", "doctor.disable": "Doktor hesabı pasifleştirildi",
    "doctor.delete": "Doktor hesabı silindi", "manager.delete": "Yönetici hesabı silindi",
    "doctor.update": "Doktor bilgisi güncellendi", "doctor.unbind_comed": "COMED kimliği sıfırlandı",
    "manager.create": "Hastane yöneticisi açıldı", "manager.reset_password": "Yönetici şifresi sıfırlandı",
    "manager.enable": "Yönetici hesabı aktifleştirildi", "manager.disable": "Yönetici hesabı pasifleştirildi",
    "doctor.ldap_join": "Kurumsal girişle hesap istendi", "doctor.approve": "Doktor hesabı onaylandı",
    "doctor.reject": "Hesap isteği reddedildi", "doctor.sso_join": "Kurum hesabıyla hesap istendi",
  };

  function fmtDate(value) {
    if (!value) return "—";
    return String(value).replace("T", " ").slice(0, 16);
  }

  function licenseBadge(h) {
    if (!h.active) return '<span class="c-badge off">Kapalı</span>';
    if (h.license_from && h.license_from > state.today) return `<span class="c-badge warn">${trDate(h.license_from)} başlar</span>`;
    if (h.license_until && h.license_until < state.today) return '<span class="c-badge bad">Lisans bitti</span>';
    if (h.license_until) {
      const days = Math.round((new Date(h.license_until) - new Date(state.today)) / 86400000);
      if (days <= 14) return `<span class="c-badge warn">${days} gün kaldı</span>`;
    }
    return '<span class="c-badge ok">Açık</span>';
  }

  // "2026-11-24" -> "24.11.2026"
  function trDate(value) {
    return value ? String(value).slice(0, 10).split("-").reverse().join(".") : "";
  }

  function licenseRange(h) {
    if (!h.license_from && !h.license_until) return '<span class="c-sub">süresiz</span>';
    return `${esc(trDate(h.license_from) || "…")} – ${h.license_until ? esc(trDate(h.license_until)) : '<span class="c-sub">süresiz</span>'}`;
  }

  // limit: sayı; unlimited: "Sınırsız" kutucuğu ("0 = sınırsız" kuralı kalktı).
  function meter(used, limit, unlimited) {
    if (unlimited) return `<div class="c-meter">${used} <span class="c-sub">/ sınırsız</span></div>`;
    const pct = limit ? Math.min(100, Math.round((used / limit) * 100)) : 100;
    return `<div class="c-meter">${used} <span class="c-sub">/ ${limit}</span>
      <div class="c-meter-bar"><span class="${pct >= 100 ? "full" : ""}" style="width:${pct}%"></span></div></div>`;
  }

  // ------------------------------------------------------------ çizim
  function renderSummary(summary) {
    const outOf = (used, limit, unlimited) => (unlimited ? String(used) : `${used} / ${limit || 0}`);
    if ($("#s-hospitals")) $("#s-hospitals").textContent = summary.hospitals;
    $("#s-doctors").textContent = ADMIN ? summary.doctors
      : outOf(summary.doctors, summary.seat_limit, summary.seat_unlimited);
    $("#s-analyses").textContent = ADMIN ? summary.month_analyses
      : outOf(summary.month_analyses, summary.monthly_quota, summary.quota_unlimited);
    $("#s-transfers").textContent = summary.month_transfers;
    if ($("#s-license")) {
      $("#s-license").textContent = summary.license_until
        ? `${summary.license_from ? `${trDate(summary.license_from)} – ` : ""}${trDate(summary.license_until)}`
        : "süresiz";
    }
    if ($("#d-seats")) {
      const left = summary.seat_unlimited ? null : Math.max(0, (summary.seat_limit || 0) - summary.doctors);
      $("#d-seats").textContent = left === null
        ? "Doktor hesaplarınızı buradan açın; giriş bilgilerini doktorlarınıza siz iletin."
        : `${left} boş doktor koltuğunuz var. Ek koltuk, lisans ve görüşme hakkı için OneNotes ile görüşün.`;
      // Hastane yöneticisi (bilgi işlem) Microsoft onay bağlantısını kendi panelinde görür.
      const own = state.hospitals[0];
      if (!ADMIN && own?.login_mode === "microsoft" && own.sso_consent_url) {
        const note = document.createElement("span");
        note.innerHTML = ` Kurum hesabıyla giriş için Microsoft yöneticiniz bu bağlantıyı bir kez açıp onaylamalı: <a href="${esc(own.sso_consent_url)}" target="_blank" rel="noopener">Microsoft yönetici onayı</a>.`;
        $("#d-seats").appendChild(note);
      } else if (!ADMIN && own?.login_mode === "ldap") {
        const note = document.createElement("span");
        note.innerHTML = ` Doktorlarınız <b>@${esc(own.sso_domain || "")}</b> e-postası ve hastanedeki bilgisayar şifreleriyle girer (kurumsal giriş); şifre OneNotes'ta tutulmaz.`;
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
        <td>${meter(h.active_doctor_count, h.seat_limit, h.seat_unlimited)}</td>
        <td>${meter(h.month_analyses, h.monthly_quota, h.quota_unlimited)}</td>
        <td>${h.month_transfers}</td>
        <td class="c-nowrap">${licenseRange(h)}</td>
        <td>${licenseBadge(h)}</td>
        <td><div class="c-row-act">
          <button class="mini-btn" data-act="h-edit" data-id="${h.id}"><i class="bi bi-pencil"></i> Düzenle</button>
          <button class="mini-btn" data-act="h-doctors" data-id="${h.id}"><i class="bi bi-people"></i> Doktorlar</button>
          <button class="mini-btn ${h.active ? "danger" : ""}" data-act="h-toggle" data-id="${h.id}">${h.active ? "Erişimi kapat" : "Erişimi aç"}</button>
          <button class="mini-btn danger icon-only" data-act="h-delete" data-id="${h.id}" title="Hastaneyi kalıcı sil" aria-label="Sil"><i class="bi bi-trash"></i></button>
        </div></td>
      </tr>`).join("") : '<tr><td colspan="7" class="c-empty">Henüz hastane yok. "Yeni hastane" ile başlayın.</td></tr>';
  }

  // Rol: doktorun aynı hastanede yönetici kaydı var mı (aynı kullanıcı adı).
  const isManager = (d) => state.managers.some((m) => m.username === d.username
    && String(m.hospital_id) === String(d.hospital_id));

  function roleButton(d) {
    // Yönetici rolünü yalnız admin verir/alır; hastane panelinde düğme yok, yalnız rozet.
    if (!ADMIN) return "";
    const on = isManager(d);
    if (on && !ADMIN && d.username === state.me) return "";
    return `<button class="mini-btn" data-act="d-role" data-user="${esc(d.username)}" title="${on
      ? "Hastane yönetimi yetkisi kalkar; doktor olarak çalışmaya devam eder"
      : "Aynı girişle Hastane Yönetimi sekmesi de açılır: doktor ekler, kullanımı görür"}">${on ? "Yöneticiliği kaldır" : "Yönetici yap"}</button>`;
  }

  function renderDoctors() {
    const hid = $("#d-hospital").value;
    const q = $("#d-q").value.trim().toLocaleLowerCase("tr-TR");
    const rows = state.doctors.filter((d) => (!hid || String(d.hospital_id) === hid)
      && (!q || `${d.display_name} ${d.username}`.toLocaleLowerCase("tr-TR").includes(q)));
    $("#d-body").innerHTML = rows.length ? rows.map((d) => {
      const status = d.pending ? '<span class="c-badge warn">Onay bekliyor</span>'
        : !d.active ? '<span class="c-badge off" title="Giriş yapamaz">Pasif</span>'
        : !d.hospital_active ? '<span class="c-badge warn">Hastane kapalı</span>'
        : '<span class="c-badge ok">Aktif</span>';
      const ldap = d.login_mode === "ldap" || d.login_mode === "microsoft";
      const actions = d.pending ? `
          <button class="mini-btn primary" data-act="d-toggle" data-user="${esc(d.username)}"><i class="bi bi-check2"></i> Onayla</button>
          <button class="mini-btn danger" data-act="d-reject" data-user="${esc(d.username)}">Reddet</button>` : `
          ${ADMIN && (d.comed_user_id || d.comed_personnel_id) ? `<button class="mini-btn" data-act="d-unbind" data-user="${esc(d.username)}" title="Doktor başka bir COMED kullanıcısıyla çalışacaksa: eşleşme silinir, COMED'e bir sonraki girişinde yeniden öğrenilir">COMED eşleşmesini sıfırla</button>` : ""}
          ${roleButton(d)}
          <button class="mini-btn" data-act="d-toggle" data-user="${esc(d.username)}" title="${d.active ? "Hesap durur, giriş yapamaz; kayıtları kalır. Sonra yeniden aktifleştirilebilir." : "Hesap yeniden giriş yapabilir"}">${d.active ? "Pasifleştir" : "Aktifleştir"}</button>
          <button class="mini-btn danger icon-only" data-act="d-delete" data-user="${esc(d.username)}" title="Hesabı kalıcı sil" aria-label="Sil"><i class="bi bi-trash"></i></button>`;
      // Ses izni: biz her zaman; hastane yöneticisi ancak bizden izni varsa değiştirir.
      const canToggleAudio = ADMIN || state.canHear;
      // Ses izni olmayan yönetici doktorların ses anahtarını hiç görmez.
      const audio = !canToggleAudio ? '<span class="c-sub">—</span>' : `<label class="c-switch c-switch-sm" title="${d.audio_access ? "Doktor kendi görüşmelerinin sesini dinleyebilir" : "Doktor ses kayıtlarını dinleyemez"}">
          <input type="checkbox" data-act="d-audio" data-user="${esc(d.username)}" ${d.audio_access ? "checked" : ""} ${canToggleAudio ? "" : "disabled"}>
          <span class="c-switch-ui" aria-hidden="true"></span></label>`;
      const namePending = d.name_source === "email"
        ? '<div class="c-sub c-pending" title="Doktor COMED\'e ilk girdiğinde adı oradan alınır"><i class="bi bi-hourglass-split"></i> ad COMED\'den gelecek</div>'
        : d.name_source === "comed" ? '<div class="c-sub" title="Ad COMED\'den alındı"><i class="bi bi-check2"></i> COMED\'deki ad</div>' : "";
      return `
      <tr class="${d.active ? "" : "off"}">
        <td><div class="c-name">${esc(d.display_name)}${isManager(d) ? ' <span class="c-badge role" title="Bu kişi aynı zamanda hastane yöneticisi">Yönetici</span>' : ""}${liveBadge(d.username)}</div>${namePending}</td>
        <td><span class="c-mono">${esc(d.username)}</span>${d.login_mode === "ldap" ? '<div class="c-sub">hastane şifresiyle (LDAP)</div>'
          : ldap ? '<div class="c-sub">Microsoft ile</div>' : ""}</td>
        <td class="col-hospital">${esc(d.hospital_name || "—")}</td>
        <td>${fmtDate(d.last_login_at)}${d.last_login_client ? `<div class="c-sub">${esc(d.last_login_client)}</div>` : ""}</td>
        <td>${d.month_analyses} görüşme<div class="c-sub">${d.month_transfers} aktarım</div></td>
        <td>${d.comed_personnel_id ? `<span class="c-mono" title="COMED'de oturum açan personel">#${esc(d.comed_personnel_id)}</span>` : d.comed_user_id ? `<span class="c-mono">#${esc(d.comed_user_id)}</span>` : '<span class="c-sub">ilk girişte öğrenilir</span>'}</td>
        <td>${audio}</td>
        <td>${status}</td>
        <td><div class="c-row-act">${actions}
        </div></td>
      </tr>`;
    }).join("") : '<tr><td colspan="9" class="c-empty">Bu filtrede doktor yok.</td></tr>';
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

  // Hastane paneli: doktor şu an görüşmedeyse satırında rozet (durum: reports.live, bkz. loadLive).
  const liveNow = {};
  function liveBadge(username) {
    const item = liveNow[username];
    if (!item || item.state === "done") return "";
    return ` <span class="r-chip lv-chip lv-${item.state}" title="${item.state === "recording" ? "Şu an görüşmede" : "Görüşme analiz ediliyor"}">${
      item.state === "recording" ? '<span class="lv-dot" aria-hidden="true"></span> Görüşmede' : '<span class="lv-spin" aria-hidden="true"></span> Analiz'}</span>`;
  }

  async function load() {
    try {
      const data = await api(`${API}/overview`);
      state.hospitals = data.hospitals;
      state.doctors = data.doctors;
      // Hastane paneline yalnız kendi hastanesinin yönetici kullanıcı adları gelir.
      state.managers = data.managers || (data.manager_users || []).map((username) => ({
        username, hospital_id: data.hospitals[0]?.id}));
      state.me = data.me || "";
      // Hastane paneli: bu yönetici sesleri dinleyebilir mi (üç kademe, sunucu karar verir).
      state.canHear = ADMIN || data.can_hear === true;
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

  // ------------------------------------------------------------ giriş denemeleri (yalnız admin)
  // [renk, simge]; sunucu sonucun Türkçe adını da gönderir.
  const LOGIN_TONES = {
    basarili: ["ok", "check-circle-fill"], yonlendirildi: ["info", "microsoft"],
    kayitsiz: ["warn", "person-x"], reddedildi: ["bad", "x-octagon"],
    hata: ["bad", "exclamation-triangle"], robot: ["plain", "robot"],
  };
  const CLIENT_LABELS = {web: "Web", eklenti: "Eklenti", mobil: "Mobil", uygulama: "Eklenti / mobil"};

  async function loadLogins() {
    if (!ADMIN || !$("#pane-logins")) return;
    const params = new URLSearchParams({limit: "500"});
    if ($("#l-result").value) params.set("result", $("#l-result").value);
    if ($("#l-q").value.trim()) params.set("q", $("#l-q").value.trim());
    let data;
    try {
      data = await api(`${API}/login-attempts?${params}`);
    } catch (error) {
      toast(error.message, true);
      return;
    }
    const select = $("#l-result");
    if (select.options.length < 2) {
      select.innerHTML += Object.entries(data.results)
        .map(([key, label]) => `<option value="${esc(key)}">${esc(label)}</option>`).join("");
    }
    // Özet: son 24 saat, sonuca göre (yalnız süzgeçsiz listede anlamlı).
    if (!$("#l-result").value && !$("#l-q").value.trim()) {
      const since = new Date(Date.now() - 864e5 + 3 * 36e5).toISOString().slice(0, 19);
      const counts = {};
      for (const item of data.items) if (item.at >= since) counts[item.result] = (counts[item.result] || 0) + 1;
      $("#l-summary").innerHTML = `<span class="c-sub">Son 24 saat</span>` + Object.entries(data.results)
        .map(([key, label]) => {
          const [color, icon] = LOGIN_TONES[key] || ["plain", "dot"];
          return `<button type="button" class="l-sum r-chip ${color}${counts[key] ? "" : " zero"}" data-result="${esc(key)}" title="Yalnız bunları göster">
            <i class="bi bi-${icon}"></i> ${esc(label)} <b>${counts[key] || 0}</b></button>`;
        }).join("");
    }
    $("#l-body").innerHTML = data.items.length ? data.items.map((item) => {
      const [color, icon] = LOGIN_TONES[item.result] || ["plain", "dot"];
      return `<tr>
        <td class="l-time">${fmtDate(item.at)}</td>
        <td class="c-mono">${esc(item.email || "—")}${item.hospital ? `<div class="c-sub">${esc(item.hospital)}</div>` : ""}</td>
        <td><span class="r-chip ${color}"><i class="bi bi-${icon}"></i> ${esc(item.result_label)}</span></td>
        <td>${esc(CLIENT_LABELS[item.client] || item.client || "—")}</td>
        <td class="c-mono">${esc(item.ip || "—")}</td>
        <td class="c-sub" title="${esc(item.user_agent || "")}">${esc(item.detail || "")}</td>
      </tr>`;
    }).join("") : '<tr><td colspan="6" class="c-empty">Bu süzgeçte giriş denemesi yok.</td></tr>';
  }

  if (ADMIN && $("#pane-logins")) {
    let typing;
    $("#l-q").addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(loadLogins, 300); });
    $("#l-result").addEventListener("change", loadLogins);
    $("#l-refresh").addEventListener("click", loadLogins);
    $("#l-summary").addEventListener("click", (event) => {
      const chip = event.target.closest("[data-result]");
      if (!chip) return;
      $("#l-result").value = chip.dataset.result;
      loadLogins();
    });
  }

  // ------------------------------------------------------------ şifre penceresi
  /* Şifre ekranda ●●●● olarak durur (omuz üstünden okunmasın); göz düğmesi
     gösterir, kopyala düğmesi YALNIZ şifreyi panoya alır. "Tümünü kopyala"
     ve CSV eskisi gibi. */
  const MASK = "●●●●●●●●●●";
  const COPY_ICON = '<i class="bi bi-clipboard"></i>';

  function showCreds(items) {
    state.creds = items;
    const anyPassword = items.some((c) => c.password);
    $("#cred-title").textContent = anyPassword ? "Giriş bilgileri" : "Hesap açıldı";
    $("#cred-warn").classList.toggle("hidden", !anyPassword);
    $("#cred-list").innerHTML = items.map((c, i) => `
      <div class="c-cred">
        <div class="c-name">${esc(c.display_name || c.username)}${c.hospital ? ` <span class="c-sub">· ${esc(c.hospital)}</span>` : ""}
          ${c.name_pending ? '<span class="c-sub c-pending"><i class="bi bi-hourglass-split"></i> ad COMED\'den gelecek</span>' : ""}</div>
        <div class="c-cred-row"><span class="c-cred-lbl">Kullanıcı adı</span><code>${esc(c.username)}</code>
          <button type="button" class="c-icon-btn" data-copy="user" data-i="${i}" title="Kullanıcı adını kopyala" aria-label="Kullanıcı adını kopyala">${COPY_ICON}</button></div>
        ${c.password ? `<div class="c-cred-row"><span class="c-cred-lbl">Şifre</span>
          <code class="c-secret" data-secret="${i}">${MASK}</code>
          <button type="button" class="c-icon-btn" data-reveal="${i}" title="Şifreyi göster" aria-label="Şifreyi göster" aria-pressed="false"><i class="bi bi-eye"></i></button>
          <button type="button" class="c-icon-btn" data-copy="password" data-i="${i}" title="Yalnız şifreyi kopyala" aria-label="Şifreyi kopyala">${COPY_ICON}</button></div>`
          : `<div class="c-cred-row"><span class="c-cred-lbl">Şifre</span><span class="c-sub">${c.login === "microsoft"
            ? "Yok — doktor Microsoft kurum hesabıyla girer" : "Yok — doktor e-postası ve hastanedeki bilgisayar şifresiyle girer (kurumsal giriş)"}</span></div>`}
      </div>`).join("");
    $("#cred-csv").classList.toggle("hidden", items.length < 2);
    $("#cred-modal").classList.remove("hidden");
  }

  async function copyText(text, done) {
    try {
      await navigator.clipboard.writeText(text);
      toast(done);
    } catch (_) {
      toast("Kopyalanamadı; elle seçip kopyalayın", true);
    }
  }

  $("#cred-list").addEventListener("click", (event) => {
    const reveal = event.target.closest("[data-reveal]");
    if (reveal) {
      const cred = state.creds[Number(reveal.dataset.reveal)];
      const code = $(`[data-secret="${reveal.dataset.reveal}"]`);
      const show = reveal.getAttribute("aria-pressed") !== "true";
      code.textContent = show ? cred.password : MASK;
      reveal.setAttribute("aria-pressed", String(show));
      reveal.title = show ? "Şifreyi gizle" : "Şifreyi göster";
      reveal.innerHTML = `<i class="bi bi-eye${show ? "-slash" : ""}"></i>`;
      return;
    }
    const copy = event.target.closest("[data-copy]");
    if (!copy) return;
    const cred = state.creds[Number(copy.dataset.i)];
    if (copy.dataset.copy === "password") copyText(cred.password, "Şifre kopyalandı");
    else copyText(cred.username, "Kullanıcı adı kopyalandı");
  });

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
      if (tab.dataset.tab === "logins") loadLogins();
      if (tab.dataset.tab === "reports") loadReports();
    });
  }

  // ------------------------------------------------------------ görüşmeler ve verimlilik (hastane kipi)
  const reports = {items: [], doctors: [], open: null, tab: "doktor", cache: {},
    live: {}, liveAt: 0, liveSig: "", liveOpen: null, liveLast: null};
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
    // Kartın tamamı tıklanır: o doktorun görüşmeleri süzülür; görüşmedeyse canlı durum açılır.
    const picked = $("#r-doctor")?.value === d.username;
    const live = reports.live[d.username];
    return `<article class="perf-card clickable${picked ? " picked" : ""}${live ? ` live lv-${live.state}` : ""}" data-doctor="${esc(d.username)}" tabindex="0"
        role="button" aria-pressed="${picked}" title="${esc(d.doctor)} — ${live ? LIVE_TEXT[live.state][0] : "görüşmelerini göster"}">
      <header class="perf-head">
        <span class="r-avatar">${esc(initials(d.doctor))}${live ? '<span class="lv-dot" aria-hidden="true"></span>' : ""}</span>
        <div class="perf-who"><div class="c-name">${esc(d.doctor)}</div><div class="c-sub">${esc(d.username)}</div></div>
        ${scoreRing(s.genel, "genel")}
      </header>
      <div class="perf-stats">
        <div><b>${d.count}</b><span>Toplam görüşme</span></div>
        <div><b>${d.month}</b><span>Bu ay</span></div>
        <div><b>${d.transfers}</b><span>COMED aktarımı</span></div>
      </div>
      <div class="perf-bars">${SCORE_PARTS.map(([key, label]) => scoreBar(s[key], label)).join("")}</div>
      ${live ? liveFoot(live) : `<footer class="perf-foot ${d.flags ? "warn" : ""}">${d.flags
        ? `<i class="bi bi-exclamation-circle-fill"></i> ${d.flags} görüşme dikkat istiyor`
        : '<i class="bi bi-check2-circle"></i> Dikkat gerektiren görüşme yok'}</footer>`}
    </article>`;
  }

  // ------------------------------------------------------------ "Görüşmede" (canlı durum)
  // [başlık, alt yazı]; durumlar sunucudan: recording → processing → done.
  const LIVE_TEXT = {
    recording: ["Görüşmede", "Kayıt sürüyor"],
    processing: ["Analiz ediliyor", "Ses metne dökülüyor, raporlar hazırlanıyor"],
    done: ["Rapor hazır", "Görüşme analiz edildi"],
  };
  const LIVE_CLIENT = {web: "Doktor paneli", eklenti: "COMED eklentisi", mobil: "Mobil uygulama"};
  const EQ = '<span class="lv-eq" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>';

  function liveSeconds(item) {
    // Sunucunun verdiği süre + son yoklamadan beri geçen.
    return item.seconds + (item.state === "done" ? 0 : Math.floor((Date.now() - reports.liveAt) / 1000));
  }

  function clock(sec) {
    const m = Math.floor(sec / 60), ss = String(sec % 60).padStart(2, "0");
    return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${ss}` : `${String(m).padStart(2, "0")}:${ss}`;
  }

  function liveIcon(state) {
    return state === "recording" ? EQ : state === "processing"
      ? '<span class="lv-spin" aria-hidden="true"></span>' : '<i class="bi bi-check2-circle"></i>';
  }

  function liveFoot(item) {
    const [title, sub] = LIVE_TEXT[item.state];
    return `<footer class="perf-live">
      <div class="lv-row">${liveIcon(item.state)}
        <span class="lv-txt"><b>${title}</b><small>${esc(item.patient || sub)}</small></span>
        ${item.state === "done" ? '<span class="lv-open">Raporu aç <i class="bi bi-arrow-right"></i></span>'
          : `<span class="lv-clock" data-live-clock="${esc(item.username)}">${clock(liveSeconds(item))}</span>`}
      </div>
      <div class="lv-track" aria-hidden="true"><span></span></div>
    </footer>`;
  }

  function liveRow(item) {
    const [title, sub] = LIVE_TEXT[item.state];
    const icon = item.client === "mobil" ? "phone" : item.client === "eklenti" ? "puzzle" : "display";
    return `<article class="visit live-visit lv-${item.state}">
      <button class="visit-main" data-act="live-open" data-user="${esc(item.username)}">
        <span class="visit-date"><b>Şimdi</b><small data-live-clock="${esc(item.username)}">${item.state === "done" ? "" : clock(liveSeconds(item))}</small></span>
        <span class="visit-doc"><span class="r-avatar sm">${esc(initials(item.doctor))}<span class="lv-dot" aria-hidden="true"></span></span>${esc(item.doctor)}</span>
        <span class="visit-sum"><span class="visit-text">${esc(item.patient || sub)}</span>
          <span class="visit-chips"><span class="r-chip lv-chip">${liveIcon(item.state)} ${title}</span>
            <span class="r-chip plain"><i class="bi bi-${icon}"></i> ${esc(LIVE_CLIENT[item.client] || "OneNotes")}</span></span></span>
        <span class="visit-score"><span class="lv-skel" aria-hidden="true"></span></span>
        <span class="visit-go">${item.state === "done" ? "Raporu aç" : "Durumu gör"} <i class="bi bi-chevron-right"></i></span>
      </button>
    </article>`;
  }

  function drawLiveModal() {
    const name = reports.liveOpen;
    if (!name) return;
    const item = reports.live[name] || reports.liveLast;
    if (!item) return;
    // Yoklamadan düşen görüşme: rapor kaydedilmeden durum kayboldu (vazgeçildi ya da yarıda kaldı).
    const ended = !reports.live[name];
    const state = ended && item.state !== "done" ? "ended" : item.state;
    const [title, sub] = LIVE_TEXT[state] || ["Görüşme sona erdi", "Kayıt gönderilmedi ya da yarıda kaldı"];
    const steps = [["recording", "Görüşme"], ["processing", "Analiz"], ["done", "Rapor hazır"]];
    const at = steps.findIndex(([key]) => key === state);
    const orb = state === "recording" ? EQ : state === "processing" ? '<span class="lv-spin"></span>'
      : state === "done" ? '<i class="bi bi-check-lg"></i>' : '<i class="bi bi-dash-lg"></i>';
    const note = state === "recording"
      ? "Ses, doktor kaydı bitirince gönderilir; o zamana kadar görüşmenin içeriği görünmez. Bu ekran kendiliğinden yenilenir."
      : state === "processing" ? "Görüşme bitti. Rapor birkaç dakika içinde hazır olur; hazır olunca buradan açabilirsiniz."
      : state === "done" ? "Rapor hazır. Aşağıdan açabilirsiniz." : "Doktor kaydı iptal etmiş ya da kayıt gönderilememiş olabilir.";
    $("#live-body").innerHTML = `
      <div class="lv-hero">
        <span class="r-avatar">${esc(initials(item.doctor))}</span>
        <div><h3 id="live-title">${esc(item.doctor)}</h3>
          <div class="c-sub">${esc(LIVE_CLIENT[item.client] || "OneNotes")} üzerinden</div></div>
      </div>
      <div class="lv-stage lv-${state}">
        <div class="lv-orb">${orb}</div>
        <div class="lv-state">${title}</div>
        ${state === "recording" || state === "processing"
          ? `<div class="lv-big" data-live-clock="${esc(item.username)}">${clock(liveSeconds(item))}</div>` : ""}
        <div class="lv-patient">${item.patient ? `<i class="bi bi-person"></i> ${esc(item.patient)}` : esc(sub)}</div>
      </div>
      <ol class="lv-steps">${steps.map(([key, label], i) => `<li class="${at < 0 ? "" : i < at || (i === at && key === "done") ? "done" : i === at ? "active" : ""}">
        <span>${i < at || (i === at && key === "done") ? '<i class="bi bi-check2"></i>' : i + 1}</span>${label}</li>`).join("")}</ol>
      <p class="c-hint lv-note"><i class="bi bi-info-circle"></i> ${note}</p>
      <div class="c-actions">${state === "done" && item.record_id
        ? `<button class="mini-btn primary" data-act="live-report" data-rid="${item.record_id}" data-user="${esc(item.username)}"><i class="bi bi-file-earmark-medical"></i> Raporu aç</button>`
        : '<button class="mini-btn" data-act="live-close">Kapat</button>'}</div>`;
  }

  function openLive(username) {
    reports.liveOpen = username;
    reports.liveLast = reports.live[username] || null;
    drawLiveModal();
    $("#live-modal").classList.remove("hidden");
    $("#live-close").focus();
  }

  function closeLive() {
    reports.liveOpen = null;
    $("#live-modal").classList.add("hidden");
  }

  async function showLiveReport(recordId, username) {
    closeLive();
    if ($("#pane-reports").classList.contains("hidden")) openTab("reports");
    if (!reports.items.some((r) => r.id === recordId)) await loadReports();
    $("#r-doctor").value = username;
    reports.open = null;
    renderDoctorCards();
    renderLiveRows();
    await openReport(recordId);
    $(`#r-det-${recordId}`)?.closest(".visit")?.scrollIntoView({behavior: "smooth", block: "start"});
  }

  function renderDoctorCards() {
    // Raporu olmayan doktor da görüşmedeyse kartı görünsün.
    const known = new Set(reports.doctors.map((d) => d.username));
    const extra = Object.values(reports.live).filter((item) => !known.has(item.username)).map((item) => ({
      username: item.username, doctor: item.doctor, count: 0, month: 0, transfers: 0, scores: {}, flags: 0}));
    const cards = [...reports.doctors, ...extra];
    $("#r-doctors").innerHTML = cards.length ? cards.map(doctorCard).join("")
      : '<div class="r-empty"><i class="bi bi-people"></i> Henüz görüşme yapan doktor yok.</div>';
  }

  function renderLiveRows() {
    const box = $("#r-live");
    if (!box) return;
    const who = $("#r-doctor").value;
    box.innerHTML = Object.values(reports.live).filter((item) => !who || item.username === who).map(liveRow).join("");
  }

  async function loadLive() {
    if (ADMIN || !$("#pane-reports")) return;
    let data;
    try {
      data = await api(`${API}/live`);
    } catch (_) {
      return;  // yoklama düşerse panel bozulmaz
    }
    const items = data.items || [];
    reports.live = Object.fromEntries(items.map((item) => [item.username, item]));
    for (const key of Object.keys(liveNow)) delete liveNow[key];
    Object.assign(liveNow, reports.live);
    reports.liveAt = Date.now();
    if (reports.liveOpen && reports.live[reports.liveOpen]) reports.liveLast = reports.live[reports.liveOpen];
    const sig = JSON.stringify(items.map((i) => [i.username, i.state, i.patient, i.record_id]));
    if (sig === reports.liveSig) return;
    reports.liveSig = sig;
    // Yeni hazır olan rapor listede yoksa liste yenilenir (açık rapor okunmuyorsa).
    const fresh = items.some((i) => i.state === "done" && !reports.items.some((r) => r.id === i.record_id));
    if (fresh && !reports.open) await loadReports();
    else {
      renderDoctorCards();
      renderLiveRows();
    }
    renderDoctors();
    drawLiveModal();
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
    renderDoctorCards();
    renderLiveRows();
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
    const keepAudio = box.querySelector(".np-player");
    box.innerHTML = `
      ${k.ses_var ? '<div class="det-audio"><span class="da-lbl"><i class="bi bi-volume-up"></i> Görüşme ses kaydı</span><span class="r-audio"></span></div>' : ""}
      <div class="det-tabs">${tabs.map(([key, label, icon]) => `<button class="det-tab ${key === tab ? "active" : ""}"
        data-act="r-tab" data-rid="${id}" data-tab-name="${key}"><i class="bi bi-${icon}"></i> ${label}</button>`).join("")}</div>
      <div class="det-body">${bodyHTML(k, tab)}</div>`;
    const slot = box.querySelector(".r-audio");
    if (!slot) return;
    // Sekme değişince aynı oynatıcı (konumu ve hızıyla) yerinde kalır.
    slot.replaceWith(keepAudio || createAudioPlayer(`${API}/records/${id}/audio`));
  }

  function pickDoctorCard(card) {
    const live = reports.live[card.dataset.doctor];
    if (live) {
      if (live.state === "done" && live.record_id) showLiveReport(live.record_id, live.username);
      else openLive(live.username);
      return;
    }
    const select = $("#r-doctor");
    select.value = select.value === card.dataset.doctor ? "" : card.dataset.doctor;
    renderDoctorCards();
    renderLiveRows();
    renderReports();
    if (select.value) $("#r-body").scrollIntoView({behavior: "smooth", block: "start"});
  }

  if (!ADMIN && $("#pane-reports")) {
    $("#r-q").addEventListener("input", renderReports);
    $("#r-doctor").addEventListener("change", () => {
      renderDoctorCards();
      renderLiveRows();
      renderReports();
    });
    $("#r-doctors").addEventListener("click", (event) => {
      const card = event.target.closest(".perf-card[data-doctor]");
      if (card) pickDoctorCard(card);
    });
    $("#r-doctors").addEventListener("keydown", (event) => {
      const card = event.target.closest(".perf-card[data-doctor]");
      if (card && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        pickDoctorCard(card);
      }
    });
    $("#pane-reports").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-act]");
      if (!button) return;
      if (button.dataset.act === "r-open") openReport(Number(button.dataset.rid));
      if (button.dataset.act === "r-tab") drawReport(Number(button.dataset.rid), button.dataset.tabName);
      if (button.dataset.act === "live-open") {
        const live = reports.live[button.dataset.user];
        if (live?.state === "done" && live.record_id) showLiveReport(live.record_id, live.username);
        else openLive(button.dataset.user);
      }
    });
    $("#live-close").addEventListener("click", closeLive);
    $("#live-modal").addEventListener("click", (event) => {
      if (event.target.id === "live-modal") return closeLive();
      const button = event.target.closest("button[data-act]");
      if (button?.dataset.act === "live-close") closeLive();
      if (button?.dataset.act === "live-report") showLiveReport(Number(button.dataset.rid), button.dataset.user);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && reports.liveOpen) closeLive();
    });
    // Saatler her saniye; durum 5 sn'de bir sunucudan.
    setInterval(() => {
      for (const el of $$("[data-live-clock]")) {
        const item = reports.live[el.dataset.liveClock];
        if (item && item.state !== "done") el.textContent = clock(liveSeconds(item));
      }
    }, 1000);
    setInterval(() => { if (document.visibilityState === "visible") loadLive(); }, 5000);
    loadLive();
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
        "ldap_url", "ldap_user_format", "ldap_base_dn", "ldap_group", "ldap_ca_pem", "ldap_tls_name", "sso_domain"]) {
        hForm.elements[key].value = h[key] ?? "";
      }
      hForm.elements.license_from.value = h.license_from || "";
      hForm.elements.license_until.value = h.license_until || "";
      hForm.elements.active.checked = Boolean(h.active);
      // Eski şifreli hastanede seçim boş kalır; kaydedilirken seçilen yöntem yazılır.
      hForm.elements.login_mode.value = ["microsoft", "ldap"].includes(h.login_mode) ? h.login_mode : "";
      hForm.elements.ldap_auto_join.checked = Boolean(h.ldap_auto_join);
      hForm.elements.sso_auto_join.checked = Boolean(h.ldap_auto_join);
      hForm.elements.seat_unlimited.checked = Boolean(h.seat_unlimited);
      hForm.elements.quota_unlimited.checked = Boolean(h.quota_unlimited);
      // Sınırsız hastanede kutuya anlamlı bir başlangıç sayısı kalsın.
      if (h.seat_unlimited && !Number(h.seat_limit)) hForm.elements.seat_limit.value = 10;
      if (h.quota_unlimited && !Number(h.monthly_quota)) hForm.elements.monthly_quota.value = 500;
      hForm.elements.audio_store.checked = h.audio_store !== false;
      hForm.elements.audio_manager.checked = h.audio_manager !== false;
    } else {
      // Yeni hastane: lisans bugün başlar, bir yıl sürer (değiştirilebilir).
      hForm.elements.license_from.value = state.today;
      // Yeni hastane: lisans bugün başlar, bitiş boş = süresiz (uzat düğmeleriyle verilir).
      hForm.elements.license_until.value = "";
    }
    $("#h-sso-link").value = (h && h.sso_consent_url) || "";
    $("#h-sso-found").classList.add("hidden");
    ssoAsked = hForm.elements.sso_domain.value.trim().toLowerCase();
    syncLimitFields();
    syncLdapFields();
    $("#h-ldap-result").textContent = "Kimseyle giriş yapmaz; bağlantıyı ve sertifikayı dener.";
    $("#h-ldap-result").className = "c-sub";
    $("#h-ldap-email").value = "";
    $("#h-ldap-pass").value = "";
    $("#h-ldap-user-result").className = "c-sub";
    $("#h-ldap-user-result").textContent = "Şifre yalnız bu deneme için sorulur, saklanmaz.";
    // Gelişmiş ayarlar yalnız doluysa açık gelir.
    $("#h-ldap-adv").open = Boolean(h && (h.ldap_group || h.ldap_ca_pem || h.ldap_tls_name));
    hForm.classList.remove("hidden");
    hForm.elements.name.focus();
  }

  // "2026-11-24" + 3 ay -> "2027-02-24" (ay sonu taşarsa ayın son günü).
  function addMonths(iso, months) {
    const [y, m, d] = String(iso || state.today).slice(0, 10).split("-").map(Number);
    const last = new Date(Date.UTC(y, m - 1 + months + 1, 0)).getUTCDate();
    const out = new Date(Date.UTC(y, m - 1 + months, Math.min(d, last)));
    return out.toISOString().slice(0, 10);
  }

  // "Sınırsız" işaretliyse sayı kutusu kapanır (değeri kaybolmaz).
  function syncLimitFields() {
    for (const [limit, flag] of [["seat_limit", "seat_unlimited"], ["monthly_quota", "quota_unlimited"]]) {
      const input = hForm.elements[limit];
      input.disabled = hForm.elements[flag].checked;
      input.required = !input.disabled;
      input.closest(".c-limit").classList.toggle("is-unlimited", input.disabled);
    }
  }
  hForm.elements.seat_unlimited.addEventListener("change", syncLimitFields);
  hForm.elements.quota_unlimited.addEventListener("change", syncLimitFields);

  $("#h-extend").addEventListener("click", (event) => {
    const chip = event.target.closest("[data-months]");
    if (!chip) return;
    const months = Number(chip.dataset.months);
    const until = hForm.elements.license_until;
    if (!months) {
      until.value = "";
      return;
    }
    // Uzatma mevcut bitişten (geçmişteyse bugünden) yapılır.
    const base = until.value && until.value >= state.today ? until.value
      : (hForm.elements.license_from.value > state.today ? hForm.elements.license_from.value : state.today);
    until.value = addMonths(base, months);
    until.classList.add("c-flash");
    setTimeout(() => until.classList.remove("c-flash"), 700);
  });

  function syncLdapFields() {
    const mode = hForm.elements.login_mode.value;
    $("#h-ldap").classList.toggle("hidden", mode !== "ldap");
    $("#h-sso").classList.toggle("hidden", mode !== "microsoft");
    $("#h-legacy-mode").classList.toggle("hidden", Boolean(mode));
    // Kiracı araması yalnız Microsoft'ta; LDAP'ta alan adı doktorun hastanesini bulmaya yarar.
    if (mode !== "microsoft") $("#h-sso-found").classList.add("hidden");
    $("#h-sso-consent").classList.toggle("hidden", mode !== "microsoft" || !$("#h-sso-link").value);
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
  for (const radio of hForm.querySelectorAll('input[name="login_mode"]')) {
    radio.addEventListener("change", () => {
      syncLdapFields();
      if (hForm.elements.login_mode.value === "microsoft") {
        ssoAsked = "";
        lookupSso();
      }
    });
  }
  function itText() {
    const f = hForm.elements;
    const domain = f.sso_domain.value.trim().toLowerCase().split("@").pop() || "hastane.com.tr";
    return [
      `OneNotes kurumsal giriş (LDAP/Active Directory) için bilgi işlem talebi — ${f.name.value.trim() || "Hastane"}`,
      "",
      "Doktorlar OneNotes'a kurum e-postası ve hastanedeki bilgisayar (Windows) şifreleriyle girecek.",
      "Şifre OneNotes'ta saklanmaz; yalnız giriş anında, şifreli bağlantıyla (LDAPS) AD'nize sorulur.",
      "",
      "Rica ettiklerimiz:",
      "1) Güvenlik duvarında YALNIZ 213.250.146.158 adresinden AD sunucunuza TCP 636 (LDAPS) izni.",
      "   Bu adres OneNotes sunucusunun tek çıkış adresidir; başka port gerekmez.",
      "2) AD sunucusunun dışarıdan erişilecek adresi (ad ya da IP; birden çok DC varsa hepsi).",
      "",
      "Hesap kilidi: OneNotes aynı hesap için 3 hatalı denemeden sonra 15 dakika AD'ye hiç sormaz;",
      "AD'nizdeki kilit eşiği bunun üstündeyse doktorlar OneNotes yüzünden kilitlenmez.",
      "Ayrılan çalışan: AD'de hesabı kapatıldığında OneNotes'a yeniden giremez (açık oturum en geç 7 gün).",
    ].join("\n");
  }
  $("#h-it-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(itText());
      toast("Bilgi işlem metni kopyalandı");
    } catch (_) {
      toast("Kopyalanamadı", true);
    }
  });
  function ldapBody(extra = {}) {
    const f = hForm.elements;
    return {ldap_url: f.ldap_url.value.trim(), ldap_user_format: f.ldap_user_format.value.trim(),
      ldap_base_dn: f.ldap_base_dn.value.trim(), ldap_group: f.ldap_group.value.trim(),
      ldap_ca_pem: f.ldap_ca_pem.value.trim(), ldap_tls_name: f.ldap_tls_name.value.trim(),
      hospital_id: Number(f.id.value) || null, ...extra};
  }
  // Alan adı yazılınca kiracı Microsoft'tan bulunur, onay bağlantısı kaydetmeden çıkar.
  let ssoTimer = 0;
  let ssoAsked = "";
  async function lookupSso() {
    const domain = hForm.elements.sso_domain.value.trim().toLowerCase().split("@").pop();
    const found = $("#h-sso-found");
    if (hForm.elements.login_mode.value !== "microsoft") return;
    if (domain === ssoAsked) return;
    ssoAsked = domain;
    if (!domain || !domain.includes(".") && domain.length !== 36) {
      found.classList.add("hidden");
      return;
    }
    found.className = "c-wide c-sso-found";
    found.innerHTML = `<i class="bi bi-arrow-repeat"></i> Microsoft'a soruluyor…`;
    try {
      const data = await api(`/admin/api/yonetim/sso-lookup?domain=${encodeURIComponent(domain)}`);
      if (ssoAsked !== domain) return;
      const same = data.same_tenant.filter((name) => name !== hForm.elements.name.value.trim());
      found.innerHTML = `<i class="bi bi-check-circle-fill"></i> <b>${esc(domain)}</b> → Microsoft kiracısı <code>${esc(data.tenant_id)}</code>`
        + (same.length ? `<br><span>Aynı kiracı: ${same.map(esc).join(", ")} — onay bir kez verildiyse tekrar gerekmez.</span>`
          : `<br><span>Yeni kiracı: aşağıdaki bağlantıyı o kurumun Microsoft yöneticisine gönderin.</span>`);
      found.classList.add("ok");
      $("#h-sso-link").value = data.consent_url || "";
    } catch (err) {
      if (ssoAsked !== domain) return;
      found.innerHTML = `<i class="bi bi-exclamation-triangle-fill"></i> ${esc(err.message || "Bulunamadı")}`;
      found.classList.add("bad");
      $("#h-sso-link").value = "";
    }
    syncLdapFields();
  }
  hForm.elements.sso_domain.addEventListener("input", () => {
    clearTimeout(ssoTimer);
    ssoTimer = setTimeout(lookupSso, 700);
  });
  hForm.elements.sso_domain.addEventListener("change", lookupSso);
  $("#h-ldap-test").addEventListener("click", async () => {
    const out = $("#h-ldap-result");
    out.className = "c-sub";
    out.textContent = "Deneniyor…";
    try {
      const result = await api(`${API}/ldap-test`, {method: "POST", body: ldapBody()});
      out.className = result.ok ? "ok" : "bad";
      out.textContent = result.ok ? `Bağlantı tamam — ${result.message}` : `Bağlanılamadı — ${result.message}`;
      const f = hForm.elements;
      if (result.base_dn && !f.ldap_base_dn.value.trim()) {
        f.ldap_base_dn.value = result.base_dn;
        out.textContent += ` Arama kökü bulundu: ${result.base_dn}`;
      }
      // Sertifika sorununda ilgili kutular gelişmiş ayarlarda: açılsın.
      if (!result.ok && /sertifika/i.test(result.message || "")) $("#h-ldap-adv").open = true;
    } catch (error) {
      out.className = "bad";
      out.textContent = error.message;
    }
  });
  $("#h-ldap-user-test").addEventListener("click", async () => {
    const out = $("#h-ldap-user-result");
    const pass = $("#h-ldap-pass");
    out.className = "c-sub";
    out.textContent = "Dizine soruluyor…";
    try {
      const r = await api(`${API}/ldap-test`, {method: "POST",
        body: ldapBody({email: $("#h-ldap-email").value.trim(), password: pass.value})});
      out.className = r.ok ? "ok" : "bad";
      // Bulunan kullanıcı biçimi ve arama kökü kaydedilmek üzere kutulara yazılır.
      if (r.user_format) hForm.elements.ldap_user_format.value = r.user_format;
      if (r.base_dn && !hForm.elements.ldap_base_dn.value.trim()) hForm.elements.ldap_base_dn.value = r.base_dn;
      out.innerHTML = r.ok
        ? `<b>Giriş doğrulandı</b> — ${esc(r.display_name || "(ad yok)")}${r.mail ? ` · ${esc(r.mail)}` : ""}`
          + `<br><span>Dizine sorulan ad: <code>${esc(r.bind)}</code>${r.groups?.length ? ` · Gruplar: ${r.groups.slice(0, 8).map(esc).join(", ")}` : ""}</span>`
        : `<b>Olmadı</b> — ${esc(r.message)}${r.bind ? `<br><span>Dizine sorulan ad: <code>${esc(r.bind)}</code></span>` : ""}`;
    } catch (error) {
      out.className = "bad";
      out.textContent = error.message;
    } finally {
      pass.value = "";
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
      seat_unlimited: f.seat_unlimited.checked, quota_unlimited: f.quota_unlimited.checked,
      license_from: f.license_from.value || null,
      license_until: f.license_until.value || null, notes: f.notes.value, active: f.active.checked,
      audio_store: f.audio_store.checked, audio_manager: f.audio_manager.checked,
      login_mode: f.login_mode.value || null, ldap_url: f.ldap_url.value,
      ldap_user_format: f.ldap_user_format.value || (f.login_mode.value === "ldap" ? "{email}" : ""),
      ldap_base_dn: f.ldap_base_dn.value, ldap_group: f.ldap_group.value, ldap_ca_pem: f.ldap_ca_pem.value,
      ldap_tls_name: f.ldap_tls_name.value,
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
    if (button.dataset.act === "h-delete") {
      const doctors = state.doctors.filter((d) => d.hospital_id === h.id).length;
      const managers = state.managers.filter((m) => m.hospital_id === h.id).length;
      if (!confirm(`${h.name} KALICI olarak silinsin mi?\n\n${doctors} doktor ve ${managers} yönetici hesabı da silinir, açık oturumları kapanır.\nGörüşme kayıtları ve raporlar silinmez.\n\nBu geri alınamaz.`)) return;
      try {
        await api(`${API}/hospitals/${h.id}`, {method: "DELETE"});
        toast("Hastane silindi");
        await load();
      } catch (error) {
        toast(error.message, true);
      }
      return;
    }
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
    // Ses izni kademeleri: hastane saklamıyorsa/yöneticiye izin yoksa düğme hiç görünmez.
    const keeps = hospital ? hospital.audio_store !== false : true;
    for (const el of $$("[data-manager-audio]", form)) el.classList.toggle("hidden", !(keeps && hospital?.audio_manager !== false));
    for (const el of $$("[data-doctor-audio]", form)) el.classList.toggle("hidden", !(keeps && (ADMIN || state.canHear)));
    const mode = hospital?.login_mode || "password";
    const ldap = mode === "ldap" || mode === "microsoft";
    for (const el of $$("[data-ldap-label]", form)) {
      if (el.dataset.plainLabel === undefined) el.dataset.plainLabel = el.innerHTML;
      el.innerHTML = mode === "microsoft" ? (el.dataset.msLabel || el.dataset.ldapLabel)
        : ldap ? el.dataset.ldapLabel : el.dataset.plainLabel;
    }
    // Yönetici formu hep kurum e-postası ister (şifresiz); doktor formu hastanenin giriş türüne göre.
    const userField = form.id === "m-form" ? null : form.elements.username;
    if (userField) userField.placeholder = ldap ? `ayse.yilmaz@${hospital?.sso_domain || "hastane.com"}` : "ayse.yilmaz";
    for (const el of $$("[data-ldap-only]", form)) el.classList.toggle("hidden", !ldap);
    for (const el of $$("[data-password-only]", form)) el.classList.toggle("hidden", ldap);
    if (userField) userField.required = ldap;
  }
  for (const id of ["#d-form", "#d-bulk", "#m-form"].filter((sel) => $(sel))) {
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
      // Yalnız e-posta: ad soyad doktor COMED'e ilk girdiğinde COMED'den gelir.
      const audioRow = event.target.querySelector("[data-doctor-audio]");
      const created = await api(`${API}/doctors`, {method: "POST", body: {
        hospital_id: Number(f.hospital_id.value), email: f.email.value.trim(),
        ...(audioRow && !audioRow.classList.contains("hidden") ? {audio: f.audio.checked} : {}),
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

  // Ses izni anahtarı: doktor kendi görüşmelerinin sesini dinleyebilsin mi.
  $("#d-body").addEventListener("change", async (event) => {
    const box = event.target.closest('input[data-act="d-audio"]');
    if (!box) return;
    const d = state.doctors.find((item) => item.username === box.dataset.user);
    if (!d) return;
    box.disabled = true;
    try {
      await api(`${API}/doctors/${encodeURIComponent(d.username)}/audio`, {method: "POST", body: {allowed: box.checked}});
      d.audio_access = box.checked;
      toast(box.checked ? `${d.display_name} ses kayıtlarını dinleyebilir` : `${d.display_name} için ses kayıtları kapatıldı`);
    } catch (error) {
      box.checked = !box.checked;
      toast(error.message, true);
    } finally {
      box.disabled = false;
    }
  });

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
        if (d.active && !d.pending && !confirm(`${d.display_name} pasifleştirilsin mi? Panel, eklenti ve mobil oturumları hemen düşer; kayıtları kalır, sonra yeniden aktifleştirebilirsiniz.`)) return;
        await api(`${path}/active`, {method: "POST", body: {active: !d.active}});
        toast(d.pending ? "Hesap onaylandı" : d.active ? "Hesap pasifleştirildi" : "Hesap aktifleştirildi");
      }
      if (button.dataset.act === "d-delete") {
        if (!confirm(`${d.display_name} (${d.username}) KALICI olarak silinsin mi? Bu geri alınamaz. Görüşme kayıtları ve raporları silinmez.`)) return;
        await api(path, {method: "DELETE"});
        toast("Hesap silindi");
      }
      if (button.dataset.act === "d-reject") {
        if (!confirm(`${d.display_name} hesap isteği reddedilsin mi? Hesap kapalı kalır.`)) return;
        await api(`${path}/active`, {method: "POST", body: {active: false}});
        toast("İstek reddedildi");
      }
      if (button.dataset.act === "d-role") {
        const on = isManager(d);
        if (!confirm(on ? `${d.display_name} hastane yöneticiliğinden çıkarılsın mı? Doktor olarak çalışmaya devam eder.`
          : `${d.display_name} aynı zamanda hastane yöneticisi olsun mu? Aynı girişle "Hastane Yönetimi" sekmesini de görür.`)) return;
        await api(`${path}/manager`, {method: "POST", body: {manager: !on}});
        toast(on ? "Yöneticilik kaldırıldı" : "Yönetici yapıldı");
      }
      if (button.dataset.act === "d-unbind") {
        if (!confirm("Doktorun COMED eşleşmesi sıfırlansın mı? Doktor başka bir COMED kullanıcısıyla çalışacaksa gerekir; COMED'e bir sonraki girişinde yeniden öğrenilir.")) return;
        await api(`${path}/unbind-comed`, {method: "POST", body: {}});
        toast("COMED eşleşmesi sıfırlandı");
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
        <td>${m.active ? '<span class="c-badge ok">Aktif</span>' : '<span class="c-badge off" title="Giriş yapamaz">Pasif</span>'}</td>
        <td><div class="c-row-act">
          <button class="mini-btn" data-act="m-edit" data-user="${esc(m.username)}"><i class="bi bi-pencil"></i> Düzenle</button>
          <button class="mini-btn" data-act="m-toggle" data-user="${esc(m.username)}">${m.active ? "Pasifleştir" : "Aktifleştir"}</button>
          <button class="mini-btn danger icon-only" data-act="m-delete" data-user="${esc(m.username)}" title="Hesabı kalıcı sil" aria-label="Sil"><i class="bi bi-trash"></i></button>
        </div></td>
      </tr>`).join("") : '<tr><td colspan="6" class="c-empty">Hastane yöneticisi yok. "Yönetici ekle" ile açın.</td></tr>';
  }

  // Yönetici düzenle: ses izni (yalnız hastane izin veriyorsa) ve "doktor olarak da kullansın".
  function openManagerEdit(m) {
    const form = $("#m-edit");
    const hospital = state.hospitals.find((h) => h.id === m.hospital_id) || {};
    const isDoctor = state.doctors.some((d) => d.username === m.username);
    form.dataset.user = m.username;
    form.dataset.wasDoctor = isDoctor ? "1" : "";
    $("#m-edit-who").textContent = `${m.display_name} · ${m.username} · ${m.hospital_name}`;
    form.elements.doctor.checked = isDoctor;
    form.elements.audio.checked = m.audio_access !== false;
    form.querySelector("[data-manager-audio]").classList.toggle("hidden",
      !(hospital.audio_store !== false && hospital.audio_manager !== false));
    form.classList.remove("hidden");
    form.scrollIntoView({behavior: "smooth", block: "nearest"});
  }

  if ($("#m-edit")) {
    $("#m-edit").addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.target;
      const f = form.elements;
      const body = {doctor: f.doctor.checked};
      if (!form.querySelector("[data-manager-audio]").classList.contains("hidden")) body.audio = f.audio.checked;
      if (form.dataset.wasDoctor && !f.doctor.checked
        && !confirm("Doktor rolü kaldırılsın mı? Doktor hesabı silinir (görüşme kayıtları kalır); kişi yalnız yönetici olur.")) return;
      try {
        await api(`${API}/managers/${encodeURIComponent(form.dataset.user)}`, {method: "PUT", body});
        form.classList.add("hidden");
        toast("Yönetici güncellendi");
        await load();
      } catch (error) {
        toast(error.message, true);
      }
    });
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
      const target = state.hospitals.find((h) => String(h.id) === String(f.hospital_id.value));
      try {
        await api(`${API}/hospitals/${Number(f.hospital_id.value)}/managers`, {method: "POST", body: {
          username: f.username.value.trim().toLowerCase(), doctor: f.doctor.checked,
          audio: !event.target.querySelector("[data-manager-audio]").classList.contains("hidden") && f.audio.checked,
        }});
        event.target.reset();
        event.target.classList.add("hidden");
        toast(target?.login_mode === "ldap" ? "Yönetici eklendi; e-postası ve hastane şifresiyle girecek"
          : "Yönetici eklendi; kurum hesabıyla (Microsoft) girecek");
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
        if (button.dataset.act === "m-edit") return openManagerEdit(m);
        if (button.dataset.act === "m-toggle") {
          if (m.active && !confirm(`${m.display_name} pasifleştirilsin mi? Hastane paneli oturumu hemen düşer.`)) return;
          await api(`${path}/active`, {method: "POST", body: {active: !m.active}});
          toast(m.active ? "Hesap pasifleştirildi" : "Hesap aktifleştirildi");
        }
        if (button.dataset.act === "m-delete") {
          if (!confirm(`${m.display_name} (${m.username}) KALICI olarak silinsin mi? Bu geri alınamaz.`)) return;
          await api(path, {method: "DELETE"});
          toast("Hesap silindi");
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
    if ($("#pane-logins") && !$("#pane-logins").classList.contains("hidden")) await loadLogins();
    // Açık rapor okunurken liste yenilenip kapanmasın.
    if ($("#pane-reports") && !$("#pane-reports").classList.contains("hidden") && !reports.open) await loadReports();
  }
  $("#c-refresh").addEventListener("click", refreshAll);
  setInterval(() => {
    if (document.visibilityState === "visible") refreshAll();
  }, 20000);
  // Hastane paneli: sekme arka planda olsa da oturum 10 sn'de bir yoklanır;
  // hesap silinince/kapatılınca api() girişe döner.
  if (!ADMIN) setInterval(() => { api("/hastane/api/whoami").catch(() => {}); }, 10000);

  load();
})();
