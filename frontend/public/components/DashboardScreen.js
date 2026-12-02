/**
 * Main dashboard shell component connecting all 5 Centavo microservices.
 */

import { createEl } from "../utils/DomHelpers.js";
import { BrandLogo } from "./BrandLogo.js";
import { BudgetsView } from "./BudgetsView.js";
import { NotificationsView } from "./NotificationsView.js";
import { ReportsView } from "./ReportsView.js";
import { ResumenView } from "./ResumenView.js";
import { ServicesStatus } from "./ServicesStatus.js";
import { TransactionForm } from "./TransactionForm.js";
import { TransactionsList } from "./TransactionsList.js";

const NAV_TABS = [
  { id: "dashboard", label: "Resumen" },
  { id: "transactions", label: "Gastos e Ingresos" },
  { id: "budgets", label: "Presupuestos" },
  { id: "notifications", label: "Alertas" },
  { id: "reports", label: "Reportes" },
];

const MONTH_NAMES = [
  "Enero",
  "Febrero",
  "Marzo",
  "Abril",
  "Mayo",
  "Junio",
  "Julio",
  "Agosto",
  "Septiembre",
  "Octubre",
  "Noviembre",
  "Diciembre",
];

function formatMonthLabel(ym) {
  const [y, m] = String(ym || "").split("-").map(Number);
  return `${MONTH_NAMES[(m || 1) - 1]} ${y || ""}`.trim();
}

function shiftMonth(ym, delta) {
  const [y, m] = String(ym || "").split("-").map(Number);
  const d = new Date(y, (m || 1) - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export function DashboardScreen({
  user,
  activeTab = "dashboard",
  month,
  isSeedingDemo = false,
  transactionsState,
  budgetsState,
  notificationsState,
  reportsState,
  servicesHealth,
  onTabChange,
  onMonthChange,
  onSeedDemoData,
  onCreateTransaction,
  onDeleteTransaction,
  onCreateBudget,
  onDeleteBudget,
  onMarkAlertRead,
  onMarkAllAlertsRead,
  onDeleteAlert,
  onSaveSnapshot,
  onExportCsv,
  onRefresh,
  onLogout,
}) {
  const activeTabMeta = NAV_TABS.find((t) => t.id === activeTab) || NAV_TABS[0];
  const unreadCount = notificationsState?.unreadCount || 0;
  const currency = user?.currency || "USD";
  const txCount = transactionsState?.summary?.transaction_count ?? transactionsState?.items?.length ?? 0;

  let activeView;
  if (activeTab === "transactions") {
    activeView = createEl(
      "section",
      { id: "view-transactions", className: "view active" },
      TransactionForm({
        categories: transactionsState.categories,
        isSubmitting: transactionsState.isSubmitting,
        error: transactionsState.formError,
        onSubmit: onCreateTransaction,
      }),
      TransactionsList({
        transactions: transactionsState.items,
        currency,
        isLoading: transactionsState.isLoading,
        error: transactionsState.error,
        onDeleteTransaction,
      })
    );
  } else if (activeTab === "budgets") {
    activeView = BudgetsView({
      budgets: budgetsState.items,
      categories: transactionsState.categories,
      month,
      currency,
      isLoading: budgetsState.isLoading,
      isSubmitting: budgetsState.isSubmitting,
      error: budgetsState.error,
      formError: budgetsState.formError,
      onCreateBudget,
      onDeleteBudget,
    });
  } else if (activeTab === "notifications") {
    activeView = NotificationsView({
      alerts: notificationsState.items,
      unreadCount,
      month,
      isLoading: notificationsState.isLoading,
      error: notificationsState.error,
      onMarkRead: onMarkAlertRead,
      onMarkAllRead: onMarkAllAlertsRead,
      onDelete: onDeleteAlert,
    });
  } else if (activeTab === "reports") {
    activeView = ReportsView({
      report: reportsState.report,
      history: reportsState.history,
      month,
      currency,
      isLoading: reportsState.isLoading,
      isSaving: reportsState.isSaving,
      error: reportsState.error,
      message: reportsState.message,
      onSaveSnapshot,
      onExportCsv,
    });
  } else {
    activeView = ResumenView({
      summary: transactionsState.summary,
      transactions: transactionsState.items,
      budgetsState,
      currency,
      onNavigate: onTabChange,
    });
  }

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
          ...NAV_TABS.map((tab) =>
            createEl(
              "button",
              {
                className: `nav-item ${activeTab === tab.id ? "active" : ""}`.trim(),
                type: "button",
                "aria-current": activeTab === tab.id ? "page" : undefined,
                onClick: () => onTabChange && onTabChange(tab.id),
              },
              createEl("span", {}, tab.label),
              tab.id === "notifications" && unreadCount > 0
                ? createEl("span", { className: "badge badge-danger" }, String(unreadCount))
                : null
            )
          )
        )
      ),
      createEl(
        "div",
        { className: "sidebar-footer" },
        ServicesStatus({ health: servicesHealth }),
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
              user ? `${user.email} · ${currency}` : "—"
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
          createEl("h2", { id: "view-title" }, activeTabMeta.label),
          createEl(
            "div",
            { className: "month-picker" },
            createEl(
              "button",
              {
                id: "btn-prev-month",
                className: "icon-btn",
                type: "button",
                title: "Mes anterior",
                onClick: () => onMonthChange && onMonthChange(shiftMonth(month, -1)),
              },
              "‹"
            ),
            createEl("span", { id: "current-month-label", className: "month-label" }, formatMonthLabel(month)),
            createEl(
              "button",
              {
                id: "btn-next-month",
                className: "icon-btn",
                type: "button",
                title: "Mes siguiente",
                onClick: () => onMonthChange && onMonthChange(shiftMonth(month, 1)),
              },
              "›"
            )
          )
        ),
        createEl(
          "div",
          { className: "topbar-right" },
          txCount === 0
            ? createEl(
                "button",
                {
                  id: "btn-seed-demo",
                  className: "btn btn-ghost btn-sm",
                  type: "button",
                  disabled: isSeedingDemo,
                  onClick: onSeedDemoData,
                },
                isSeedingDemo ? "Cargando datos..." : "Cargar datos de ejemplo"
              )
            : null,
          createEl(
            "button",
            {
              id: "btn-refresh-dashboard",
              className: "btn btn-ghost btn-sm",
              type: "button",
              onClick: onRefresh,
            },
            "Actualizar"
          ),
          createEl(
            "button",
            {
              id: "btn-quick-tx",
              className: "btn btn-primary btn-sm",
              type: "button",
              onClick: () => onTabChange && onTabChange("transactions"),
            },
            "+ Registrar movimiento"
          )
        )
      ),
      unreadCount > 0 && activeTab !== "notifications"
        ? createEl(
            "div",
            { className: "alert-banner" },
            createEl(
              "span",
              {},
              `Tienes ${unreadCount} alerta${unreadCount === 1 ? "" : "s"} de presupuesto sin leer.`
            ),
            createEl(
              "button",
              {
                type: "button",
                className: "btn btn-ghost btn-sm",
                onClick: () => onTabChange && onTabChange("notifications"),
              },
              "Ver alertas"
            )
          )
        : null,
      activeView
    )
  );
}
