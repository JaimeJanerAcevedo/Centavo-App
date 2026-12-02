/**
 * Notifications state hook backed by useStore and NotificationsService.
 */

import {
  deleteNotificationRequest,
  listNotificationsRequest,
  markAllNotificationsReadRequest,
  markNotificationReadRequest,
} from "../services/NotificationsService.js";
import { useStore } from "./useStore.js";

export function useNotifications() {
  const { getState, setState } = useStore();

  const updateNotifications = (patch) => {
    setState((state) => ({
      notifications: { ...state.notifications, ...patch },
    }));
  };

  const loadNotifications = async (monthOverride) => {
    const { token } = getState().auth;
    if (!token) return [];
    const month = monthOverride || getState().ui.month;
    updateNotifications({ isLoading: true, error: "" });
    try {
      const data = await listNotificationsRequest(token, month);
      const items = Array.isArray(data.alerts) ? data.alerts : [];
      updateNotifications({
        items,
        unreadCount: Number(data.unread_count || 0),
        isLoading: false,
        error: "",
      });
      return items;
    } catch (err) {
      updateNotifications({
        items: [],
        unreadCount: 0,
        isLoading: false,
        error: err.message || "No se pudieron cargar las alertas",
      });
      return [];
    }
  };

  const markRead = async (id) => {
    const { token } = getState().auth;
    if (!token) return;
    try {
      await markNotificationReadRequest(token, id);
      await loadNotifications();
    } catch (err) {
      updateNotifications({ error: err.message || "No se pudo actualizar la alerta" });
    }
  };

  const markAllRead = async () => {
    const { token } = getState().auth;
    if (!token) return;
    try {
      await markAllNotificationsReadRequest(token);
      await loadNotifications();
    } catch (err) {
      updateNotifications({ error: err.message || "No se pudieron marcar las alertas" });
    }
  };

  const deleteNotification = async (id) => {
    const { token } = getState().auth;
    if (!token) return;
    try {
      await deleteNotificationRequest(token, id);
      await loadNotifications();
    } catch (err) {
      updateNotifications({ error: err.message || "No se pudo eliminar la alerta" });
    }
  };

  return {
    loadNotifications,
    markRead,
    markAllRead,
    deleteNotification,
  };
}
