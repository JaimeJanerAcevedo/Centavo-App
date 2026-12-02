/**
 * Notifications service wrapper for notifications-service (:8004).
 */

import { apiRequest } from "./ApiClient.js";

export function listNotificationsRequest(token, month) {
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  return apiRequest("notifications", `/notifications${query}`, {
    method: "GET",
    token,
  });
}

export function markNotificationReadRequest(token, id) {
  return apiRequest("notifications", `/notifications/${id}/read`, {
    method: "PATCH",
    token,
  });
}

export function markAllNotificationsReadRequest(token) {
  return apiRequest("notifications", "/notifications/read-all", {
    method: "POST",
    token,
  });
}

export function deleteNotificationRequest(token, id) {
  return apiRequest("notifications", `/notifications/${id}`, {
    method: "DELETE",
    token,
  });
}
