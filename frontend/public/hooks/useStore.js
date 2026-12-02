/**
 * Functional reactive store for Centavo frontend (no classes).
 */

function getCurrentMonthStr() {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  return `${year}-${month}`;
}

const DEFAULT_CATEGORIES = {
  expense: [
    "Alimentación",
    "Transporte",
    "Vivienda",
    "Servicios",
    "Entretenimiento",
    "Salud",
    "Compras",
    "Educación",
    "Otros",
  ],
  income: ["Salario", "Freelance", "Inversiones", "Otros Ingresos"],
};

const initialState = {
  ui: {
    activeTab: "dashboard",
    month: getCurrentMonthStr(),
    isSeedingDemo: false,
  },
  auth: {
    token: localStorage.getItem("centavo_token") || "",
    user: null,
    isLoading: false,
    isCheckingSession: Boolean(localStorage.getItem("centavo_token")),
    error: "",
  },
  transactions: {
    items: [],
    summary: null,
    categories: DEFAULT_CATEGORIES,
    isLoading: false,
    isSubmitting: false,
    error: "",
    formError: "",
  },
  budgets: {
    items: [],
    summary: null,
    isLoading: false,
    isSubmitting: false,
    error: "",
    formError: "",
  },
  notifications: {
    items: [],
    unreadCount: 0,
    isLoading: false,
    error: "",
  },
  reports: {
    report: null,
    history: [],
    isLoading: false,
    isSaving: false,
    error: "",
    message: "",
  },
  servicesHealth: {
    auth: null,
    transactions: null,
    budgets: null,
    notifications: null,
    reports: null,
  },
};

let currentState = initialState;
const listeners = new Set();

function notifyListeners() {
  listeners.forEach((listener) => listener(currentState));
}

export function useStore() {
  const getState = () => currentState;

  const setState = (updater) => {
    const patch = typeof updater === "function" ? updater(currentState) : updater;
    currentState = { ...currentState, ...patch };
    notifyListeners();
  };

  const subscribe = (listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  };

  return { getState, setState, subscribe };
}
