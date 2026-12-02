/**
 * Login & Register screen component wired to auth-service via useAuth callbacks.
 * Uses existing styles.css classes without modifying global styles.
 */

import { createEl } from "../utils/DomHelpers.js";
import { BrandLogo } from "./BrandLogo.js";

export function LoginScreen({
  mode = "login",
  isLoading = false,
  error = "",
  onModeChange,
  onLogin,
  onRegister,
  onDemoLogin,
}) {
  const isRegister = mode === "register";

  const nameInput = createEl("input", {
    type: "text",
    id: "register-name",
    name: "name",
    required: true,
    placeholder: "Tu nombre",
    disabled: isLoading,
  });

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
    minLength: 6,
    placeholder: "••••••••",
    autocomplete: isRegister ? "new-password" : "current-password",
    disabled: isLoading,
  });

  const currencySelect = createEl(
    "select",
    { id: "register-currency", name: "currency", disabled: isLoading },
    ...["USD", "COP", "MXN", "EUR", "ARS", "CLP", "PEN", "BRL"].map((curr) =>
      createEl("option", { value: curr }, curr)
    )
  );

  const handleSubmit = (event) => {
    event.preventDefault();
    if (isLoading) return;
    if (isRegister) {
      onRegister({
        name: nameInput.value,
        email: emailInput.value,
        password: passwordInput.value,
        currency: currencySelect.value,
      });
    } else {
      onLogin(emailInput.value, passwordInput.value);
    }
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
          createEl("p", { className: "muted" }, "Finanzas personales con microservicios.")
        )
      ),
      createEl(
        "div",
        { className: "auth-tabs" },
        createEl(
          "button",
          {
            type: "button",
            className: `tab-btn ${!isRegister ? "active" : ""}`.trim(),
            onClick: () => onModeChange && onModeChange("login"),
          },
          "Iniciar sesión"
        ),
        createEl(
          "button",
          {
            type: "button",
            className: `tab-btn ${isRegister ? "active" : ""}`.trim(),
            onClick: () => onModeChange && onModeChange("register"),
          },
          "Crear cuenta"
        )
      ),
      createEl(
        "form",
        { id: "login-form", className: "auth-form", onSubmit: handleSubmit },
        isRegister ? createEl("label", {}, "Nombre", nameInput) : null,
        createEl("label", {}, "Correo electrónico", emailInput),
        createEl("label", {}, "Contraseña", passwordInput),
        isRegister ? createEl("label", {}, "Moneda", currencySelect) : null,
        createEl(
          "button",
          {
            type: "submit",
            className: "btn btn-primary btn-full",
            disabled: isLoading,
          },
          isLoading
            ? isRegister
              ? "Creando cuenta..."
              : "Ingresando..."
            : isRegister
              ? "Crear cuenta"
              : "Entrar a Centavo"
        ),
        !isRegister
          ? createEl(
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
          : null
      ),
      error ? createEl("p", { id: "auth-error", className: "form-error", role: "alert" }, error) : null
    )
  );
}
