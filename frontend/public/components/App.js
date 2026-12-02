/**
 * Root functional component orchestrating auth state and all 5 microservices in real time.
 */

import { useAuth } from "../hooks/useAuth.js";
import { useBudgets } from "../hooks/useBudgets.js";
import { useNotifications } from "../hooks/useNotifications.js";
import { useReports } from "../hooks/useReports.js";
import { useServicesHealth } from "../hooks/useServicesHealth.js";
import { useStore } from "../hooks/useStore.js";
import { useTransactions } from "../hooks/useTransactions.js";
import { createEl } from "../utils/DomHelpers.js";
import { BrandLogo } from "./BrandLogo.js";
import { DashboardScreen } from "./DashboardScreen.js";
import { LoginScreen } from "./LoginScreen.js";

function SessionLoadingScreen() {
  return createEl(
    "div",
    { className: "auth-screen" },
    createEl(
      "div",
      { className: "auth-card" },
      createEl(
        "div",
        { className: "auth-brand" },
        BrandLogo(),
        createEl(
          "div",
          {},
          createEl("h1", {}, "Centavo"),
          createEl("p", { className: "muted" }, "Verificando sesión...")
        )
      )
    )
  );
}

export function mountApp(rootElement) {
  const { getState, setState, subscribe } = useStore();
  const auth = useAuth();
  const transactions = useTransactions();
  const budgets = useBudgets();
  const notifications = useNotifications();
  const reports = useReports();
  const servicesHealth = useServicesHealth();

  let loadedForUserId = null;
  let authMode = "login";

  const loadAllData = async (monthOverride) => {
    const month = monthOverride || getState().ui.month;
    await Promise.all([
      servicesHealth.checkHealth(),
      transactions.loadCategories(),
      transactions.loadSummary(month),
      transactions.loadTransactions({ month }),
      budgets.loadBudgets(month),
      notifications.loadNotifications(month),
      reports.loadMonthlyReport(month),
    ]);
  };

  const handleLogin = async (email, password) => {
    const user = await auth.login(email, password);
    if (user) {
      loadedForUserId = user.id;
      await loadAllData();
    }
  };

  const handleRegister = async (payload) => {
    const user = await auth.register(payload);
    if (user) {
      loadedForUserId = user.id;
      await loadAllData();
    }
  };

  const handleDemoLogin = async () => {
    const user = await auth.loginDemo();
    if (user) {
      loadedForUserId = user.id;
      await loadAllData();
    }
  };

  const handleLogout = () => {
    loadedForUserId = null;
    auth.logout();
  };

  const handleTabChange = (tabId) => {
    setState((state) => ({
      ui: { ...state.ui, activeTab: tabId },
    }));
    const month = getState().ui.month;
    if (tabId === "dashboard") {
      transactions.loadSummary(month);
      budgets.loadBudgets(month);
    } else if (tabId === "budgets") {
      budgets.loadBudgets(month);
    } else if (tabId === "notifications") {
      notifications.loadNotifications(month);
    } else if (tabId === "reports") {
      reports.loadMonthlyReport(month);
    }
  };

  const handleMonthChange = async (month) => {
    setState((state) => ({
      ui: { ...state.ui, month },
    }));
    await loadAllData(month);
  };

  const handleSeedDemoData = async () => {
    const m = getState().ui.month;
    setState((state) => ({ ui: { ...state.ui, isSeedingDemo: true } }));
    try {
      const sampleBudgets = [
        { category: "TOTAL", limit_amount: 1500, alert_threshold: 80, month: m },
        { category: "Alimentación", limit_amount: 350, alert_threshold: 80, month: m },
        { category: "Transporte", limit_amount: 180, alert_threshold: 80, month: m },
        { category: "Entretenimiento", limit_amount: 100, alert_threshold: 80, month: m },
      ];
      for (const b of sampleBudgets) {
        await budgets.createBudget(b);
      }

      const sampleTxs = [
        { type: "income", amount: 2600, description: "Salario mensual", date: `${m}-01`, category: "auto" },
        { type: "income", amount: 420, description: "Proyecto freelance web", date: `${m}-03`, category: "auto" },
        { type: "expense", amount: 650, description: "Alquiler departamento", date: `${m}-02`, category: "auto" },
        { type: "expense", amount: 142, description: "Supermercado compras de la semana", date: `${m}-04`, category: "auto" },
        { type: "expense", amount: 58, description: "Uber y gasolina", date: `${m}-05`, category: "auto" },
        { type: "expense", amount: 125, description: "Restaurante cena con amigos", date: `${m}-06`, category: "auto" },
        { type: "expense", amount: 118, description: "Supermercado y café", date: `${m}-07`, category: "auto" },
        { type: "expense", amount: 115, description: "Netflix, Spotify y concierto", date: `${m}-08`, category: "auto" },
      ];
      for (const t of sampleTxs) {
        await transactions.createTransaction(t);
      }
      await loadAllData(m);
    } finally {
      setState((state) => ({ ui: { ...state.ui, isSeedingDemo: false } }));
    }
  };

  const handleCreateTransaction = async (payload) => {
    const created = await transactions.createTransaction(payload);
    if (created) {
      const txMonth = String(created.date || "").slice(0, 7) || getState().ui.month;
      if (txMonth !== getState().ui.month) {
        setState((state) => ({ ui: { ...state.ui, month: txMonth } }));
      }
      await loadAllData(txMonth);
    }
  };

  const handleDeleteTransaction = async (id) => {
    const deleted = await transactions.deleteTransaction(id);
    if (deleted) {
      await loadAllData(getState().ui.month);
    }
  };

  const handleCreateBudget = async (payload) => {
    const created = await budgets.createBudget(payload);
    if (created) {
      await loadAllData(getState().ui.month);
    }
  };

  const handleDeleteBudget = async (id) => {
    const deleted = await budgets.deleteBudget(id);
    if (deleted) {
      await loadAllData(getState().ui.month);
    }
  };

  const render = (state) => {
    let view;
    if (state.auth.isCheckingSession) {
      view = SessionLoadingScreen();
    } else if (!state.auth.user) {
      view = LoginScreen({
        mode: authMode,
        isLoading: state.auth.isLoading,
        error: state.auth.error,
        onModeChange: (nextMode) => {
          authMode = nextMode;
          render(getState());
        },
        onLogin: handleLogin,
        onRegister: handleRegister,
        onDemoLogin: handleDemoLogin,
      });
    } else {
      view = DashboardScreen({
        user: state.auth.user,
        activeTab: state.ui.activeTab,
        month: state.ui.month,
        isSeedingDemo: state.ui.isSeedingDemo,
        transactionsState: state.transactions,
        budgetsState: state.budgets,
        notificationsState: state.notifications,
        reportsState: state.reports,
        servicesHealth: state.servicesHealth,
        onTabChange: handleTabChange,
        onMonthChange: handleMonthChange,
        onSeedDemoData: handleSeedDemoData,
        onCreateTransaction: handleCreateTransaction,
        onDeleteTransaction: handleDeleteTransaction,
        onCreateBudget: handleCreateBudget,
        onDeleteBudget: handleDeleteBudget,
        onMarkAlertRead: notifications.markRead,
        onMarkAllAlertsRead: notifications.markAllRead,
        onDeleteAlert: notifications.deleteNotification,
        onSaveSnapshot: () => reports.saveReportSnapshot(state.ui.month),
        onExportCsv: () => reports.downloadCsv(state.ui.month),
        onRefresh: () => loadAllData(state.ui.month),
        onLogout: handleLogout,
      });
    }

    rootElement.replaceChildren(view);
  };

  const unsubscribe = subscribe(render);
  render(getState());

  auth.verifySession().then((user) => {
    if (user && loadedForUserId !== user.id) {
      loadedForUserId = user.id;
      loadAllData();
    }
  });

  return unsubscribe;
}
