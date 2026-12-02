/**
 * Transactions state hook backed by useStore and TransactionsService.
 */

import { listTransactionsRequest } from "../services/TransactionsService.js";
import { useStore } from "./useStore.js";

export function useTransactions() {
  const { getState, setState } = useStore();

  const updateTransactions = (patch) => {
    setState((state) => ({
      transactions: { ...state.transactions, ...patch },
    }));
  };

  const loadTransactions = async (filters = {}) => {
    const { token } = getState().auth;
    if (!token) {
      updateTransactions({ items: [], isLoading: false, error: "" });
      return [];
    }

    updateTransactions({ isLoading: true, error: "" });
    try {
      const data = await listTransactionsRequest(token, filters);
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

  const clearTransactions = () => {
    updateTransactions({ items: [], isLoading: false, error: "" });
  };

  return {
    get transactionsState() {
      return getState().transactions;
    },
    loadTransactions,
    clearTransactions,
  };
}
