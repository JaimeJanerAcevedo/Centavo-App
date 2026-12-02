/**
 * Reports service wrapper for reports-service (:8005).
 */

import { apiRequest, getServiceConfig } from "./ApiClient.js";

export function getMonthlyReportRequest(token, month) {
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  return apiRequest("reports", `/reports/monthly${query}`, {
    method: "GET",
    token,
  });
}

export function getReportHistoryRequest(token) {
  return apiRequest("reports", "/reports/history", {
    method: "GET",
    token,
  });
}

export function generateReportRequest(token, month) {
  return apiRequest("reports", "/reports/generate", {
    method: "POST",
    token,
    body: { month, format: "json" },
  });
}

export async function exportReportCsvRequest(token, month) {
  const baseUrl = getServiceConfig().reports;
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  const response = await fetch(`${baseUrl}/reports/export.csv${query}`, {
    method: "GET",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    throw new Error(`Error al exportar CSV (HTTP ${response.status})`);
  }
  return response.blob();
}
