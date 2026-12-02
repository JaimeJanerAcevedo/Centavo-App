/**
 * Transactions state hook backed by useStore and TransactionsService.
 */

import {
  createTransactionRequest,
  deleteTransactionRequest,
  getCategoriesRequest,
  getTransactionsSummaryRequest,
  listTransactionsRequest,
} from "../services/TransactionsService.js";
import { useStore } from "./useStore.js";

export function useTransactions() {
  const { getState, setState } = useStore();

  const updateTransactions = (patch) => {
    setState((state) => ({
      transactions: { ...state.transactions, ...patch },
    }));
  };

  const loadSummary = async (monthOverride) => {
    const { token } = getState().auth;
    if (!token) {
      updateTransactions({ summary: null });
      return null;
    }
    const month = monthOverride || getState().ui.month;
    try {
      const summary = await getTransactionsSummaryRequest(token, month);
      updateTransactions({ summary });
      return summary;
    } catch {
      return null;
    }
  };

  const loadCategories = async () => {
    try {
      const data = await getCategoriesRequest();
      const expense = Array.isArray(data.expense)
        ? data.expense
        : getState().transactions.categories.expense;
      const income = Array.isArray(data.income)
        ? data.income
        : getState().transactions.categories.income;
      updateTransactions({
        categories: { expense, income },
      });
      return { expense, income };
    } catch {
      return getState().transactions.categories;
    }
  };

  const loadTransactions = async (filters = {}) => {
    const { token } = getState().auth;
    if (!token) {
      updateTransactions({ items: [], isLoading: false, error: "" });
      return [];
    }

    const month = filters.month !== undefined ? filters.month : getState().ui.month;
    updateTransactions({ isLoading: true, error: "" });
    try {
      const data = await listTransactionsRequest(token, { ...filters, month });
      const items = Array.isArray(data.transactions) ? data.transactions : [];
      updateTransactions({
        items,
        isLoading: false,
        error: "",
      });
      return items;
    } catch (err) {
      updateTransactions({
        items: [],
        isLoading: false,
        error: err.message || "No se pudieron cargar las transacciones",
      });
      return [];
    }
  };

  const createTransaction = async ({ type, amount, description, category, date, notes = "" }) => {
    const { token } = getState().auth;
    if (!token) {
      updateTransactions({ formError: "Debes iniciar sesión para registrar movimientos." });
      return null;
    }

    const numericAmount = Number(amount);
    if (!Number.isFinite(numericAmount) || numericAmount <= 0) {
      updateTransactions({ formError: "El monto debe ser un número mayor a 0." });
      return null;
    }

    updateTransactions({ isSubmitting: true, formError: "" });
    try {
      const result = await createTransactionRequest(token, {
        type: type || "expense",
        amount: numericAmount,
        description: String(description || "").trim(),
        category: String(category || "").trim() || "auto",
        date: String(date || "").trim() || undefined,
        notes: String(notes || "").trim(),
      });
      updateTransactions({ isSubmitting: false, formError: "" });
      await loadTransactions();
      return result.transaction || null;
    } catch (err) {
      updateTransactions({
        isSubmitting: false,
        formError: err.message || "No se pudo registrar la transacción",
      });
      return null;
    }
  };

  const deleteTransaction = async (id) => {
    const { token } = getState().auth;
    if (!token) return false;
    try {
      await deleteTransactionRequest(token, id);
      await loadTransactions();
      return true;
    } catch (err) {
      updateTransactions({ error: err.message || "No se pudo eliminar la transacción" });
      return false;
    }
  };

  return {
    get transactionsState() {
      return getState().transactions;
    },
    loadCategories,
    loadSummary,
    loadTransactions,
    createTransaction,
    deleteTransaction,
  };
}
