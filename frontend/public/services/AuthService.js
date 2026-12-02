/**
 * Authentication service wrapper for auth-service (:8001).
 */

import { apiRequest } from "./ApiClient.js";

export function loginRequest({ email, password }) {
  return apiRequest("auth", "/auth/login", {
    method: "POST",
    body: { email, password },
  });
}

export function registerRequest({ name, email, password, currency = "USD" }) {
  return apiRequest("auth", "/auth/register", {
    method: "POST",
    body: { name, email, password, currency },
  });
}

export function verifySessionRequest(token) {
  return apiRequest("auth", "/auth/verify", {
    method: "GET",
    token,
  });
}
