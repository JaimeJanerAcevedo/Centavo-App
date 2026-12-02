/* Centavo Frontend SPA — connects independently to the 5 microservices */

const CONFIG = window.CENTAVO_CONFIG || {
  auth: "http://127.0.0.1:8001",
  transactions: "http://127.0.0.1:8002",
  budgets: "http://127.0.0.1:8003",
  notifications: "http://127.0.0.1:8004",
  reports: "http://127.0.0.1:8005",
};

const PALETTE = [
  "#10b981", "#38bdf8", "#f59e0b", "#f43f5e",
  "#a78bfa", "#fb923c", "#2dd4bf", "#e879f9", "#94a3b8",
];

const CURRENCY_SYMBOLS = {
  USD: "$", EUR: "€", MXN: "$", COP: "$", ARS: "$", CLP: "$", PEN: "S/", BRL: "R$",
};

const MONTH_NAMES = [
  "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
  "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
];

const state = {
  token: localStorage.getItem("centavo_token") || "",
  user: null,
  month: new Date().toISOString().slice(0, 7),
  view: "dashboard",
  categories: { expense: [], income: [] },
  transactions: [],
  summary: null,
  budgetsData: null,
  alertsData: null,
  reportData: null,
  reportHistory: [],
};

function $(id) {
  return document.getElementById(id);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmtMoney(amount) {
  const sym = CURRENCY_SYMBOLS[state.user?.currency || "USD"] || "$";
  const num = Number(amount || 0);
  const sign = num < 0 ? "-" : "";
  return `${sign}${sym}${Math.abs(num).toLocaleString("es-ES", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatMonthLabel(ym) {
  const [y, m] = ym.split("-").map(Number);
  return `${MONTH_NAMES[(m || 1) - 1]} ${y}`;
}

function shiftMonth(ym, delta) {
  const [y, m] = ym.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

let toastTimer = null;
function showToast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
}

async function apiFetch(serviceKey, path, options = {}) {
  const url = `${CONFIG[serviceKey]}${path}`;
  const headers = { ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(url, { ...options, headers });
  if (resp.status === 401 && serviceKey !== "auth") {
    logout();
    throw new Error("Sesión expirada");
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `Error HTTP ${resp.status}`);
  }
  return data;
}

/* ---------------- AUTH ---------------- */

function setAuthError(msg) {
  const el = $("auth-error");
  if (!msg) {
    el.classList.add("hidden");
    el.textContent = "";
  } else {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
}

async function handleLogin(email, password) {
  setAuthError("");
  try {
    const res = await apiFetch("auth", "/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    state.token = res.token;
    state.user = res.user;
    localStorage.setItem("centavo_token", res.token);
    await enterApp();
  } catch (err) {
    setAuthError(err.message);
  }
}

async function handleRegister(e) {
  e.preventDefault();
  setAuthError("");
  try {
    const res = await apiFetch("auth", "/auth/register", {
      method: "POST",
      body: JSON.stringify({
        name: $("reg-name").value.trim(),
        email: $("reg-email").value.trim(),
        password: $("reg-password").value,
        currency: $("reg-currency").value,
      }),
    });
    state.token = res.token;
    state.user = res.user;
    localStorage.setItem("centavo_token", res.token);
    await enterApp();
    showToast("¡Cuenta creada con éxito!");
  } catch (err) {
    setAuthError(err.message);
  }
}

function logout() {
  state.token = "";
  state.user = null;
  localStorage.removeItem("centavo_token");
  $("app-shell").classList.add("hidden");
  $("auth-screen").classList.remove("hidden");
}

/* ---------------- MICROSERVICES HEALTH ---------------- */

async function checkServicesHealth() {
  const services = [
    ["auth", "auth-service :8001"],
    ["transactions", "transactions :8002"],
    ["budgets", "budgets :8003"],
    ["notifications", "notifications :8004"],
    ["reports", "reports :8005"],
  ];
  const list = $("services-health-list");
  const results = await Promise.all(
    services.map(async ([key, label]) => {
      try {
        const resp = await fetch(`${CONFIG[key]}/health`);
        return { label, ok: resp.ok };
      } catch {
        return { label, ok: false };
      }
    })
  );
  list.innerHTML = results
    .map(
      (s) =>
        `<li class="service-dot-row"><span><span class="dot ${s.ok ? "ok" : "down"}"></span>${s.label}</span><span>${
          s.ok ? "ON" : "OFF"
        }</span></li>`
    )
    .join("");
}

/* ---------------- DATA LOADING ---------------- */

async function loadCategories() {
  try {
    state.categories = await apiFetch("transactions", "/transactions/categories");
  } catch {
    state.categories = {
      expense: ["Alimentación", "Transporte", "Vivienda", "Servicios", "Entretenimiento", "Salud", "Compras", "Educación", "Otros"],
      income: ["Salario", "Freelance", "Inversiones", "Otros Ingresos"],
    };
  }
  populateCategorySelects();
}

function populateCategorySelects() {
  const txType = $("tx-type").value;
  const cats = txType === "income" ? state.categories.income : state.categories.expense;
  $("tx-category").innerHTML =
    `<option value="auto">✨ Automática</option>` +
    cats.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");

  const allCats = [...state.categories.expense, ...state.categories.income];
  const curFilter = $("filter-category").value || "ALL";
  $("filter-category").innerHTML =
    `<option value="ALL">Todas las categorías</option>` +
    allCats.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
  $("filter-category").value = curFilter;

  $("budget-category").innerHTML =
    `<option value="TOTAL">Presupuesto General Mensual (TOTAL)</option>` +
    state.categories.expense.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
}

async function refreshAllData() {
  $("current-month-label").textContent = formatMonthLabel(state.month);

  const search = encodeURIComponent($("filter-search")?.value.trim() || "");
  const fType = encodeURIComponent($("filter-type")?.value || "");
  const fCat = encodeURIComponent($("filter-category")?.value || "ALL");

  const [summary, txRes, budgetsRes, alertsRes] = await Promise.all([
    apiFetch("transactions", `/transactions/summary?month=${state.month}`),
    apiFetch("transactions", `/transactions?month=${state.month}&type=${fType}&category=${fCat}&search=${search}`),
    apiFetch("budgets", `/budgets?month=${state.month}`),
    apiFetch("notifications", `/notifications?month=${state.month}`),
  ]);

  state.summary = summary;
  state.transactions = txRes.transactions || [];
  state.budgetsData = budgetsRes;
  state.alertsData = alertsRes;

  // Show "Cargar datos de ejemplo" button if month has zero transactions
  $("btn-seed-demo").classList.toggle("hidden", (summary.transaction_count || 0) > 0);

  renderAlertBanner();
  renderDashboard();
  renderTransactions();
  renderBudgets();
  renderAlerts();

  if (state.view === "reports") {
    await refreshReports();
  }
}

async function refreshReports() {
  const [monthly, history] = await Promise.all([
    apiFetch("reports", `/reports/monthly?month=${state.month}`),
    apiFetch("reports", `/reports/history`),
  ]);
  state.reportData = monthly.report;
  state.reportHistory = history.history || [];
  renderReports();
}

async function loadNotificationPrefs() {
  try {
    const res = await apiFetch("notifications", "/notifications/preferences");
    const p = res.preferences;
    $("pref-warning").checked = !!p.warning_enabled;
    $("pref-exceeded").checked = !!p.exceeded_enabled;
    $("pref-digest").checked = !!p.digest_enabled;
  } catch {
    // ignore
  }
}

/* ---------------- RENDERING ---------------- */

function renderAlertBanner() {
  const alerts = state.alertsData?.alerts || [];
  const unread = state.alertsData?.unread_count || 0;

  const badge = $("nav-alerts-badge");
  badge.textContent = String(unread);
  badge.classList.toggle("hidden", unread === 0);

  const banner = $("overspend-banner");
  const activeUnread = alerts.filter((a) => !a.is_read);
  if (activeUnread.length === 0) {
    banner.classList.add("hidden");
    return;
  }
  const top = activeUnread.find((a) => a.severity === "exceeded") || activeUnread[0];
  banner.classList.toggle("warning", top.severity !== "exceeded");
  banner.classList.remove("hidden");
  banner.innerHTML = `
    <div>
      <strong>${escapeHtml(top.title)}:</strong> ${escapeHtml(top.message)}
    </div>
    <button class="btn btn-ghost btn-sm" id="banner-goto-alerts" type="button">Ver alertas (${activeUnread.length})</button>
  `;
  $("banner-goto-alerts").onclick = () => switchView("alerts");
}

function renderDashboard() {
  const s = state.summary || { total_income: 0, total_expense: 0, balance: 0, transaction_count: 0, by_category: [] };
  const bs = state.budgetsData?.summary || { total_budgeted: 0, overall_percentage: 0, exceeded_count: 0 };

  $("kpi-balance").textContent = fmtMoney(s.balance);
  $("kpi-balance").className = `kpi-value ${s.balance >= 0 ? "text-emerald" : "text-coral"}`;
  $("kpi-income").textContent = fmtMoney(s.total_income);
  $("kpi-expense").textContent = fmtMoney(s.total_expense);
  $("kpi-tx-count").textContent = `${s.transaction_count} movimiento${s.transaction_count === 1 ? "" : "s"}`;

  $("kpi-budget-pct").textContent = bs.total_budgeted > 0 ? `${bs.overall_percentage}%` : "—";
  $("kpi-budget-pct").className = `kpi-value ${
    bs.overall_percentage > 100 ? "text-coral" : bs.overall_percentage >= 80 ? "text-amber" : ""
  }`;
  $("kpi-budget-sub").textContent =
    bs.total_budgeted > 0
      ? `${fmtMoney(bs.total_spent)} de ${fmtMoney(bs.total_budgeted)}`
      : "Configura tu primer presupuesto";

  renderDonutChart(s.by_category || [], s.total_expense || 0);
  renderDashboardBudgets(state.budgetsData?.budgets || []);

  const tbody = $("dashboard-recent-tbody");
  const recent = state.transactions.slice(0, 6);
  if (recent.length === 0) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty-state">No hay movimientos registrados este mes.</td></tr>`;
  } else {
    tbody.innerHTML = recent
      .map(
        (tx) => `
      <tr>
        <td class="muted">${escapeHtml(tx.date)}</td>
        <td><strong>${escapeHtml(tx.description)}</strong></td>
        <td><span class="pill pill-muted">${escapeHtml(tx.category)}</span></td>
        <td class="right ${tx.type === "income" ? "text-emerald" : "text-coral"}">
          <strong>${tx.type === "income" ? "+" : "-"}${fmtMoney(tx.amount)}</strong>
        </td>
      </tr>`
      )
      .join("");
  }
}

