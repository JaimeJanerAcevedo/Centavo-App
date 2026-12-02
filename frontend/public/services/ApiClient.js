/**
 * Centralized HTTP client for Centavo microservices.
 * All network requests from the frontend pass through this module.
 */

const DEFAULT_CONFIG = {
  auth: "http://127.0.0.1:8001",
  transactions: "http://127.0.0.1:8002",
  budgets: "http://127.0.0.1:8003",
  notifications: "http://127.0.0.1:8004",
  reports: "http://127.0.0.1:8005",
};

let unauthorizedHandler = null;

export function getServiceConfig() {
  return window.CENTAVO_CONFIG || DEFAULT_CONFIG;
}

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === "function" ? handler : null;
}

export async function apiRequest(serviceKey, path, options = {}) {
  const config = getServiceConfig();
  const baseUrl = config[serviceKey];
  if (!baseUrl) {
    throw new Error(`Servicio desconocido: ${serviceKey}`);
  }

  const { token = "", headers: customHeaders = {}, body, ...rest } = options;
  const headers = { ...customHeaders };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (body !== undefined && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  let response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...rest,
      headers,
      body: body !== undefined && typeof body !== "string" ? JSON.stringify(body) : body,
    });
  } catch {
    throw new Error(`No se pudo conectar con ${serviceKey}-service`);
  }

  const data = await response.json().catch(() => ({}));

  if (response.status === 401 && serviceKey !== "auth") {
    if (unauthorizedHandler) {
      unauthorizedHandler();
    }
    throw new Error("Sesión expirada. Inicia sesión nuevamente.");
  }

  if (!response.ok) {
    throw new Error(data.error || `Error HTTP ${response.status}`);
  }

  return data;
}
