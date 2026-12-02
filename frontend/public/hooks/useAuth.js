/**
 * Authentication state hook backed by useStore and AuthService.
 */

import { setUnauthorizedHandler } from "../services/ApiClient.js";
import { loginRequest, verifySessionRequest } from "../services/AuthService.js";
import { useStore } from "./useStore.js";

const TOKEN_STORAGE_KEY = "centavo_token";

export function useAuth() {
  const { getState, setState } = useStore();

  const updateAuth = (patch) => {
    setState((state) => ({
      auth: { ...state.auth, ...patch },
    }));
  };

  const logout = () => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setState((state) => ({
      auth: {
        ...state.auth,
        token: "",
        user: null,
        isLoading: false,
        isCheckingSession: false,
        error: "",
      },
      transactions: {
        ...state.transactions,
        items: [],
        isLoading: false,
        isSubmitting: false,
        error: "",
        formError: "",
      },
    }));
  };

  setUnauthorizedHandler(logout);

  const login = async (email, password) => {
    updateAuth({ isLoading: true, error: "" });
    try {
      const result = await loginRequest({ email: email.trim(), password });
      localStorage.setItem(TOKEN_STORAGE_KEY, result.token);
      updateAuth({
        token: result.token,
        user: result.user,
        isLoading: false,
        isCheckingSession: false,
        error: "",
      });
      return result.user;
    } catch (err) {
      updateAuth({
        isLoading: false,
        error: err.message || "No se pudo iniciar sesión",
      });
      return null;
    }
  };

  const loginDemo = () => login("demo@centavo.app", "demo1234");

  const verifySession = async () => {
    const { token } = getState().auth;
    if (!token) {
      updateAuth({ isCheckingSession: false });
      return null;
    }

    updateAuth({ isCheckingSession: true, error: "" });
    try {
      const result = await verifySessionRequest(token);
      if (result.valid && result.user) {
        updateAuth({
          user: result.user,
          isCheckingSession: false,
          error: "",
        });
        return result.user;
      }
      logout();
      return null;
    } catch {
      logout();
      return null;
    }
  };

  return {
    get authState() {
      return getState().auth;
    },
    login,
    loginDemo,
    verifySession,
    logout,
  };
}
