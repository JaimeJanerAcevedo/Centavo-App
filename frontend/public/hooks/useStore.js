/**
 * Functional reactive store for Centavo frontend scaffold (no classes).
 */

const initialState = {
  auth: {
    token: localStorage.getItem("centavo_token") || "",
    user: null,
    isLoading: false,
    isCheckingSession: Boolean(localStorage.getItem("centavo_token")),
    error: "",
  },
  transactions: {
    items: [],
    isLoading: false,
    error: "",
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
