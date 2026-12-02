/**
 * Transactions service wrapper for transactions-service (:8002).
 */

import { apiRequest } from "./ApiClient.js";

export function listTransactionsRequest(token, { month } = {}) {
  const params = new URLSearchParams();
  if (month) {
    params.set("month", month);
  }
  const query = params.toString();
  const path = query ? `/transactions?${query}` : "/transactions";

  return apiRequest("transactions", path, {
    method: "GET",
    token,
  });
}

export function getTransactionsSummaryRequest(token, month) {
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  return apiRequest("transactions", `/transactions/summary${query}`, {
    method: "GET",
    token,
  });
}

export function getCategoriesRequest() {
  return apiRequest("transactions", "/transactions/categories", {
    method: "GET",
  });
}

export function createTransactionRequest(token, payload) {
  return apiRequest("transactions", "/transactions", {
    method: "POST",
    token,
    body: payload,
  });
}

export function deleteTransactionRequest(token, id) {
  return apiRequest("transactions", `/transactions/${id}`, {
    method: "DELETE",
    token,
  });
}
