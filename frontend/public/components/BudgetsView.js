/**
 * Budgets view component connected to budgets-service (:8003).
 */

import { createEl } from "../utils/DomHelpers.js";
import { formatMoney } from "../utils/Formatters.js";

function BudgetCard({ budget, currency, onDelete }) {
  const status = budget.status || "ok";
  const pct = Math.min(100, Math.max(0, Number(budget.percentage || 0)));
  const pillClass =
    status === "exceeded"
      ? "pill pill-exceeded"
      : status === "warning"
        ? "pill pill-warning"
        : "pill pill-ok";
  const statusLabel =
    status === "exceeded" ? "Excedido" : status === "warning" ? "Cerca del límite" : "En control";

  return createEl(
    "div",
    { className: `budget-card ${status}` },
    createEl(
      "div",
      { className: "budget-card-head" },
      createEl(
        "div",
        {},
        createEl(
          "strong",
          {},
          budget.category === "TOTAL" ? "Presupuesto Global (TOTAL)" : budget.category
        ),
        createEl("div", { className: "muted small" }, `Mes ${budget.month} · Umbral ${Math.round((budget.alert_threshold || 0.8) * 100)}%`)
      ),
      createEl("span", { className: pillClass }, statusLabel)
    ),
    createEl(
      "div",
      { className: "budget-bar-item" },
      createEl(
        "div",
        { className: "budget-bar-top" },
        createEl("span", {}, `Gastado: ${formatMoney(budget.spent || 0, currency)}`),
        createEl("span", { className: "muted" }, `Límite: ${formatMoney(budget.limit_amount || 0, currency)}`)
      ),
      createEl(
        "div",
        { className: "progress-track" },
        createEl("div", {
          className: `progress-fill ${status}`,
          style: `width: ${pct}%`,
        })
      ),
      createEl(
        "div",
        { className: "budget-bar-top small muted" },
        createEl("span", {}, `${Number(budget.percentage || 0).toFixed(1)}% usado`),
        createEl(
          "span",
          { className: budget.remaining < 0 ? "text-coral" : "text-emerald" },
          budget.remaining < 0
            ? `Excedido por ${formatMoney(Math.abs(budget.remaining), currency)}`
            : `Disponible: ${formatMoney(budget.remaining || 0, currency)}`
        )
      )
    ),
    createEl(
      "div",
      { className: "form-actions" },
      createEl(
        "button",
        {
          type: "button",
          className: "btn btn-danger-ghost btn-sm",
          onClick: () => onDelete && onDelete(budget.id),
        },
        "Eliminar"
      )
    )
  );
}

export function BudgetsView({
  budgets = [],
  categories,
  month,
  currency = "USD",
  isLoading = false,
  isSubmitting = false,
  error = "",
  formError = "",
  onCreateBudget,
  onDeleteBudget,
}) {
  const expenseCategories = categories?.expense || [
    "Alimentación",
    "Transporte",
    "Vivienda",
    "Servicios",
    "Entretenimiento",
    "Salud",
    "Compras",
    "Educación",
    "Otros",
  ];

  const categorySelect = createEl(
    "select",
    { id: "budget-category", name: "category", disabled: isSubmitting },
    createEl("option", { value: "TOTAL" }, "TOTAL (Presupuesto Global)"),
    ...expenseCategories.map((cat) => createEl("option", { value: cat }, cat))
  );

  const limitInput = createEl("input", {
    type: "number",
    id: "budget-limit",
    name: "limit_amount",
    step: "any",
    min: "1",
    required: true,
    placeholder: "500",
    disabled: isSubmitting,
  });

  const thresholdInput = createEl("input", {
    type: "number",
    id: "budget-threshold",
    name: "alert_threshold",
    min: "10",
    max: "100",
    value: "80",
    disabled: isSubmitting,
  });

  const handleSubmit = (event) => {
    event.preventDefault();
    if (isSubmitting || typeof onCreateBudget !== "function") return;
    onCreateBudget({
      category: categorySelect.value,
      limit_amount: limitInput.value,
      alert_threshold: thresholdInput.value,
      month,
    });
  };

  let content;
  if (isLoading) {
    content = createEl("div", { className: "card empty-state" }, "Cargando presupuestos...");
  } else if (budgets.length === 0) {
    content = createEl(
      "div",
      { className: "card empty-state" },
      `No hay presupuestos configurados para ${month}. Crea uno arriba para activar las alertas automáticas.`
    );
  } else {
    content = createEl(
      "div",
      { className: "budgets-grid" },
      ...budgets.map((budget) =>
        BudgetCard({ budget, currency, onDelete: onDeleteBudget })
      )
    );
  }

  return createEl(
    "section",
    { id: "view-budgets", className: "view active" },
    createEl(
      "div",
      { className: "card" },
      createEl(
        "div",
        { className: "card-header" },
        createEl("h3", {}, `Definir presupuesto (${month})`),
        createEl("span", { className: "pill pill-auto" }, "Evalúa gasto en tiempo real")
      ),
      createEl(
        "form",
        { id: "budget-form", className: "inline-form", onSubmit: handleSubmit },
        createEl(
          "div",
          { className: "form-row align-end" },
          createEl("label", { className: "grow" }, "Categoría", categorySelect),
          createEl("label", {}, "Límite mensual", limitInput),
          createEl("label", {}, "Umbral alerta (%)", thresholdInput),
          createEl(
            "div",
            { className: "form-actions" },
            createEl(
              "button",
              {
                id: "btn-submit-budget",
                type: "submit",
                className: "btn btn-primary",
                disabled: isSubmitting,
              },
              isSubmitting ? "Guardando..." : "Guardar presupuesto"
            )
          )
        ),
        formError ? createEl("p", { className: "form-error", role: "alert" }, formError) : null
      )
    ),
    error ? createEl("p", { className: "form-error", role: "alert" }, error) : null,
    content
  );
}
