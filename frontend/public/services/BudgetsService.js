/**
 * Budgets service wrapper for budgets-service (:8003).
 */

import { apiRequest } from "./ApiClient.js";

export function listBudgetsRequest(token, month) {
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  return apiRequest("budgets", `/budgets${query}`, {
    method: "GET",
    token,
  });
}

export function createBudgetRequest(token, payload) {
  return apiRequest("budgets", "/budgets", {
    method: "POST",
    token,
    body: payload,
  });
}

export function deleteBudgetRequest(token, id) {
  return apiRequest("budgets", `/budgets/${id}`, {
    method: "DELETE",
    token,
  });
}
