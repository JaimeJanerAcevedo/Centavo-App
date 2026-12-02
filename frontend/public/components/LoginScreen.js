/**
 * Login screen component wired to auth-service via useAuth callbacks.
 * Uses existing styles.css classes without modifying global styles.
 */

import { createEl } from "../utils/DomHelpers.js";
import { BrandLogo } from "./BrandLogo.js";

export function LoginScreen({ isLoading = false, error = "", onLogin, onDemoLogin }) {
  const emailInput = createEl("input", {
    type: "email",
    id: "login-email",
    name: "email",
    required: true,
    placeholder: "tu@correo.com",
    autocomplete: "email",
    disabled: isLoading,
  });

  const passwordInput = createEl("input", {
    type: "password",
    id: "login-password",
    name: "password",
    required: true,
    placeholder: "••••••••",
    autocomplete: "current-password",
    disabled: isLoading,
  });

  const handleSubmit = (event) => {
    event.preventDefault();
    if (isLoading) return;
    onLogin(emailInput.value, passwordInput.value);
  };

  return createEl(
    "div",
    { id: "auth-screen", className: "auth-screen" },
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
          createEl("p", { className: "muted" }, "Inicia sesión para ver tus transacciones.")
        )
      ),
      createEl(
        "form",
        { id: "login-form", className: "auth-form", onSubmit: handleSubmit },
        createEl("label", {}, "Correo electrónico", emailInput),
        createEl("label", {}, "Contraseña", passwordInput),
        createEl(
          "button",
          {
            type: "submit",
            className: "btn btn-primary btn-full",
            disabled: isLoading,
          },
          isLoading ? "Ingresando..." : "Entrar a Centavo"
        ),
        createEl(
          "button",
          {
            type: "button",
            id: "btn-demo-login",
            className: "btn btn-ghost btn-full",
            disabled: isLoading,
            onClick: () => {
              if (!isLoading) onDemoLogin();
            },
          },
          "Probar con cuenta Demo (demo@centavo.app)"
        )
      ),
      error ? createEl("p", { id: "auth-error", className: "form-error", role: "alert" }, error) : null
    )
  );
}
