window.ARP = {
  lang: localStorage.getItem("arp_lang") || "en",

  escapeHtml(v) {
    return String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  },

  async api(path, options = {}) {
    const tokenKey = options.tokenKey || "arp_token";
    const token = localStorage.getItem(tokenKey) || "";
    const headers = new Headers(options.headers || {});
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const resp = await fetch(path, { ...options, headers });
    const ct = resp.headers.get("content-type") || "";
    const data = ct.includes("application/json") ? await resp.json() : await resp.text();
    if (!resp.ok) {
      const msg = typeof data === "object" ? data.detail || data.error || resp.statusText : data;
      throw new Error(msg || `HTTP ${resp.status}`);
    }
    return data;
  },

  showAlert(elId, msg, kind = "ok") {
    const el = document.getElementById(elId);
    if (!el) return;
    el.textContent = msg;
    el.className = `alert ${kind}`;
    el.classList.remove("hidden");
  },

  applyI18n(dict) {
    const cur = dict[this.lang] || dict.en;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.dataset.i18n;
      if (cur && cur[k]) el.textContent = cur[k];
    });
    const btn = document.getElementById("langToggleBtn");
    if (btn) btn.textContent = this.lang === "hi" ? "English" : "हिंदी";
  },

  toggleLang(dict) {
    this.lang = this.lang === "hi" ? "en" : "hi";
    localStorage.setItem("arp_lang", this.lang);
    this.applyI18n(dict);
  },
};
