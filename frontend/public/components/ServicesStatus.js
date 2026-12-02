/**
 * Sidebar widget showing live /health status of all 5 backend microservices.
 */

import { createEl } from "../utils/DomHelpers.js";

const SERVICE_LABELS = [
  { key: "auth", label: "Auth", port: ":8001" },
  { key: "transactions", label: "Transacciones", port: ":8002" },
  { key: "budgets", label: "Presupuestos", port: ":8003" },
  { key: "notifications", label: "Alertas", port: ":8004" },
  { key: "reports", label: "Reportes", port: ":8005" },
];

export function ServicesStatus({ health = {} }) {
  return createEl(
    "div",
    { className: "services-status" },
    createEl("div", { className: "services-title" }, "Microservicios"),
    createEl(
      "ul",
      { className: "services-list" },
      ...SERVICE_LABELS.map(({ key, label, port }) => {
        const isOk = health[key] === true;
        const dotClass = isOk ? "dot ok" : "dot down";
        const statusText = health[key] === null || health[key] === undefined ? "..." : isOk ? "OK" : "OFF";
        return createEl(
          "li",
          { className: "service-dot-row" },
          createEl("span", {}, createEl("span", { className: dotClass }), label),
          createEl("span", { className: "muted" }, `${port} · ${statusText}`)
        );
      })
    )
  );
}
