/**
 * Interactive Dashboard (Resumen) view matching the first commit's visual design:
 * 4 KPI cards, interactive SVG donut chart, budget progress bars, and recent transactions.
 */

import { createEl } from "../utils/DomHelpers.js";
import { formatMoney } from "../utils/Formatters.js";

const PALETTE = [
  "#10b981",
  "#38bdf8",
  "#f59e0b",
  "#f43f5e",
  "#a78bfa",
  "#fb923c",
  "#2dd4bf",
  "#e879f9",
  "#94a3b8",
];

const SVG_NS = "http://www.w3.org/2000/svg";

function createSvgEl(tag, attrs = {}, text = null) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  if (text !== null) {
    el.textContent = text;
  }
  return el;
}

function InteractiveDonutChart({ byCategory = [], totalExpense = 0, currency = "USD" }) {
  if (!byCategory.length || totalExpense <= 0) {
    return createEl(
      "div",
      { className: "empty-state", style: "width:100%" },
      "Registra gastos para ver el gráfico interactivo por categoría."
    );
  }

  const radius = 64;
  const circumference = 2 * Math.PI * radius;

  const svg = createSvgEl("svg", { class: "donut-svg", viewBox: "0 0 170 170" });
  svg.appendChild(
    createSvgEl("circle", {
      cx: 85,
      cy: 85,
      r: radius,
      fill: "transparent",
      stroke: "rgba(148,163,184,0.12)",
      "stroke-width": 22,
    })
  );

  const centerLabel = createSvgEl(
    "text",
    { x: 85, y: 78, "text-anchor": "middle", fill: "#94a3b8", "font-size": 11 },
    "Total gastos"
  );
  const centerValue = createSvgEl(
    "text",
    {
      x: 85,
      y: 98,
      "text-anchor": "middle",
      fill: "#f1f5f9",
      "font-size": 13,
      "font-weight": 700,
    },
    formatMoney(totalExpense, currency)
  );
  const centerSub = createSvgEl(
    "text",
    { x: 85, y: 114, "text-anchor": "middle", fill: "#10b981", "font-size": 10 },
    "100%"
  );

  const setFocus = (item) => {
    if (!item) {
      centerLabel.textContent = "Total gastos";
      centerValue.textContent = formatMoney(totalExpense, currency);
      centerSub.textContent = "100%";
      return;
    }
    const label = item.category.length > 14 ? `${item.category.slice(0, 13)}…` : item.category;
    centerLabel.textContent = label;
    centerValue.textContent = formatMoney(item.total, currency);
    centerSub.textContent = `${Number(item.percentage || 0).toFixed(1)}%`;
  };

  let offset = 0;
  byCategory.forEach((item, idx) => {
    const fraction = Number(item.total || 0) / totalExpense;
    const dash = fraction * circumference;
    const color = PALETTE[idx % PALETTE.length];
    const slice = createSvgEl("circle", {
      cx: 85,
      cy: 85,
      r: radius,
      fill: "transparent",
      stroke: color,
      "stroke-width": 22,
      "stroke-dasharray": `${dash} ${circumference - dash}`,
      "stroke-dashoffset": -offset,
      transform: "rotate(-90 85 85)",
      style: "cursor:pointer; transition: stroke-width 0.15s ease;",
    });
    slice.addEventListener("mouseenter", () => {
      slice.setAttribute("stroke-width", "26");
      setFocus(item);
    });
    slice.addEventListener("mouseleave", () => {
      slice.setAttribute("stroke-width", "22");
      setFocus(null);
    });
    svg.appendChild(slice);
    offset += dash;
  });

  svg.appendChild(centerLabel);
  svg.appendChild(centerValue);
  svg.appendChild(centerSub);

  const legend = createEl(
    "div",
    { className: "donut-legend" },
    ...byCategory.slice(0, 6).map((item, idx) => {
      const color = PALETTE[idx % PALETTE.length];
      const row = createEl(
        "div",
        { className: "legend-row", style: "cursor:pointer;" },
        createEl(
          "div",
          { className: "legend-left" },
          createEl("span", { className: "legend-swatch", style: `background:${color}` }),
          createEl("span", {}, item.category)
        ),
        createEl(
          "span",
          {},
          createEl("strong", {}, formatMoney(item.total, currency)),
          " ",
          createEl("span", { className: "muted small" }, `(${Number(item.percentage || 0).toFixed(1)}%)`)
        )
      );
      row.addEventListener("mouseenter", () => setFocus(item));
      row.addEventListener("mouseleave", () => setFocus(null));
      return row;
    })
  );

  return createEl("div", { className: "donut-layout" }, svg, legend);
}

function DashboardBudgetBars({ budgets = [], currency = "USD" }) {
  if (!budgets.length) {
    return createEl(
      "div",
      { className: "empty-state" },
      "Aún no tienes presupuestos para este mes."
    );
  }

  return createEl(
    "div",
    { className: "budget-bars" },
    ...budgets.slice(0, 5).map((b) => {
      const label = b.category === "TOTAL" ? "Presupuesto General" : b.category;
      const pct = Math.min(100, Math.max(0, Number(b.percentage || 0)));
      const status = b.status || "ok";
      return createEl(
        "div",
        { className: "budget-bar-item" },
        createEl(
          "div",
          { className: "budget-bar-top" },
          createEl("strong", {}, label),
          createEl(
            "span",
            { className: "muted small" },
            `${formatMoney(b.spent || 0, currency)} / ${formatMoney(b.limit_amount || 0, currency)} (${Number(b.percentage || 0).toFixed(1)}%)`
          )
        ),
        createEl(
          "div",
          { className: "progress-track" },
          createEl("div", {
            className: `progress-fill ${status}`,
            style: `width: ${pct}%`,
          })
        )
      );
    })
  );
}