function renderDonutChart(byCategory, totalExpense) {
  const container = $("donut-chart-container");
  if (!byCategory.length || totalExpense <= 0) {
    container.innerHTML = `<div class="empty-state" style="width:100%">Registra gastos para ver el gráfico por categoría.</div>`;
    return;
  }

  const radius = 64;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;

  const circles = byCategory
    .map((item, idx) => {
      const fraction = item.total / totalExpense;
      const dash = fraction * circumference;
      const color = PALETTE[idx % PALETTE.length];
      const seg = `<circle cx="85" cy="85" r="${radius}" fill="transparent" stroke="${color}" stroke-width="22" stroke-dasharray="${dash} ${
        circumference - dash
      }" stroke-dashoffset="${-offset}" transform="rotate(-90 85 85)" />`;
      offset += dash;
      return seg;
    })
    .join("");

  const legend = byCategory
    .slice(0, 6)
    .map(
      (item, idx) => `
      <div class="legend-row">
        <div class="legend-left">
          <span class="legend-swatch" style="background:${PALETTE[idx % PALETTE.length]}"></span>
          <span>${escapeHtml(item.category)}</span>
        </div>
        <span><strong>${fmtMoney(item.total)}</strong> <span class="muted small">(${item.percentage}%)</span></span>
      </div>`
    )
    .join("");

  container.innerHTML = `
    <svg class="donut-svg" viewBox="0 0 170 170">
      <circle cx="85" cy="85" r="${radius}" fill="transparent" stroke="rgba(148,163,184,0.12)" stroke-width="22" />
      ${circles}
      <text x="85" y="81" text-anchor="middle" fill="#94a3b8" font-size="11">Total</text>
      <text x="85" y="100" text-anchor="middle" fill="#f1f5f9" font-size="14" font-weight="700">${escapeHtml(
        fmtMoney(totalExpense)
      )}</text>
    </svg>
    <div class="donut-legend">${legend}</div>
  `;
}

