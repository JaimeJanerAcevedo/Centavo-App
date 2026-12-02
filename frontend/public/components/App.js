/**
 * Root functional component orchestrating auth state and dashboard rendering.
 */

import { useAuth } from "../hooks/useAuth.js";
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
  const { getState, subscribe } = useStore();
  const auth = useAuth();
  const transactions = useTransactions();

  let loadedForUserId = null;

  const handleLogin = async (email, password) => {
    const user = await auth.login(email, password);
    if (user) {
      loadedForUserId = user.id;
      await transactions.loadTransactions();
    }
  };

  const handleDemoLogin = async () => {
    const user = await auth.loginDemo();
    if (user) {
      loadedForUserId = user.id;
      await transactions.loadTransactions();
    }
  };

  const handleLogout = () => {
    loadedForUserId = null;
    auth.logout();
  };

  const handleRefresh = () => {
    transactions.loadTransactions();
  };

  const render = (state) => {
    let view;
    if (state.auth.isCheckingSession) {
      view = SessionLoadingScreen();
    } else if (!state.auth.user) {
      view = LoginScreen({
        isLoading: state.auth.isLoading,
        error: state.auth.error,
        onLogin: handleLogin,
        onDemoLogin: handleDemoLogin,
      });
    } else {
      view = DashboardScreen({
        user: state.auth.user,
        transactions: state.transactions.items,
        isLoading: state.transactions.isLoading,
        error: state.transactions.error,
        onRefresh: handleRefresh,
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
      transactions.loadTransactions();
    }
  });

  return unsubscribe;
}