export function ResumenView({
  summary,
  transactions = [],
  budgetsState,
  currency = "USD",
  onNavigate,
}) {
  const s = summary || {
    total_income: 0,
    total_expense: 0,
    balance: 0,
    transaction_count: 0,
    by_category: [],
  };
  const bs = budgetsState?.summary || {
    total_budgeted: 0,
    total_spent: 0,
    overall_percentage: 0,
  };
  const budgets = budgetsState?.items || [];

  const balanceClass = `kpi-value ${Number(s.balance || 0) >= 0 ? "text-emerald" : "text-coral"}`;
  const budgetPct = Number(bs.overall_percentage || 0);
  const budgetPctClass = `kpi-value ${
    budgetPct > 100 ? "text-coral" : budgetPct >= 80 ? "text-amber" : ""
  }`.trim();

  const recent = transactions.slice(0, 6);

  return createEl(
    "section",
    { id: "view-dashboard", className: "view active" },
    createEl(
      "div",
      { className: "kpi-grid" },
      createEl(
        "div",
        { className: "kpi-card" },
        createEl("div", { className: "kpi-label" }, "Balance del mes"),
        createEl("div", { id: "kpi-balance", className: balanceClass }, formatMoney(s.balance || 0, currency)),
        createEl("div", { className: "kpi-sub muted" }, "Ingresos menos gastos")
      ),
      createEl(
        "div",
        { className: "kpi-card" },
        createEl("div", { className: "kpi-label" }, "Ingresos"),
        createEl("div", { id: "kpi-income", className: "kpi-value text-emerald" }, formatMoney(s.total_income || 0, currency)),
        createEl("div", { className: "kpi-sub muted" }, "Total recibido en el mes")
      ),
      createEl(
        "div",
        { className: "kpi-card" },
        createEl("div", { className: "kpi-label" }, "Gastos totales"),
        createEl("div", { id: "kpi-expense", className: "kpi-value text-coral" }, formatMoney(s.total_expense || 0, currency)),
        createEl(
          "div",
          { id: "kpi-tx-count", className: "kpi-sub muted" },
          `${s.transaction_count || 0} movimiento${s.transaction_count === 1 ? "" : "s"}`
        )
      ),
      createEl(
        "div",
        { className: "kpi-card" },
        createEl("div", { className: "kpi-label" }, "Presupuesto usado"),
        createEl(
          "div",
          { id: "kpi-budget-pct", className: budgetPctClass },
          bs.total_budgeted > 0 ? `${budgetPct.toFixed(1)}%` : "—"
        ),
        createEl(
          "div",
          { id: "kpi-budget-sub", className: "kpi-sub muted" },
          bs.total_budgeted > 0
            ? `${formatMoney(bs.total_spent || 0, currency)} de ${formatMoney(bs.total_budgeted || 0, currency)}`
            : "Configura tu primer presupuesto"
        )
      )
    ),
    createEl(
      "div",
      { className: "charts-grid" },
      createEl(
        "div",
        { className: "card" },
        createEl(
          "div",
          { className: "card-header" },
          createEl("h3", {}, "Gastos por categoría"),
          createEl("span", { className: "muted small" }, "Pasa el cursor para inspeccionar")
        ),
        InteractiveDonutChart({
          byCategory: s.by_category || [],
          totalExpense: Number(s.total_expense || 0),
          currency,
        })
      ),
      createEl(
        "div",
        { className: "card" },
        createEl(
          "div",
          { className: "card-header" },
          createEl("h3", {}, "Estado de presupuestos"),
          createEl(
            "button",
            {
              className: "link-btn",
              type: "button",
              onClick: () => onNavigate && onNavigate("budgets"),
            },
            "Gestionar →"
          )
        ),
        DashboardBudgetBars({ budgets, currency })
      )
    ),
    createEl(
      "div",
      { className: "card" },
      createEl(
        "div",
        { className: "card-header" },
        createEl("h3", {}, "Movimientos recientes"),
        createEl(
          "button",
          {
            className: "link-btn",
            type: "button",
            onClick: () => onNavigate && onNavigate("transactions"),
          },
          "Ver todos →"
        )
      ),
      createEl(
        "div",
        { className: "table-wrap" },
        createEl(
          "table",
          { className: "data-table" },
          createEl(
            "thead",
            {},
            createEl(
              "tr",
              {},
              createEl("th", {}, "Fecha"),
              createEl("th", {}, "Descripción"),
              createEl("th", {}, "Categoría"),
              createEl("th", { className: "right" }, "Monto")
            )
          ),
          createEl(
            "tbody",
            { id: "dashboard-recent-tbody" },
            ...(recent.length === 0
              ? [
                  createEl(
                    "tr",
                    {},
                    createEl(
                      "td",
                      { colSpan: 4, className: "empty-state" },
                      "No hay movimientos registrados este mes. Usa «Cargar datos de ejemplo» o registra tu primer movimiento."
                    )
                  ),
                ]
              : recent.map((tx) => {
                  const isIncome = tx.type === "income";
                  return createEl(
                    "tr",
                    {},
                    createEl("td", { className: "muted" }, tx.date || "—"),
                    createEl("td", {}, createEl("strong", {}, tx.description || "")),
                    createEl(
                      "td",
                      {},
                      createEl("span", { className: "pill pill-muted" }, tx.category || "Otros")
                    ),
                    createEl(
                      "td",
                      { className: isIncome ? "right text-emerald" : "right text-coral" },
                      createEl("strong", {}, `${isIncome ? "+" : "-"}${formatMoney(tx.amount, currency)}`)
                    )
                  );
                }))
          )
        )
      )
    )
  );
}
