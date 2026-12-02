let currentState = null;
let currentLang = "en";

const I18N = {
  en: {
    tabDashboard: "Dashboard & Queue",
    tabSettings: "Printers, UPI & Rates",
    tabPoster: "QR Poster & Plans",
    tabLogin: "Shop Login",
    tabAbout: "About & Licenses",
    activityLabel: "Activity:",
    todayOrders: "Today Orders",
    todayPages: "Total Pages",
    bwColor: "B&W / Color",
    todayEarnings: "Today Earnings",
    recentQueue: "Recent & Pending Print Jobs",
  },
  hi: {
    tabDashboard: "डैशबोर्ड और कतार",
    tabSettings: "प्रिंटर, UPI और रेट",
    tabPoster: "QR पोस्टर और प्लान",
    tabLogin: "दुकान लॉगिन",
    tabAbout: "जानकारी और लाइसेंस",
    activityLabel: "गतिविधि:",
    todayOrders: "आज के ऑर्डर",
    todayPages: "कुल पेज",
    bwColor: "B&W / कलर",
    todayEarnings: "आज की कमाई",
    recentQueue: "हाल के और पेंडिंग प्रिंट जॉब",
  },
};

function api() {
  return window.pywebview && window.pywebview.api;
}

function showToast(msg, kind = "ok") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `banner ${kind}`;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 5000);
}

function switchTab(name) {
  document.querySelectorAll(".tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === name);
  });
  document.querySelectorAll("main > section").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `tab-${name}`);
  });
  if (name === "poster") loadPlans();
  if (name === "about") loadAbout();
}

function applyLang(lang) {
  currentLang = lang === "hi" ? "hi" : "en";
  document.getElementById("langBtn").textContent = currentLang === "hi" ? "English" : "हिंदी";
  const dict = I18N[currentLang];
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const k = el.dataset.i18n;
    if (dict[k]) el.textContent = dict[k];
  });
}

function applyTheme(theme) {
  const isLight = theme === "light";
  document.body.classList.toggle("light", isLight);
  document.getElementById("themeBtn").textContent = isLight ? "Dark" : "Light";
}

function populatePrinterSelect(id, printers, selected, allowBlank = false, details = []) {
  const sel = document.getElementById(id);
  const previous = sel.value;
  const unsaved = sel.dataset.savedValue !== undefined && previous !== sel.dataset.savedValue;
  sel.innerHTML = "";
  if (allowBlank) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "(Use Default Printer)";
    sel.appendChild(opt);
  }
  printers.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p;
    const detail = details.find((item) => item.name === p);
    opt.textContent = detail ? `${p} — ${detail.isReady ? "Ready" : detail.reason}${detail.isVirtual ? " (virtual)" : ""}` : p;
    sel.appendChild(opt);
  });
  const choice = unsaved ? previous : (selected || (allowBlank ? "" : printers[0] || ""));
  if (choice && !printers.includes(choice)) {
    const missing = document.createElement("option");
    missing.value = choice;
    missing.textContent = `${choice} — Not installed`;
    sel.appendChild(missing);
  }
  sel.value = choice;
  sel.dataset.savedValue = selected || "";
}

function renderPrinterDiscovery(details, health) {
  const panel = document.getElementById("printerDiscovery");
  panel.replaceChildren();
  const physical = details.filter((p) => !p.isVirtual);
  if (!physical.length) {
    panel.textContent = "No physical printer found. Connect/install it in Windows Settings → Printers & scanners, then refresh. Virtual PDF/Fax queues cannot print paper.";
    return;
  }
  physical.forEach((p) => {
    const row = document.createElement("div");
    row.textContent = `${p.isReady ? "● Ready" : "● Needs attention"} — ${p.name}${p.isDefault ? " (Windows default)" : ""}${p.isReady ? "" : `: ${p.reason}`}`;
    panel.appendChild(row);
  });
  if (health && !health.isReady) {
    const row = document.createElement("div");
    row.textContent = `Selected printer: ${health.reason}`;
    panel.appendChild(row);
  }
}

function renderOrders(orders) {
  const tbody = document.getElementById("ordersBody");
  tbody.innerHTML = "";
  if (!orders || !orders.length) {
    tbody.innerHTML = '<tr><td colspan="7" style="color:var(--muted);">No orders yet.</td></tr>';
    return;
  }
  orders.forEach((o) => {
    const tr = document.createElement("tr");
    const opts = `${o.copies}x • ${o.color_mode} • ${o.duplex_mode || "simplex"} • ${o.paper_size || "A4"}`;
    const actions = [];
    if (o.status === "PENDING") {
      actions.push(`<button class="sm primary" onclick="approvePrint(${o.db_id})">Paid & Print</button>`);
    }
    if (o.status === "ON_HOLD") {
      actions.push(`<button class="sm primary" onclick="resumeOrder(${o.db_id})">Resume</button>`);
    }
    actions.push(`<button class="sm" onclick="openFile(${o.db_id})">Open</button>`);
    actions.push(`<button class="sm" onclick="reprintOrder(${o.db_id})">Reprint</button>`);
    tr.innerHTML = `
      <td><strong>${escapeHtml(o.order_code)}</strong><br><small style="color:var(--muted)">${escapeHtml(o.time_str || "")}</small></td>
      <td>${escapeHtml(o.filename)}<br><small style="color:var(--muted)">${o.total_pages}p</small></td>
      <td>${escapeHtml(opts)}</td>
      <td>₹${Number(o.amount || 0).toFixed(2)}</td>
      <td><span class="badge">${escapeHtml(o.payment_mode || "ONLINE")}</span></td>
      <td><span class="badge ${escapeHtml(o.status)}">${escapeHtml(o.status)}</span>${o.hold_reason ? `<br><small>${escapeHtml(o.hold_reason)}</small>` : ""}</td>
      <td><div class="row">${actions.join("")}</div></td>
    `;
    tbody.appendChild(tr);
  });
}

function escapeHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// A status poll can update the saved address, but must preserve an in-progress edit.
function syncServerUrl(id, savedUrl) {
  const field = document.getElementById(id);
  if (field.dataset.savedUrl === undefined || field.value === field.dataset.savedUrl) {
    field.value = savedUrl;
  }
  field.dataset.savedUrl = savedUrl;
}

function renderState(data) {
  currentState = data;
  applyTheme(data.theme);
  applyLang(data.lang);

  document.getElementById("shopTitle").textContent = data.shopName || "Ankit Roy Print Agent";
  document.getElementById("statusLine").textContent = data.statusMessage || "";
  document.getElementById("activityText").textContent = data.currentActivity || "";
  document.getElementById("hdrShopId").textContent = data.shopId || "-";
  document.getElementById("hdrMachineId").textContent = data.machineId || "-";
  document.getElementById("expiryOut").textContent = data.expiryDate || "Active";

  const badge = document.getElementById("statusBadge");
  badge.textContent = data.status;
  badge.className = "pill " + (data.status === "ONLINE" ? "ok" : data.status === "SERVER_WARMING" ? "warn" : "err");

  const wsBadge = document.getElementById("wsBadge");
  wsBadge.textContent = data.wsConnected ? "Live WS" : "Polling";
  wsBadge.className = "pill " + (data.wsConnected ? "ok" : "");

  document.getElementById("pauseBtn").textContent = data.paused ? "Resume" : "Pause";

  const pBanner = document.getElementById("printerBanner");
  if (data.printerHealth && !data.printerHealth.isReady) {
    pBanner.textContent = `Printer Alert (${data.printerHealth.name}): ${data.printerHealth.reason}`;
    pBanner.classList.remove("hidden");
  } else {
    pBanner.classList.add("hidden");
  }

  const st = data.localStats || {};
  document.getElementById("stOrders").textContent = st.todayOrders || 0;
  document.getElementById("stPages").textContent = st.todayPages || 0;
  document.getElementById("stSplit").textContent = `${st.todayBw || 0} / ${st.todayColor || 0}`;
  document.getElementById("stEarn").textContent = `₹${Number(st.todayEarnings || 0).toFixed(2)}`;

  renderPrinterDiscovery(data.printerDetails || [], data.printerHealth);
  populatePrinterSelect("selPrinter", data.printers || [], data.config.selectedPrinter, false, data.printerDetails || []);
  populatePrinterSelect("selPrinterBw", data.printers || [], data.config.printerBw, true, data.printerDetails || []);
  populatePrinterSelect("selPrinterColor", data.printers || [], data.config.printerColor, true, data.printerDetails || []);
  populatePrinterSelect("selPrinterA3", data.printers || [], data.config.printerA3, true, data.printerDetails || []);

  document.getElementById("chkSound").checked = !!data.soundEnabled;
  document.getElementById("chkTray").checked = !!data.minimizeToTray;
  document.getElementById("inpRateBw").value = data.rateBw ?? 5;
  document.getElementById("inpRateColor").value = data.rateColor ?? 10;
  document.getElementById("inpDuplexDisc").value = data.config.duplexDiscount ?? 0;
  document.getElementById("inpUpiId").value = data.upiId || "";
  document.getElementById("inpUpiName").value = data.upiName || "";
  syncServerUrl("inpServerUrl", data.serverUrl || "");
  syncServerUrl("loginServerUrl", data.serverUrl || "");

  renderOrders(data.recentOrders || []);
  if (!data.shopId && document.querySelector(".tab.active").dataset.tab === "dashboard") {
    switchTab("login");
  }
}

async function refreshData() {
  if (!api()) return;
  const data = await api().get_init_data();
  renderState(data);
}

async function refreshPrinters() {
  await refreshData();
  showToast("Windows printer list refreshed.");
}

async function manualSync() {
  const data = await api().manual_refresh();
  renderState(data);
  showToast("Synced with cloud server.");
}

async function togglePause() {
  const res = await api().toggle_pause();
  document.getElementById("pauseBtn").textContent = res.paused ? "Resume" : "Pause";
  document.getElementById("activityText").textContent = res.currentActivity;
}

