/**
 * Health check service wrapper for all Centavo microservices.
 */

import { apiRequest } from "./ApiClient.js";

const SERVICE_KEYS = ["auth", "transactions", "budgets", "notifications", "reports"];

export async function checkAllServicesHealth() {
  const entries = await Promise.all(
    SERVICE_KEYS.map(async (key) => {
      try {
        const res = await apiRequest(key, "/health", { method: "GET" });
        return [key, res?.status === "ok"];
      } catch {
        return [key, false];
      }
    })
  );
  return Object.fromEntries(entries);
}