function renderDashboardBudgets(budgets) {
  const el = $("dashboard-budgets-list");
  if (!budgets.length) {
    el.innerHTML = `<div class="empty-state">Aún no tienes presupuestos para este mes.</div>`;
    return;
  }
  el.innerHTML = budgets
    .slice(0, 5)
    .map((b) => {
      const label = b.category === "TOTAL" ? "Presupuesto General" : b.category;
      const pctWidth = Math.min(100, b.percentage);
      return `
      <div class="budget-bar-item">
        <div class="budget-bar-top">
          <span><strong>${escapeHtml(label)}</strong></span>
          <span>${fmtMoney(b.spent)} / ${fmtMoney(b.limit_amount)} <span class="muted">(${b.percentage}%)</span></span>
        </div>
        <div class="progress-track">
          <div class="progress-fill ${b.status}" style="width:${pctWidth}%"></div>
        </div>
      </div>`;
    })
    .join("");
}

function renderTransactions() {
  const tbody = $("transactions-tbody");
  if (!state.transactions.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No hay movimientos que coincidan con el filtro.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.transactions
    .map(
      (tx) => `
    <tr>
      <td class="muted">${escapeHtml(tx.date)}</td>
      <td>
        <div><strong>${escapeHtml(tx.description)}</strong></div>
        ${tx.notes ? `<div class="muted small">${escapeHtml(tx.notes)}</div>` : ""}
      </td>
      <td>
        <span class="pill pill-muted">${escapeHtml(tx.category)}</span>
        ${tx.auto_categorized ? `<span class="pill pill-auto" title="Categorizado automáticamente">auto</span>` : ""}
      </td>
      <td class="right ${tx.type === "income" ? "text-emerald" : "text-coral"}">
        <strong>${tx.type === "income" ? "+" : "-"}${fmtMoney(tx.amount)}</strong>
      </td>
      <td class="right">
        <button class="btn btn-ghost btn-sm" onclick="startEditTx(${tx.id})" type="button">Editar</button>
        <button class="btn btn-danger-ghost btn-sm" onclick="deleteTx(${tx.id})" type="button">Borrar</button>
      </td>
    </tr>`
    )
    .join("");
}

function renderBudgets() {
  const grid = $("budgets-grid");
  const budgets = state.budgetsData?.budgets || [];
  if (!budgets.length) {
    grid.innerHTML = `<div class="card empty-state" style="grid-column:1/-1">No hay presupuestos configurados para ${formatMonthLabel(
      state.month
    )}. Crea uno arriba para activar las alertas de sobregasto.</div>`;
    return;
  }

  const statusLabels = { ok: "En control", warning: "Cerca del límite", exceeded: "Sobregasto" };
  grid.innerHTML = budgets
    .map((b) => {
      const label = b.category === "TOTAL" ? "Presupuesto General (TOTAL)" : b.category;
      const pctWidth = Math.min(100, b.percentage);
      const remainingText =
        b.remaining >= 0
          ? `Disponible: ${fmtMoney(b.remaining)}`
          : `Excedido por: ${fmtMoney(Math.abs(b.remaining))}`;
      return `
      <div class="budget-card ${b.status}">
        <div class="budget-card-head">
          <div>
            <strong>${escapeHtml(label)}</strong>
            <div class="muted small">Alerta al ${Math.round(b.alert_threshold * 100)}%</div>
          </div>
          <span class="pill pill-${b.status}">${statusLabels[b.status] || b.status}</span>
        </div>
        <div>
          <div class="budget-bar-top">
            <span>${fmtMoney(b.spent)} gastados</span>
            <strong>${fmtMoney(b.limit_amount)}</strong>
          </div>
          <div class="progress-track" style="margin-top:6px">
            <div class="progress-fill ${b.status}" style="width:${pctWidth}%"></div>
          </div>
        </div>
        <div class="budget-bar-top small">
          <span class="${b.remaining < 0 ? "text-coral" : "muted"}">${remainingText}</span>
          <button class="link-btn text-coral" onclick="deleteBudget(${b.id})" type="button">Eliminar</button>
        </div>
      </div>`;
    })
    .join("");
}

function renderAlerts() {
  const container = $("alerts-list");
  const alerts = state.alertsData?.alerts || [];
  if (!alerts.length) {
    container.innerHTML = `<div class="empty-state">No hay alertas para ${formatMonthLabel(
      state.month
    )}. ¡Tus presupuestos están bajo control!</div>`;
    return;
  }

  container.innerHTML = alerts
    .map(
      (a) => `
    <div class="alert-item ${a.severity} ${a.is_read ? "read" : ""}">
      <div>
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
          <span class="pill pill-${a.severity === "exceeded" ? "exceeded" : "warning"}">
            ${a.severity === "exceeded" ? "Sobregasto" : "Advertencia"}
          </span>
          <strong>${escapeHtml(a.title)}</strong>
        </div>
        <p class="small">${escapeHtml(a.message)}</p>
        <div class="muted small" style="margin-top:6px">${new Date(a.created_at).toLocaleString("es-ES")}</div>
      </div>
      <div class="form-actions">
        ${
          !a.is_read
            ? `<button class="btn btn-ghost btn-sm" onclick="markAlertRead(${a.id})" type="button">Marcar leída</button>`
            : ""
        }
        <button class="btn btn-danger-ghost btn-sm" onclick="deleteAlert(${a.id})" type="button">Eliminar</button>
      </div>
    </div>`
    )
    .join("");
}

function renderReports() {
  const r = state.reportData;
  if (!r) return;
  const k = r.kpis;
  const momText =
    k.expense_mom_pct === null
      ? "Sin mes previo"
      : `${k.expense_mom_pct > 0 ? "+" : ""}${k.expense_mom_pct}% vs ${r.previous_month}`;

  $("report-overview").innerHTML = `
    <div class="report-stat">
      <div class="kpi-label">Salud Financiera</div>
      <div class="kpi-value ${k.health_score >= 75 ? "text-emerald" : k.health_score >= 50 ? "text-amber" : "text-coral"}">${
    k.health_score
  }/100</div>
      <div class="muted small">Evaluación automática</div>
    </div>
    <div class="report-stat">
      <div class="kpi-label">Tasa de ahorro</div>
      <div class="kpi-value">${k.savings_rate_pct}%</div>
      <div class="muted small">Ahorro neto: ${fmtMoney(k.net_savings)}</div>
    </div>
    <div class="report-stat">
      <div class="kpi-label">Gasto diario promedio</div>
      <div class="kpi-value">${fmtMoney(k.avg_daily_expense)}</div>
      <div class="muted small">${momText}</div>
    </div>
    <div class="report-stat">
      <div class="kpi-label">Alertas en el mes</div>
      <div class="kpi-value">${r.alerts_count}</div>
      <div class="muted small">${k.transaction_count} transacciones analizadas</div>
    </div>
  `;

  $("report-insights").innerHTML = (r.insights || [])
    .map((ins) => `<div class="insight-card ${escapeHtml(ins.tone)}">${escapeHtml(ins.text)}</div>`)
    .join("");

  const bTbody = $("report-breakdown-tbody");
  if (!r.category_breakdown.length) {
    bTbody.innerHTML = `<tr><td colspan="5" class="empty-state">Sin datos de categorías en este mes.</td></tr>`;
  } else {
    const statusMap = { ok: "En control", warning: "Advertencia", exceeded: "Sobregasto", unbudgeted: "Sin límite" };
    bTbody.innerHTML = r.category_breakdown
      .map(
        (c) => `
      <tr>
        <td><strong>${escapeHtml(c.category)}</strong> <span class="muted small">(${c.share_pct}%)</span></td>
        <td class="right">${fmtMoney(c.spent)}</td>
        <td class="right">${c.budget_limit !== null ? fmtMoney(c.budget_limit) : "—"}</td>
        <td class="right ${c.variance !== null && c.variance < 0 ? "text-coral" : "text-emerald"}">
          ${c.variance !== null ? fmtMoney(c.variance) : "—"}
        </td>
        <td><span class="pill pill-${c.status === "unbudgeted" ? "muted" : c.status}">${
          statusMap[c.status] || c.status
        }</span></td>
      </tr>`
      )
      .join("");
  }

  const hTbody = $("report-history-tbody");
  if (!state.reportHistory.length) {
    hTbody.innerHTML = `<tr><td colspan="5" class="empty-state">Aún no has guardado snapshots de reportes.</td></tr>`;
  } else {
    hTbody.innerHTML = state.reportHistory
      .map(
        (h) => `
      <tr>
        <td><strong>${escapeHtml(h.month)}</strong></td>
        <td class="muted">${new Date(h.generated_at).toLocaleString("es-ES")}</td>
        <td class="right text-emerald">${fmtMoney(h.kpis.total_income)}</td>
        <td class="right text-coral">${fmtMoney(h.kpis.total_expense)}</td>
        <td class="right"><strong>${h.kpis.health_score}/100</strong></td>
      </tr>`
      )
      .join("");
  }
}

/* ---------------- ACTIONS ---------------- */

function switchView(viewName) {
  state.view = viewName;
  const titles = {
    dashboard: "Resumen",
    transactions: "Gastos e Ingresos",
    budgets: "Presupuestos",
    alerts: "Alertas de Sobregasto",
    reports: "Reportes Automáticos",
  };
  $("view-title").textContent = titles[viewName] || "Centavo";
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `view-${viewName}`);
  });
  if (viewName === "reports") {
    refreshReports().catch((e) => showToast(e.message, true));
  }
}