async function toggleTheme() {
  const next = document.body.classList.contains("light") ? "dark" : "light";
  await api().set_theme(next);
  applyTheme(next);
}

async function toggleLang() {
  const next = currentLang === "hi" ? "en" : "hi";
  await api().set_language(next);
  applyLang(next);
}

async function loginMobile() {
  const res = await api().login_mobile_password(
    document.getElementById("loginPhone").value,
    document.getElementById("loginPassword").value,
    document.getElementById("loginServerUrl").value
  );
  showToast(res.message, res.success ? "ok" : "err");
  if (res.success) {
    await refreshData();
    switchTab("dashboard");
  }
}

async function loginToken() {
  const res = await api().login_token_shopid(
    document.getElementById("tokShopId").value,
    document.getElementById("tokSecret").value,
    document.getElementById("loginServerUrl").value
  );
  showToast(res.message, res.success ? "ok" : "err");
  if (res.success) {
    await refreshData();
    switchTab("dashboard");
  }
}

async function saveSettings() {
  const payload = {
    selectedPrinter: document.getElementById("selPrinter").value,
    printerBw: document.getElementById("selPrinterBw").value,
    printerColor: document.getElementById("selPrinterColor").value,
    printerA3: document.getElementById("selPrinterA3").value,
    soundEnabled: document.getElementById("chkSound").checked,
    minimizeToTray: document.getElementById("chkTray").checked,
    rateBw: document.getElementById("inpRateBw").value,
    rateColor: document.getElementById("inpRateColor").value,
    duplexDiscount: document.getElementById("inpDuplexDisc").value,
    upiId: document.getElementById("inpUpiId").value,
    upiName: document.getElementById("inpUpiName").value,
    serverUrl: document.getElementById("inpServerUrl").value,
    agentToken: document.getElementById("inpNewToken").value,
  };
  const res = await api().save_settings_full(payload);
  showToast(res.message, res.success ? "ok" : "err");
  document.getElementById("inpNewToken").value = "";
  await refreshData();
}

async function searchOrders() {
  const q = document.getElementById("searchInput").value;
  const list = await api().search_orders(q);
  renderOrders(list);
}

async function loadRangeStats() {
  const f = document.getElementById("fromDate").value;
  const t = document.getElementById("toDate").value;
  if (!f || !t) return showToast("Select both From and To dates.", "warn");
  const s = await api().get_custom_date_stats(f, t);
  document.getElementById("rangeStatsOut").textContent =
    `Range (${f} to ${t}): ${s.orders} orders | ${s.pages} pages (B&W ${s.bw}, Color ${s.color}) | ₹${Number(s.earnings || 0).toFixed(2)}`;
}

async function reprintOrder(id) {
  const res = await api().reprint_order(id);
  showToast(res.message, res.success ? "ok" : "err");
}

async function openFile(id) {
  const res = await api().open_order_file(id);
  if (!res.success) showToast(res.message, "err");
}

async function approvePrint(id) {
  const res = await api().update_order_status(id, "QUEUED");
  showToast(res.message, res.success ? "ok" : "err");
  await reprintOrder(id);
  await api().update_order_status(id, "COMPLETED");
  await refreshData();
}

async function resumeOrder(id) {
  const res = await api().resume_held_order(id);
  showToast(res.message, res.success ? "ok" : "err");
  await refreshData();
}

async function downloadQrPoster() {
  const res = await api().generate_and_download_qr_pdf();
  showToast(res.message, res.success ? "ok" : "err");
}

async function printQrPoster() {
  const res = await api().direct_print_qr_poster();
  showToast(res.message, res.success ? "ok" : "err");
}

async function loadPlans() {
  const plans = await api().fetch_plans();
  const root = document.getElementById("plansList");
  root.innerHTML = plans
    .map(
      (p) =>
        `<div class="banner"><div><strong>${escapeHtml(p.name)}</strong> (${p.days} days)</div><strong>₹${p.price}</strong></div>`
    )
    .join("");
}

async function loadAbout() {
  const info = await api().get_about_info();
  document.getElementById("aboutVer").textContent = `v${info.version}`;
  document.getElementById("licenseBox").textContent = info.sumatraLicense;
}

async function checkUpdates() {
  const res = await api().check_for_updates();
  document.getElementById("updateOut").textContent = res.updateAvailable
    ? `New version v${res.latestVersion} available!`
    : res.error || `Up to date (v${res.currentVersion}).`;
}

async function copyDiagnostics() {
  const res = await api().get_diagnostics();
  if (!res || !res.diagnostics) return showToast("Diagnostics unavailable.", "err");
  try {
    await navigator.clipboard.writeText(res.diagnostics);
    showToast("Sanitized diagnostics copied to clipboard!", "ok");
  } catch (_e) {
    showToast("Diagnostics ready in About panel.", "warn");
  }
}

window.addEventListener("pywebviewready", () => {
  refreshData();
  setInterval(refreshData, 5000);
});
