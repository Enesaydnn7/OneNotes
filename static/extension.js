/* OneNotes Eklenti Ayarları (/admin/eklenti): eklentinin çalıştığı COMED
   adresleri ve doktorların eklenti sürümleri. Liste sunucuda durur; eklenti
   onu bridge/config ile alır, mağazaya yeni paket gerekmez. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const API = "/admin/api/eklenti";
  const state = {sites: [], versions: [], package: {}};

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
      location.href = "/admin/login";
      throw new Error("Oturum sona erdi");
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || `İşlem başarısız (${response.status})`);
    return payload;
  }

  const fmtDate = (value) => value ? String(value).replace("T", " ").slice(0, 16) : "—";
  // "4.1.10" > "4.1.9": parçaları sayı olarak karşılaştır
  const versionKey = (v) => String(v || "").split(".").map((n) => Number(n) || 0);
  function older(a, b) {
    const x = versionKey(a);
    const y = versionKey(b);
    for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
      if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0);
    }
    return false;
  }

  function render() {
    const pkg = state.package;
    $("#x-version").textContent = pkg.version ? `v${pkg.version}` : "–";
    $("#x-zip").textContent = pkg.zip || "–";
    $("#x-store").href = pkg.store_url || "#";
    $("#x-active").textContent = state.sites.filter((s) => s.active).length;
    const seen = state.versions.filter((d) => d.extension_version);
    $("#x-current").textContent = `${seen.filter((d) => !older(d.extension_version, pkg.version)).length} / ${state.versions.length}`;

    $("#x-sites").innerHTML = state.sites.length ? state.sites.map((s) => `
      <tr class="${s.active ? "" : "off"}">
        <td><div class="c-name">${esc(s.label)}</div><div class="c-sub c-mono">${esc(s.host)}</div></td>
        <td class="c-mono">${esc(s.web_base)}</td>
        <td class="c-mono">${esc(s.api_host || "—")}</td>
        <td>${s.active ? '<span class="c-badge ok">Etkin</span>' : '<span class="c-badge off">Kapalı</span>'}</td>
        <td><div class="c-row-act">
          <button class="mini-btn" data-act="toggle" data-id="${s.id}">${s.active ? "Kapat" : "Aç"}</button>
          <button class="mini-btn" data-act="edit" data-id="${s.id}"><i class="bi bi-pencil"></i> Düzenle</button>
          <button class="mini-btn" data-act="delete" data-id="${s.id}"><i class="bi bi-trash"></i></button>
        </div></td>
      </tr>`).join("")
      : '<tr><td colspan="5" class="c-empty">Henüz adres yok. Eklenti hiçbir COMED\'de çalışmaz; "Adres ekle" ile başlayın.</td></tr>';

    $("#x-versions").innerHTML = state.versions.length ? state.versions.map((d) => {
      const v = d.extension_version;
      const badge = !v ? '<span class="c-badge off">Bildirmedi</span>'
        : older(v, pkg.version) ? `<span class="c-badge warn">v${esc(v)} · eski</span>`
          : `<span class="c-badge ok">v${esc(v)}</span>`;
      return `<tr><td><div class="c-name">${esc(d.display_name)}</div><div class="c-sub c-mono">${esc(d.username)}</div></td>
        <td>${esc(d.hospital_name || "—")}</td><td>${badge}</td><td>${fmtDate(d.extension_seen_at)}</td></tr>`;
    }).join("") : '<tr><td colspan="4" class="c-empty">Doktor yok.</td></tr>';
  }

  async function load() {
    try {
      Object.assign(state, await api(API));
      render();
    } catch (error) {
      toast(error.message, true);
    }
  }

  const form = $("#x-form");
  function openForm(site = null) {
    form.reset();
    $("#x-form-title").textContent = site ? `${site.label} — düzenle` : "Yeni COMED adresi";
    form.elements.id.value = site ? site.id : "";
    if (site) {
      form.elements.label.value = site.label;
      form.elements.web_base.value = site.web_base;
      form.elements.api_base.value = site.api_base;
      form.elements.active.checked = site.active;
    }
    form.classList.remove("hidden");
    form.elements.web_base.focus();
  }

  const bodyOf = (site, active = site.active) => ({
    label: site.label, web_base: site.web_base, api_base: site.api_base, active,
  });

  $("#x-add").addEventListener("click", () => openForm());
  $("#x-cancel").addEventListener("click", () => form.classList.add("hidden"));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = form.elements.id.value;
    const body = {label: form.elements.label.value, web_base: form.elements.web_base.value,
      api_base: form.elements.api_base.value, active: form.elements.active.checked};
    try {
      await api(id ? `${API}/sites/${id}` : `${API}/sites`, {method: id ? "PUT" : "POST", body});
      form.classList.add("hidden");
      toast(id ? "Adres güncellendi" : "Adres eklendi");
      load();
    } catch (error) {
      toast(error.message, true);
    }
  });

  $("#x-sites").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const site = state.sites.find((s) => s.id === Number(button.dataset.id));
    if (!site) return;
    try {
      if (button.dataset.act === "edit") return openForm(site);
      if (button.dataset.act === "toggle") {
        await api(`${API}/sites/${site.id}`, {method: "PUT", body: bodyOf(site, !site.active)});
        toast(site.active ? "Adres kapatıldı; eklenti orada çalışmayacak" : "Adres açıldı");
      }
      if (button.dataset.act === "delete") {
        if (!confirm(`${site.label} (${site.host}) listeden silinsin mi? Eklenti bu adreste çalışmayı bırakır.`)) return;
        await api(`${API}/sites/${site.id}`, {method: "DELETE"});
        toast("Adres silindi");
      }
      load();
    } catch (error) {
      toast(error.message, true);
    }
  });

  load();
})();
