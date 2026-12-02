/**
 * Notifications / Alerts view component connected to notifications-service (:8004).
 */

import { createEl } from "../utils/DomHelpers.js";

function AlertItem({ alert, onMarkRead, onDelete }) {
  const severity = alert.severity || "warning";
  const isRead = Boolean(alert.is_read);
  const itemClass = `alert-item ${severity} ${isRead ? "read" : ""}`.trim();
  const pillClass =
    severity === "exceeded"
      ? "pill pill-exceeded"
      : severity === "warning"
        ? "pill pill-warning"
        : "pill pill-muted";
  const severityLabel =
    severity === "exceeded" ? "Sobregasto" : severity === "warning" ? "Advertencia" : "Info";

  return createEl(
    "div",
    { className: itemClass },
    createEl(
      "div",
      {},
      createEl(
        "div",
        { className: "form-actions" },
        createEl("span", { className: pillClass }, severityLabel),
        createEl("strong", {}, alert.title || "Alerta de presupuesto")
      ),
      createEl("p", { className: "small muted mt-16" }, alert.message || "")
    ),
    createEl(
      "div",
      { className: "form-actions" },
      !isRead
        ? createEl(
            "button",
            {
              type: "button",
              className: "btn btn-ghost btn-sm",
              onClick: () => onMarkRead && onMarkRead(alert.id),
            },
            "Marcar leída"
          )
        : null,
      createEl(
        "button",
        {
          type: "button",
          className: "btn btn-danger-ghost btn-sm",
          onClick: () => onDelete && onDelete(alert.id),
        },
        "Eliminar"
      )
    )
  );
}

export function NotificationsView({
  alerts = [],
  unreadCount = 0,
  month,
  isLoading = false,
  error = "",
  onMarkRead,
  onMarkAllRead,
  onDelete,
}) {
  let listBody;
  if (isLoading) {
    listBody = createEl("div", { className: "empty-state" }, "Cargando alertas...");
  } else if (alerts.length === 0) {
    listBody = createEl(
      "div",
      { className: "empty-state" },
      `Sin alertas de sobregasto para ${month}. Cuando un gasto alcance el umbral de un presupuesto aparecerá aquí.`
    );
  } else {
    listBody = createEl(
      "div",
      { className: "alerts-list" },
      ...alerts.map((alert) => AlertItem({ alert, onMarkRead, onDelete }))
    );
  }

  return createEl(
    "section",
    { id: "view-notifications", className: "view active" },
    createEl(
      "div",
      { className: "card" },
      createEl(
        "div",
        { className: "card-header wrap" },
        createEl("h3", {}, `Alertas de sobregasto (${unreadCount} sin leer)`),
        unreadCount > 0
          ? createEl(
              "button",
              {
                type: "button",
                className: "btn btn-ghost btn-sm",
                onClick: onMarkAllRead,
              },
              "Marcar todas leídas"
            )
          : null
      ),
      error ? createEl("p", { className: "form-error", role: "alert" }, error) : null,
      listBody
    )
  );
}