let catPreviewTimer = null;
function scheduleCategoryPreview() {
  clearTimeout(catPreviewTimer);
  const desc = $("tx-desc").value.trim();
  const catSel = $("tx-category").value;
  if (!desc || catSel !== "auto") {
    $("auto-cat-pill").classList.add("hidden");
    return;
  }
  catPreviewTimer = setTimeout(async () => {
    try {
      const res = await apiFetch("transactions", "/transactions/categorize", {
        method: "POST",
        body: JSON.stringify({ description: desc, type: $("tx-type").value }),
      });
      $("auto-cat-pill").textContent = `Auto: ${res.category}`;
      $("auto-cat-pill").classList.remove("hidden");
    } catch {
      $("auto-cat-pill").classList.add("hidden");
    }
  }, 220);
}

async function handleSaveTx(e) {
  e.preventDefault();
  const editId = $("tx-edit-id").value;
  const payload = {
    type: $("tx-type").value,
    description: $("tx-desc").value.trim(),
    amount: parseFloat($("tx-amount").value),
    category: $("tx-category").value,
    date: $("tx-date").value,
    notes: $("tx-notes").value.trim(),
  };

  try {
    const res = editId
      ? await apiFetch("transactions", `/transactions/${editId}`, { method: "PUT", body: JSON.stringify(payload) })
      : await apiFetch("transactions", "/transactions", { method: "POST", body: JSON.stringify(payload) });

    resetTxForm();
    const txMonth = res.transaction.date.slice(0, 7);
    if (txMonth !== state.month) {
      state.month = txMonth;
    }
    await refreshAllData();

    const triggered = res.budget_check?.alerts_triggered || [];
    if (triggered.length > 0) {
      const sev = triggered.some((a) => a.severity === "exceeded") ? "¡Alerta de sobregasto disparada!" : "Aviso: te acercas al límite del presupuesto.";
      showToast(sev, triggered.some((a) => a.severity === "exceeded"));
    } else {
      showToast(editId ? "Movimiento actualizado" : `Guardado en ${res.transaction.category}`);
    }
  } catch (err) {
    showToast(err.message, true);
  }
}

