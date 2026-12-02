/**
 * Main dashboard shell component displaying the sidebar, header, and transactions list.
 */

import { createEl } from "../utils/DomHelpers.js";
import { BrandLogo } from "./BrandLogo.js";
import { TransactionForm } from "./TransactionForm.js";
import { TransactionsList } from "./TransactionsList.js";

export function DashboardScreen({
  user,
  transactions = [],
  categories,
  isLoading = false,
  isSubmitting = false,
  error = "",
  formError = "",
  onCreateTransaction,
  onRefresh,
  onLogout,
}) {
  return createEl(
    "div",
    { id: "app-shell", className: "app-shell" },
    createEl(
      "aside",
      { className: "sidebar" },
      createEl(
        "div",
        { className: "sidebar-top" },
        createEl(
          "div",
          { className: "brand-inline" },
          BrandLogo({ small: true }),
          createEl("span", { className: "brand-name" }, "Centavo")
        ),
        createEl(
          "nav",
          { className: "nav-menu", "aria-label": "Navegación principal" },
          createEl(
            "button",
            { className: "nav-item active", type: "button", "aria-current": "page" },
            createEl("span", {}, "Transacciones")
          )
        )
      ),
      createEl(
        "div",
        { className: "sidebar-footer" },
        createEl(
          "div",
          { className: "user-card" },
          createEl(
            "div",
            { className: "user-info" },
            createEl("div", { id: "user-name", className: "user-name" }, user?.name || "—"),
            createEl(
              "div",
              { id: "user-email", className: "user-email" },
              user ? `${user.email} · ${user.currency || "USD"}` : "—"
            )
          ),
          createEl(
            "button",
            {
              id: "btn-logout",
              className: "btn btn-ghost btn-sm",
              type: "button",
              title: "Cerrar sesión",
              onClick: onLogout,
            },
            "Salir"
          )
        )
      )
    ),
    createEl(
      "main",
      { className: "main-content" },
      createEl(
        "header",
        { className: "topbar" },
        createEl(
          "div",
          { className: "topbar-left" },
          createEl("h2", { id: "view-title" }, "Transacciones")
        ),
        createEl(
          "div",
          { className: "topbar-right" },
          createEl(
            "button",
            {
              id: "btn-refresh-transactions",
              className: "btn btn-ghost btn-sm",
              type: "button",
              disabled: isLoading,
              onClick: onRefresh,
            },
            isLoading ? "Actualizando..." : "Actualizar"
          )
        )
      ),
      createEl(
        "section",
        { id: "view-transactions", className: "view active" },
        TransactionForm({
          categories,
          isSubmitting,
          error: formError,
          onSubmit: onCreateTransaction,
        }),
        TransactionsList({
          transactions,
          currency: user?.currency || "USD",
          isLoading,
          error,
        })
      )
    )
  );
}
