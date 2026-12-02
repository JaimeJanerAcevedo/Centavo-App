/**
 * Monthly financial reports view connected to reports-service (:8005).
 */

import { createEl } from "../utils/DomHelpers.js";
import { formatMoney } from "../utils/Formatters.js";

function ReportStat({ label, value, sub = "", valueClass = "" }) {
  return createEl(
    "div",
    { className: "report-stat" },
    createEl("div", { className: "kpi-label" }, label),
    createEl("div", { className: `kpi-value ${valueClass}`.trim() }, value),
    sub ? createEl("div", { className: "kpi-sub muted" }, sub) : null
  );
}

export function ReportsView({
  report,
  history = [],
  month,
  currency = "USD",
  isLoading = false,
  isSaving = false,
  error = "",
  message = "",
  onSaveSnapshot,
  onExportCsv,
}) {
  const kpis = report?.kpis || {};
  const hasData = Boolean(
    kpis.has_data ??
      ((kpis.transaction_count || 0) > 0 || (kpis.total_income || 0) > 0 || (kpis.total_expense || 0) > 0)
  );
  const healthScore = kpis.health_score;
  const insights = Array.isArray(report?.insights) ? report.insights : [];
  const breakdown = Array.isArray(report?.category_breakdown) ? report.category_breakdown : [];

  const healthLabel = healthScore == null ? "Sin datos" : `${healthScore}/100`;
  const healthClass =
    healthScore == null
      ? "muted"
      : healthScore >= 75
        ? "text-emerald"
        : healthScore >= 50
          ? "text-amber"
          : "text-coral";

  const savingsSub =
    hasData && (kpis.total_income || 0) > 0
      ? `Tasa de ahorro: ${Number(kpis.savings_rate_pct || 0).toFixed(1)}%`
      : hasData
        ? "Sin ingresos registrados"
        : "Sin movimientos";

  const expenseSub = hasData
    ? `Promedio diario: ${formatMoney(kpis.avg_daily_expense || 0, currency)}`
    : "0 movimientos";

  return createEl(
    "section",
    { id: "view-reports", className: "view active" },
    createEl(
      "div",
      { className: "card" },
      createEl(
        "div",
        { className: "card-header wrap" },
        createEl(
          "div",
          {},
          createEl("h3", {}, `Reporte automático del mes (${month})`),
          createEl("span", { className: "muted small" }, "Consolidado en tiempo real por reports-service")
        ),
        createEl(
          "div",
          { className: "form-actions" },
          createEl(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: isSaving || isLoading,
              onClick: onSaveSnapshot,
            },
            isSaving ? "Guardando..." : "Guardar snapshot"
          ),
          createEl(
            "button",
            {
              type: "button",
              className: "btn btn-ghost btn-sm",
              disabled: isLoading,
              onClick: onExportCsv,
            },
            "Descargar CSV"
          )
        )
      ),
      error ? createEl("p", { className: "form-error", role: "alert" }, error) : null,
      message ? createEl("p", { className: "pill pill-ok" }, message) : null,
      isLoading
        ? createEl("div", { className: "empty-state" }, "Consolidando reporte desde todos los microservicios...")
        : createEl(
            "div",
            {},
            createEl(
              "div",
              { className: "report-overview mt-16" },
              ReportStat({
                label: "Ingresos",
                value: formatMoney(kpis.total_income || 0, currency),
                sub: `${kpis.transaction_count || 0} movimientos totales`,
                valueClass: "text-emerald",
              }),
              ReportStat({
                label: "Gastos",
                value: formatMoney(kpis.total_expense || 0, currency),
                sub: expenseSub,
                valueClass: "text-coral",
              }),
              ReportStat({
                label: "Ahorro neto",
                value: formatMoney(kpis.net_savings || 0, currency),
                sub: savingsSub,
                valueClass: (kpis.net_savings || 0) >= 0 ? "text-emerald" : "text-coral",
              }),
              ReportStat({
                label: "Salud financiera",
                value: healthLabel,
                sub: healthScore == null ? "Registra movimientos para calcular" : `${report?.alerts_count || 0} alertas en el mes`,
                valueClass: healthClass,
              })
            ),
            insights.length > 0
              ? createEl(
                  "div",
                  { className: "insights-list mt-16" },
                  ...insights.map((item) =>
                    createEl(
                      "div",
                      { className: `insight-card ${item.tone || "info"}` },
                      item.text || ""
                    )
                  )
                )
              : null
          )
    ),
    createEl(
      "div",
      { className: "card" },
      createEl(
        "div",
        { className: "card-header" },
        createEl("h3", {}, "Desglose por categoría"),
        createEl("span", { className: "muted small" }, `${breakdown.length} categorías`)
      ),
      breakdown.length === 0
        ? createEl("div", { className: "empty-state" }, "Sin movimientos registrados en este mes.")
        : createEl(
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
                  createEl("th", {}, "Categoría"),
                  createEl("th", { className: "right" }, "Gastado"),
                  createEl("th", { className: "right" }, "Presupuesto"),
                  createEl("th", { className: "right" }, "Variación"),
                  createEl("th", { className: "right" }, "Estado")
                )
              ),
              createEl(
                "tbody",
                {},
                ...breakdown.map((row) =>
                  createEl(
                    "tr",
                    {},
                    createEl("td", {}, createEl("strong", {}, row.category)),
                    createEl("td", { className: "right" }, formatMoney(row.spent || 0, currency)),
                    createEl(
                      "td",
                      { className: "right muted" },
                      row.budget_limit != null ? formatMoney(row.budget_limit, currency) : "—"
                    ),
                    createEl(
                      "td",
                      {
                        className:
                          row.variance == null
                            ? "right muted"
                            : row.variance < 0
                              ? "right text-coral"
                              : "right text-emerald",
                      },
                      row.variance != null
                        ? `${row.variance >= 0 ? "+" : ""}${formatMoney(row.variance, currency)}`
                        : "—"
                    ),
                    createEl(
                      "td",
                      { className: "right" },
                      createEl(
                        "span",
                        {
                          className:
                            row.status === "exceeded"
                              ? "pill pill-exceeded"
                              : row.status === "warning"
                                ? "pill pill-warning"
                                : row.status === "ok"
                                  ? "pill pill-ok"
                                  : "pill pill-muted",
                        },
                        row.status === "unbudgeted" ? "Sin límite" : row.status
                      )
                    )
                  )
                )
              )
            )
          )
    ),
    createEl(
      "div",
      { className: "card" },
      createEl(
        "div",
        { className: "card-header" },
        createEl("h3", {}, "Historial de reportes guardados"),
        createEl("span", { className: "muted small" }, `${history.length} snapshots`)
      ),
      history.length === 0
        ? createEl("div", { className: "empty-state" }, "Aún no has guardado snapshots de reportes.")
        : createEl(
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
                  createEl("th", {}, "Mes"),
                  createEl("th", {}, "Generado"),
                  createEl("th", { className: "right" }, "Ingresos"),
                  createEl("th", { className: "right" }, "Gastos"),
                  createEl("th", { className: "right" }, "Salud")
                )
              ),
              createEl(
                "tbody",
                {},
                ...history.map((snap) => {
                  const sk = snap.kpis || {};
                  return createEl(
                    "tr",
                    {},
                    createEl("td", {}, createEl("strong", {}, snap.month || "—")),
                    createEl("td", { className: "muted small" }, (snap.generated_at || "").slice(0, 16).replace("T", " ")),
                    createEl("td", { className: "right text-emerald" }, formatMoney(sk.total_income || 0, currency)),
                    createEl("td", { className: "right text-coral" }, formatMoney(sk.total_expense || 0, currency)),
                    createEl(
                      "td",
                      { className: "right" },
                      sk.health_score == null ? "Sin datos" : `${sk.health_score}/100`
                    )
                  );
                })
              )
            )
          )
    )
  );
}