window.startEditTx = function (id) {
  const tx = state.transactions.find((t) => t.id === id);
  if (!tx) return;
  $("tx-edit-id").value = String(tx.id);
  $("tx-type").value = tx.type;
  populateCategorySelects();
  $("tx-desc").value = tx.description;
  $("tx-amount").value = String(tx.amount);
  $("tx-category").value = tx.category;
  $("tx-date").value = tx.date;
  $("tx-notes").value = tx.notes || "";
  $("tx-form-title").textContent = "Editar movimiento";
  $("tx-submit-btn").textContent = "Actualizar";
  $("tx-cancel-edit").classList.remove("hidden");
  $("auto-cat-pill").classList.add("hidden");
  window.scrollTo({ top: 0, behavior: "smooth" });
};

function resetTxForm() {
  $("tx-edit-id").value = "";
  $("tx-form").reset();
  $("tx-type").value = "expense";
  populateCategorySelects();
  $("tx-date").value = new Date().toISOString().slice(0, 10);
  $("tx-form-title").textContent = "Nuevo movimiento";
  $("tx-submit-btn").textContent = "Guardar movimiento";
  $("tx-cancel-edit").classList.add("hidden");
  $("auto-cat-pill").classList.add("hidden");
}

window.deleteTx = async function (id) {
  try {
    await apiFetch("transactions", `/transactions/${id}`, { method: "DELETE" });
    await refreshAllData();
    showToast("Movimiento eliminado");
  } catch (err) {
    showToast(err.message, true);
  }
};

