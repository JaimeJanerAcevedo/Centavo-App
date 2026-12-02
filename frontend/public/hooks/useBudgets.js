/**
 * Budgets state hook backed by useStore and BudgetsService.
 */

import {
  createBudgetRequest,
  deleteBudgetRequest,
  listBudgetsRequest,
} from "../services/BudgetsService.js";
import { useStore } from "./useStore.js";

export function useBudgets() {
  const { getState, setState } = useStore();

  const updateBudgets = (patch) => {
    setState((state) => ({
      budgets: { ...state.budgets, ...patch },
    }));
  };

  const loadBudgets = async (monthOverride) => {
    const { token } = getState().auth;
    if (!token) return [];
    const month = monthOverride || getState().ui.month;
    updateBudgets({ isLoading: true, error: "" });
    try {
      const data = await listBudgetsRequest(token, month);
      const items = Array.isArray(data.budgets) ? data.budgets : [];
      updateBudgets({
        items,
        summary: data.summary || null,
        isLoading: false,
        error: "",
      });
      return items;
    } catch (err) {
      updateBudgets({
        items: [],
        summary: null,
        isLoading: false,
        error: err.message || "No se pudieron cargar los presupuestos",
      });
      return [];
    }
  };

  const createBudget = async ({ category, limit_amount, alert_threshold, month }) => {
    const { token } = getState().auth;
    if (!token) return null;

    const limitNum = Number(limit_amount);
    if (!Number.isFinite(limitNum) || limitNum <= 0) {
      updateBudgets({ formError: "El límite debe ser mayor a 0." });
      return null;
    }

    const thresholdNum = Number(alert_threshold) / 100;
    const resolvedMonth = month || getState().ui.month;
    updateBudgets({ isSubmitting: true, formError: "" });
    try {
      const result = await createBudgetRequest(token, {
        category: String(category || "TOTAL").trim(),
        limit_amount: limitNum,
        alert_threshold: Number.isFinite(thresholdNum) && thresholdNum >= 0.1 && thresholdNum <= 1 ? thresholdNum : 0.8,
        month: resolvedMonth,
      });
      updateBudgets({ isSubmitting: false, formError: "" });
      await loadBudgets(resolvedMonth);
      return result.budget || null;
    } catch (err) {
      updateBudgets({
        isSubmitting: false,
        formError: err.message || "No se pudo guardar el presupuesto",
      });
      return null;
    }
  };

  const deleteBudget = async (id) => {
    const { token } = getState().auth;
    if (!token) return false;
    try {
      await deleteBudgetRequest(token, id);
      await loadBudgets();
      return true;
    } catch (err) {
      updateBudgets({ error: err.message || "No se pudo eliminar el presupuesto" });
      return false;
    }
  };

  return {
    loadBudgets,
    createBudget,
    deleteBudget,
  };
}
