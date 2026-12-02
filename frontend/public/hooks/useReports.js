/**
 * Reports state hook backed by useStore and ReportsService.
 */

import {
  exportReportCsvRequest,
  generateReportRequest,
  getMonthlyReportRequest,
  getReportHistoryRequest,
} from "../services/ReportsService.js";
import { useStore } from "./useStore.js";

export function useReports() {
  const { getState, setState } = useStore();

  const updateReports = (patch) => {
    setState((state) => ({
      reports: { ...state.reports, ...patch },
    }));
  };

  const loadMonthlyReport = async (monthOverride) => {
    const { token } = getState().auth;
    if (!token) return null;
    const month = monthOverride || getState().ui.month;
    updateReports({ isLoading: true, error: "", message: "" });
    try {
      const [monthly, historyData] = await Promise.all([
        getMonthlyReportRequest(token, month),
        getReportHistoryRequest(token).catch(() => ({ history: [] })),
      ]);
      updateReports({
        report: monthly.report || null,
        history: Array.isArray(historyData.history) ? historyData.history : [],
        isLoading: false,
        error: "",
      });
      return monthly.report || null;
    } catch (err) {
      updateReports({
        report: null,
        isLoading: false,
        error: err.message || "No se pudo generar el reporte mensual",
      });
      return null;
    }
  };

  const saveReportSnapshot = async (monthOverride) => {
    const { token } = getState().auth;
    if (!token) return null;
    const month = monthOverride || getState().ui.month;
    updateReports({ isSaving: true, error: "", message: "" });
    try {
      const data = await generateReportRequest(token, month);
      const historyData = await getReportHistoryRequest(token).catch(() => ({ history: [] }));
      updateReports({
        report: data.report || getState().reports.report,
        history: Array.isArray(historyData.history) ? historyData.history : getState().reports.history,
        isSaving: false,
        message: `Snapshot guardado para ${month}.`,
      });
      return data;
    } catch (err) {
      updateReports({
        isSaving: false,
        error: err.message || "No se pudo guardar el snapshot",
      });
      return null;
    }
  };

  const downloadCsv = async (monthOverride) => {
    const { token } = getState().auth;
    if (!token) return;
    const month = monthOverride || getState().ui.month;
    try {
      const blob = await exportReportCsvRequest(token, month);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `centavo-reporte-${month}.csv`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      updateReports({ error: err.message || "No se pudo exportar CSV" });
    }
  };

  return {
    loadMonthlyReport,
    saveReportSnapshot,
    downloadCsv,
  };
}