async function handleSaveBudget(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("budgets", "/budgets", {
      method: "POST",
      body: JSON.stringify({
        category: $("budget-category").value,
        month: state.month,
        limit_amount: parseFloat($("budget-limit").value),
        alert_threshold: parseFloat($("budget-threshold").value) / 100,
      }),
    });
    $("budget-form").reset();
    $("budget-threshold").value = "80";
    await refreshAllData();
    showToast(
      res.alerts_triggered?.length
        ? "Presupuesto guardado (alerta activa generada)"
        : "Presupuesto mensual guardado"
    );
  } catch (err) {
    showToast(err.message, true);
  }
}

window.deleteBudget = async function (id) {
  try {
    await apiFetch("budgets", `/budgets/${id}`, { method: "DELETE" });
    await refreshAllData();
    showToast("Presupuesto eliminado");
  } catch (err) {
    showToast(err.message, true);
  }
};

window.markAlertRead = async function (id) {
  try {
    await apiFetch("notifications", `/notifications/${id}/read`, { method: "PATCH" });
    await refreshAllData();
  } catch (err) {
    showToast(err.message, true);
  }
};

window.deleteAlert = async function (id) {
  try {
    await apiFetch("notifications", `/notifications/${id}`, { method: "DELETE" });
    await refreshAllData();
  } catch (err) {
    showToast(err.message, true);
  }
};

