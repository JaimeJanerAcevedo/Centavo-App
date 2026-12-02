/**
 * Functional form component to create a new expense or income transaction.
 * Reuses existing design-system classes from styles.css without modifying global styles.
 */

import { createEl } from "../utils/DomHelpers.js";

function getTodayIsoDate() {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function buildCategoryOptions(categories, txType) {
  const list =
    txType === "income"
      ? categories?.income || ["Salario", "Freelance", "Inversiones", "Otros Ingresos"]
      : categories?.expense || ["Comida", "Alimentación", "Transporte", "Otros"];

  return [
    createEl("option", { value: "auto" }, "Automática (según descripción)"),
    ...list.map((category) => createEl("option", { value: category }, category)),
  ];
}

export function TransactionForm({
  categories,
  isSubmitting = false,
  error = "",
  onSubmit,
}) {
  const typeSelect = createEl(
    "select",
    { id: "tx-type", name: "type", disabled: isSubmitting },
    createEl("option", { value: "expense", selected: true }, "Gasto"),
    createEl("option", { value: "income" }, "Ingreso")
  );

  const amountInput = createEl("input", {
    type: "number",
    id: "tx-amount",
    name: "amount",
    step: "any",
    min: "0.01",
    required: true,
    placeholder: "50000",
    disabled: isSubmitting,
  });

  const descriptionInput = createEl("input", {
    type: "text",
    id: "tx-description",
    name: "description",
    required: true,
    placeholder: "Ej. Almuerzo en restaurante",
    disabled: isSubmitting,
  });

  const categorySelect = createEl(
    "select",
    { id: "tx-category", name: "category", disabled: isSubmitting },
    ...buildCategoryOptions(categories, "expense")
  );

  const dateInput = createEl("input", {
    type: "date",
    id: "tx-date",
    name: "date",
    value: getTodayIsoDate(),
    disabled: isSubmitting,
  });

  const notesInput = createEl("input", {
    type: "text",
    id: "tx-notes",
    name: "notes",
    placeholder: "Nota opcional",
    disabled: isSubmitting,
  });

  typeSelect.addEventListener("change", () => {
    const options = buildCategoryOptions(categories, typeSelect.value);
    categorySelect.replaceChildren(...options);
  });

  const handleSubmit = (event) => {
    event.preventDefault();
    if (isSubmitting || typeof onSubmit !== "function") return;
    onSubmit({
      type: typeSelect.value,
      amount: amountInput.value,
      description: descriptionInput.value,
      category: categorySelect.value,
      date: dateInput.value,
      notes: notesInput.value,
    });
  };

  return createEl(
    "div",
    { className: "card" },
    createEl(
      "div",
      { className: "card-header" },
      createEl("h3", {}, "Registrar nuevo movimiento"),
      createEl("span", { className: "pill pill-auto" }, "Categorización manual o automática")
    ),
    createEl(
      "form",
      { id: "transaction-form", className: "inline-form", onSubmit: handleSubmit },
      createEl(
        "div",
        { className: "form-row" },
        createEl("label", {}, "Tipo", typeSelect),
        createEl("label", {}, "Monto", amountInput),
        createEl("label", { className: "grow" }, "Descripción", descriptionInput),
        createEl("label", {}, "Categoría", categorySelect)
      ),
      createEl(
        "div",
        { className: "form-row align-end" },
        createEl("label", {}, "Fecha", dateInput),
        createEl("label", { className: "grow" }, "Notas (opcional)", notesInput),
        createEl(
          "div",
          { className: "form-actions" },
          createEl(
            "button",
            {
              id: "btn-submit-transaction",
              type: "submit",
              className: "btn btn-primary",
              disabled: isSubmitting,
            },
            isSubmitting ? "Guardando..." : "Registrar movimiento"
          )
        )
      ),
      error ? createEl("p", { id: "tx-form-error", className: "form-error", role: "alert" }, error) : null
    )
  );
}
