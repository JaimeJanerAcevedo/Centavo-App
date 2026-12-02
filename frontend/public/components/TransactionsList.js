/**
 * Transactions list card component with empty, loading, error, and populated states.
 */

import { createEl } from "../utils/DomHelpers.js";
import { formatMoney } from "../utils/Formatters.js";

function TransactionRow({ transaction, currency }) {
  const isIncome = transaction.type === "income";
  const sign = isIncome ? "+" : "-";
  const amountClass = isIncome ? "right text-emerald" : "right text-coral";

  return createEl(
    "tr",
    {},
    createEl("td", { className: "muted" }, transaction.date || "—"),
    createEl(
      "td",
      {},
      createEl("div", {}, createEl("strong", {}, transaction.description || "")),
      transaction.notes ? createEl("div", { className: "muted small" }, transaction.notes) : null
    ),
    createEl(
      "td",
      {},
      createEl("span", { className: "pill pill-muted" }, transaction.category || "Otros")
    ),
    createEl(
      "td",
      { className: amountClass },
      createEl("strong", {}, `${sign}${formatMoney(transaction.amount, currency)}`)
    )
  );
}

export function TransactionsList({
  transactions = [],
  currency = "USD",
  isLoading = false,
  error = "",
}) {
  const countLabel = `${transactions.length} movimiento${transactions.length === 1 ? "" : "s"}`;

  let bodyRows;
  if (isLoading) {
    bodyRows = [
      createEl(
        "tr",
        {},
        createEl("td", { colSpan: 4, className: "empty-state" }, "Cargando transacciones...")
      ),
    ];
  } else if (transactions.length === 0) {
    bodyRows = [
      createEl(
        "tr",
        {},
        createEl(
          "td",
          { colSpan: 4, className: "empty-state" },
          "No hay transacciones registradas todavía."
        )
      ),
    ];
  } else {
    bodyRows = transactions.map((transaction) => TransactionRow({ transaction, currency }));
  }

  return createEl(
    "div",
    { className: "card" },
    createEl(
      "div",
      { className: "card-header" },
      createEl("h3", {}, "Listado de transacciones"),
      createEl("span", { className: "muted small" }, countLabel)
    ),
    error ? createEl("p", { className: "form-error", role: "alert" }, error) : null,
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
        createEl("tbody", { id: "transactions-tbody" }, ...bodyRows)
      )
    )
  );
}