async function saveNotificationPrefs() {
  try {
    await apiFetch("notifications", "/notifications/preferences", {
      method: "PUT",
      body: JSON.stringify({
        warning_enabled: $("pref-warning").checked,
        exceeded_enabled: $("pref-exceeded").checked,
        digest_enabled: $("pref-digest").checked,
      }),
    });
    showToast("Preferencias actualizadas");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function seedSampleData() {
  const m = state.month;
  try {
    // Create budgets first
    const sampleBudgets = [
      { category: "TOTAL", limit_amount: 1800, alert_threshold: 0.8 },
      { category: "Alimentación", limit_amount: 350, alert_threshold: 0.8 },
      { category: "Transporte", limit_amount: 150, alert_threshold: 0.8 },
      { category: "Entretenimiento", limit_amount: 100, alert_threshold: 0.8 },
    ];
    for (const b of sampleBudgets) {
      await apiFetch("budgets", "/budgets", {
        method: "POST",
        body: JSON.stringify({ ...b, month: m }),
      });
    }

    // Create sample transactions (auto-categorized!)
    const sampleTxs = [
      { type: "income", amount: 2800, description: "Salario mensual", date: `${m}-01`, category: "auto" },
      { type: "expense", amount: 850, description: "Alquiler apartamento", date: `${m}-02`, category: "auto" },
      { type: "expense", amount: 145.5, description: "Supermercado semanal", date: `${m}-03`, category: "auto" },
      { type: "expense", amount: 68.0, description: "Internet fibra y luz", date: `${m}-04`, category: "auto" },
      { type: "expense", amount: 42.0, description: "Uber aeropuerto", date: `${m}-05`, category: "auto" },
      { type: "expense", amount: 125.0, description: "Restaurante cena con amigos", date: `${m}-06`, category: "auto" },
      { type: "expense", amount: 118.0, description: "Supermercado y café", date: `${m}-07`, category: "auto" },
      { type: "expense", amount: 115.0, description: "Netflix, Spotify y concierto", date: `${m}-08`, category: "auto" },
    ];
    for (const t of sampleTxs) {
      await apiFetch("transactions", "/transactions", {
        method: "POST",
        body: JSON.stringify(t),
      });
    }
    await refreshAllData();
    showToast("Datos de ejemplo cargados (con alertas de sobregasto activas)");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function downloadCsv() {
  try {
    const resp = await fetch(`${CONFIG.reports}/reports/export.csv?month=${state.month}`, {
      headers: { Authorization: `Bearer ${state.token}` },
    });
    if (!resp.ok) throw new Error("No se pudo exportar el CSV");
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `centavo-reporte-${state.month}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(err.message, true);
  }
}

/* ---------------- INIT ---------------- */

async function enterApp() {
  $("auth-screen").classList.add("hidden");
  $("app-shell").classList.remove("hidden");
  $("user-name").textContent = state.user.name;
  $("user-email").textContent = `${state.user.email} · ${state.user.currency}`;
  $("tx-date").value = new Date().toISOString().slice(0, 10);

  await Promise.all([loadCategories(), loadNotificationPrefs(), checkServicesHealth()]);
  await refreshAllData();
}

function bindEvents() {
  $("tab-login").onclick = () => {
    $("tab-login").classList.add("active");
    $("tab-register").classList.remove("active");
    $("login-form").classList.remove("hidden");
    $("register-form").classList.add("hidden");
    setAuthError("");
  };
  $("tab-register").onclick = () => {
    $("tab-register").classList.add("active");
    $("tab-login").classList.remove("active");
    $("register-form").classList.remove("hidden");
    $("login-form").classList.add("hidden");
    setAuthError("");
  };

  $("login-form").onsubmit = (e) => {
    e.preventDefault();
    handleLogin($("login-email").value.trim(), $("login-password").value);
  };
  $("btn-demo-login").onclick = () => handleLogin("demo@centavo.app", "demo1234");
  $("register-form").onsubmit = handleRegister;
  $("btn-logout").onclick = logout;

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.view);
  });
  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.goto);
  });

  $("btn-prev-month").onclick = () => {
    state.month = shiftMonth(state.month, -1);
    refreshAllData().catch((e) => showToast(e.message, true));
  };
  $("btn-next-month").onclick = () => {
    state.month = shiftMonth(state.month, 1);
    refreshAllData().catch((e) => showToast(e.message, true));
  };

  $("btn-quick-tx").onclick = () => {
    switchView("transactions");
    $("tx-desc").focus();
  };
  $("btn-seed-demo").onclick = seedSampleData;

  $("tx-type").onchange = () => {
    populateCategorySelects();
    scheduleCategoryPreview();
  };
  $("tx-desc").oninput = scheduleCategoryPreview;
  $("tx-category").onchange = scheduleCategoryPreview;
  $("tx-form").onsubmit = handleSaveTx;
  $("tx-cancel-edit").onclick = resetTxForm;

  $("filter-search").oninput = () => refreshAllData().catch(() => {});
  $("filter-type").onchange = () => refreshAllData().catch(() => {});
  $("filter-category").onchange = () => refreshAllData().catch(() => {});

  $("budget-form").onsubmit = handleSaveBudget;

  $("btn-read-all").onclick = async () => {
    await apiFetch("notifications", "/notifications/read-all", { method: "POST" });
    await refreshAllData();
    showToast("Todas las alertas marcadas como leídas");
  };
  $("pref-warning").onchange = saveNotificationPrefs;
  $("pref-exceeded").onchange = saveNotificationPrefs;
  $("pref-digest").onchange = saveNotificationPrefs;

  $("btn-generate-report").onclick = async () => {
    try {
      await apiFetch("reports", "/reports/generate", {
        method: "POST",
        body: JSON.stringify({ month: state.month }),
      });
      await refreshReports();
      showToast("Snapshot del reporte guardado en historial");
    } catch (err) {
      showToast(err.message, true);
    }
  };
  $("btn-export-csv").onclick = downloadCsv;
}

async function bootstrap() {
  bindEvents();
  if (state.token) {
    try {
      const res = await apiFetch("auth", "/auth/verify");
      if (res.valid) {
        state.user = res.user;
        await enterApp();
        return;
      }
    } catch {
      logout();
    }
  }
}

bootstrap();
