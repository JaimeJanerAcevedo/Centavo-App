"""Casos de uso de generación, agregación, persistencia y exportación de reportes mensuales."""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .clients import (
    AuthClientProtocol,
    BudgetsClientProtocol,
    NotificationsClientProtocol,
    TransactionsClientProtocol,
)
from .config import ReportsConfig
from .repository import (
    ReportsRepository,
    current_month_str,
    days_in_month,
    previous_month_str,
    utc_now_iso,
)

_MONTH_PATTERN = re.compile(r"^\d{4}-\d{2}$")

_EMPTY_TX_SUMMARY: dict[str, Any] = {
    "total_income": 0.0,
    "total_expense": 0.0,
    "balance": 0.0,
    "transaction_count": 0,
    "by_category": [],
    "daily": [],
}

_EMPTY_BUDGETS_DATA: dict[str, Any] = {
    "budgets": [],
    "summary": {
        "total_budgeted": 0.0,
        "total_spent": 0.0,
        "exceeded_count": 0,
        "warning_count": 0,
    },
}

_EMPTY_ALERTS_DATA: dict[str, Any] = {"alerts": [], "unread_count": 0}


@dataclass(frozen=True)
class ServiceResponse:
    """Respuesta JSON estructurada de un caso de uso lista para serializar en HTTP."""

    status: int
    payload: dict[str, Any]


@dataclass(frozen=True)
class FileResponse:
    """Respuesta binaria descargable lista para serializar en HTTP."""

    status: int
    filename: str
    content_type: str
    content: bytes


def _is_valid_month(month_str: str) -> bool:
    if not _MONTH_PATTERN.match(month_str):
        return False
    try:
        datetime.strptime(month_str, "%Y-%m")
    except ValueError:
        return False
    return True


def _resolve_month(raw_month: Any) -> str | None:
    if raw_month is None:
        return current_month_str()
    candidate = str(raw_month).strip()
    if not candidate:
        return current_month_str()
    return candidate if _is_valid_month(candidate) else None


def build_monthly_report_payload(
    *,
    month: str,
    tx_summary: dict[str, Any] | None,
    prev_summary: dict[str, Any] | None,
    budgets_data: dict[str, Any] | None,
    alerts_data: dict[str, Any] | None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Consolida datos de transacciones, presupuestos y alertas en el reporte mensual."""
    prev_month = previous_month_str(month)
    tx_data = tx_summary or _EMPTY_TX_SUMMARY
    prev_data = prev_summary or {"total_income": 0.0, "total_expense": 0.0, "balance": 0.0}
    bdg_data = budgets_data or _EMPTY_BUDGETS_DATA
    notif_data = alerts_data or _EMPTY_ALERTS_DATA

    total_income = round(float(tx_data.get("total_income", 0.0)), 2)
    total_expense = round(float(tx_data.get("total_expense", 0.0)), 2)
    net_savings = round(total_income - total_expense, 2)
    savings_rate = round((net_savings / total_income) * 100.0, 1) if total_income > 0 else 0.0

    prev_expense = round(float(prev_data.get("total_expense", 0.0)), 2)
    if prev_expense > 0:
        expense_mom_pct: float | None = round(
            ((total_expense - prev_expense) / prev_expense) * 100.0, 1
        )
    else:
        expense_mom_pct = None

    elapsed_days = days_in_month(month)
    avg_daily_expense = round(total_expense / elapsed_days, 2) if elapsed_days > 0 else 0.0

    by_category = tx_data.get("by_category", [])
    budgets_list = bdg_data.get("budgets", [])
    budget_by_cat = {b["category"]: b for b in budgets_list if isinstance(b, dict) and "category" in b}

    all_categories = sorted(
        {item["category"] for item in by_category if isinstance(item, dict) and "category" in item}
        | {
            b["category"]
            for b in budgets_list
            if isinstance(b, dict) and b.get("category") and b["category"] != "TOTAL"
        }
    )
    spend_map = {
        item["category"]: item
        for item in by_category
        if isinstance(item, dict) and "category" in item
    }

    category_breakdown: list[dict[str, Any]] = []
    for cat in all_categories:
        spent = round(float(spend_map.get(cat, {}).get("total", 0.0)), 2)
        count = int(spend_map.get(cat, {}).get("count", 0))
        share = round(float(spend_map.get(cat, {}).get("percentage", 0.0)), 1)
        budget = budget_by_cat.get(cat)
        limit_amt = round(float(budget["limit_amount"]), 2) if budget else None
        variance = round(limit_amt - spent, 2) if limit_amt is not None else None
        status = budget.get("status", "ok") if budget else "unbudgeted"
        category_breakdown.append(
            {
                "category": cat,
                "spent": spent,
                "count": count,
                "share_pct": share,
                "budget_limit": limit_amt,
                "variance": variance,
                "status": status,
            }
        )
    category_breakdown.sort(key=lambda x: x["spent"], reverse=True)

    # Financial Health Score (0 - 100), or None when there is no financial activity yet
    transaction_count = int(tx_data.get("transaction_count", 0))
    has_data = transaction_count > 0 or total_income > 0 or total_expense > 0
    exceeded_count = int(bdg_data.get("summary", {}).get("exceeded_count", 0))
    warning_count = int(bdg_data.get("summary", {}).get("warning_count", 0))

    if not has_data:
        health_score: int | None = None
    else:
        score = 70
        if total_income > 0:
            if savings_rate >= 25:
                score += 20
            elif savings_rate >= 10:
                score += 10
            elif savings_rate < 0:
                score -= 25
        elif total_expense > 0:
            score -= 25
        score -= exceeded_count * 12
        score -= warning_count * 4
        if budgets_list and exceeded_count == 0:
            score += 10
        health_score = max(0, min(100, score))

    # Automatic Spanish insights
    insights: list[dict[str, str]] = []
    if not has_data:
        insights.append(
            {
                "tone": "info",
                "text": (
                    f"Aún no hay movimientos registrados en {month}. "
                    "Registra tus gastos e ingresos para obtener un análisis automático."
                ),
            }
        )
    else:
        if total_income > 0:
            if savings_rate >= 20:
                insights.append(
                    {
                        "tone": "positive",
                        "text": (
                            f"Excelente disciplina: tu tasa de ahorro es del {savings_rate:.1f}% "
                            f"({net_savings:.2f} ahorrados)."
                        ),
                    }
                )
            elif savings_rate >= 0:
                insights.append(
                    {
                        "tone": "info",
                        "text": (
                            f"Tu tasa de ahorro actual es del {savings_rate:.1f}%. "
                            "Intenta apuntar al 20% reduciendo gastos variables."
                        ),
                    }
                )
            else:
                insights.append(
                    {
                        "tone": "danger",
                        "text": (
                            f"Tus gastos superan tus ingresos en {abs(net_savings):.2f} este mes."
                        ),
                    }
                )
        elif total_expense > 0:
            insights.append(
                {
                    "tone": "warning",
                    "text": (
                        f"Registraste {total_expense:.2f} en gastos pero aún no tienes ingresos "
                        f"registrados en {month}."
                    ),
                }
            )

        if by_category:
            top = by_category[0]
            insights.append(
                {
                    "tone": "info",
                    "text": (
                        f"Tu mayor categoría de gasto fue {top['category']} con "
                        f"{float(top['total']):.2f} ({float(top['percentage']):.1f}% del total)."
                    ),
                }
            )

        for b in budgets_list:
            if not isinstance(b, dict):
                continue
            status_val = b.get("status")
            if status_val == "exceeded":
                over = round(float(b["spent"]) - float(b["limit_amount"]), 2)
                label = "Presupuesto general" if b["category"] == "TOTAL" else b["category"]
                insights.append(
                    {
                        "tone": "danger",
                        "text": (
                            f"Sobregasto en {label}: excediste el límite en {over:.2f} "
                            f"({float(b['percentage']):.1f}% usado)."
                        ),
                    }
                )
            elif status_val == "warning":
                label = "Presupuesto general" if b["category"] == "TOTAL" else b["category"]
                insights.append(
                    {
                        "tone": "warning",
                        "text": (
                            f"Atención en {label}: llevas consumido el "
                            f"{float(b['percentage']):.1f}% del presupuesto mensual."
                        ),
                    }
                )

        if expense_mom_pct is not None:
            if expense_mom_pct > 10:
                insights.append(
                    {
                        "tone": "warning",
                        "text": (
                            f"Tus gastos aumentaron un {expense_mom_pct:.1f}% "
                            f"respecto a {prev_month}."
                        ),
                    }
                )
            elif expense_mom_pct < -5:
                insights.append(
                    {
                        "tone": "positive",
                        "text": (
                            f"Redujiste tus gastos un {abs(expense_mom_pct):.1f}% "
                            f"en comparación con {prev_month}."
                        ),
                    }
                )

    return {
        "month": month,
        "previous_month": prev_month,
        "generated_at": generated_at or utc_now_iso(),
        "kpis": {
            "has_data": has_data,
            "total_income": total_income,
            "total_expense": total_expense,
            "net_savings": net_savings,
            "savings_rate_pct": savings_rate,
            "avg_daily_expense": avg_daily_expense,
            "transaction_count": transaction_count,
            "expense_mom_pct": expense_mom_pct,
            "health_score": health_score,
        },
        "budgets_summary": bdg_data.get("summary", {}),
        "alerts_count": len(notif_data.get("alerts", [])),
        "category_breakdown": category_breakdown,
        "daily_trend": tx_data.get("daily", []),
        "insights": insights,
    }


def render_report_csv(report: dict[str, Any], transactions: list[dict[str, Any]]) -> str:
    """Renderiza el reporte mensual consolidado junto con el detalle de movimientos en CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    kpis = report["kpis"]
    writer.writerow(["Centavo - Reporte Mensual", report["month"]])
    writer.writerow(["Ingresos", kpis["total_income"]])
    writer.writerow(["Gastos", kpis["total_expense"]])
    writer.writerow(["Ahorro Neto", kpis["net_savings"]])
    writer.writerow(["Tasa de Ahorro (%)", kpis["savings_rate_pct"]])
    writer.writerow(
        [
            "Puntaje de Salud Financiera",
            "Sin datos" if kpis["health_score"] is None else kpis["health_score"],
        ]
    )
    writer.writerow([])
    writer.writerow(["Fecha", "Tipo", "Categoría", "Descripción", "Monto", "Notas"])
    for tx in transactions:
        writer.writerow(
            [
                tx.get("date", ""),
                "Ingreso" if tx.get("type") == "income" else "Gasto",
                tx.get("category", ""),
                tx.get("description", ""),
                f"{float(tx.get('amount', 0.0)):.2f}",
                tx.get("notes", ""),
            ]
        )
    return buf.getvalue()


class ReportsService:
    """Orquesta la agregación de datos, generación bajo demanda y acceso a archivos de reportes."""

    def __init__(
        self,
        *,
        config: ReportsConfig,
        repository: ReportsRepository,
        auth_client: AuthClientProtocol,
        transactions_client: TransactionsClientProtocol,
        budgets_client: BudgetsClientProtocol,
        notifications_client: NotificationsClientProtocol,
    ) -> None:
        self.config = config
        self.repository = repository
        self.auth_client = auth_client
        self.transactions_client = transactions_client
        self.budgets_client = budgets_client
        self.notifications_client = notifications_client

    def initialize(self) -> None:
        self.repository.init_db()

    def _authenticate(
        self, auth_header: str | None
    ) -> tuple[dict[str, Any] | None, str | None, ServiceResponse | None]:
        user = self.auth_client.verify_user(auth_header)
        if not user or "id" not in user or not auth_header:
            return None, None, ServiceResponse(401, {"error": "No autorizado"})
        return user, auth_header, None

    def _collect_monthly_report(self, auth_header: str, month: str) -> dict[str, Any]:
        prev_month = previous_month_str(month)
        tx_summary = self.transactions_client.fetch_summary(auth_header, month)
        prev_summary = self.transactions_client.fetch_summary(auth_header, prev_month)
        budgets_data = self.budgets_client.fetch_budgets_data(auth_header, month)
        alerts_data = self.notifications_client.fetch_notifications_data(auth_header, month)

        return build_monthly_report_payload(
            month=month,
            tx_summary=tx_summary,
            prev_summary=prev_summary,
            budgets_data=budgets_data,
            alerts_data=alerts_data,
        )

    def _render_file_bytes(
        self,
        auth_header: str,
        report: dict[str, Any],
        file_format: str,
    ) -> bytes:
        if file_format == "csv":
            transactions = self.transactions_client.fetch_transactions(auth_header, report["month"])
            csv_text = render_report_csv(report, transactions or [])
            return csv_text.encode("utf-8-sig")
        return json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")

    def get_monthly_report(
        self,
        auth_header: str | None,
        *,
        month: str | None = None,
        save: bool = False,
        file_format: str | None = None,
    ) -> ServiceResponse:
        user, token_header, err = self._authenticate(auth_header)
        if err is not None or user is None or token_header is None:
            return err or ServiceResponse(401, {"error": "No autorizado"})

        resolved_month = _resolve_month(month)
        if resolved_month is None:
            return ServiceResponse(400, {"error": "Formato de mes inválido (usa YYYY-MM)"})

        fmt = (file_format or self.config.default_report_format).strip().lower()
        if fmt not in self.config.valid_report_formats:
            return ServiceResponse(
                400,
                {
                    "error": (
                        f"Formato inválido. Valores permitidos: "
                        f"{', '.join(self.config.valid_report_formats)}"
                    )
                },
            )

        report = self._collect_monthly_report(token_header, resolved_month)
        if not save:
            return ServiceResponse(200, {"report": report, "snapshot_id": None})

        file_bytes = self._render_file_bytes(token_header, report, fmt)
        saved = self.repository.save_report_snapshot(
            user_id=int(user["id"]),
            report=report,
            file_format=fmt,
            file_bytes=file_bytes,
        )
        return ServiceResponse(
            200,
            {
                "report": report,
                "snapshot_id": saved["snapshot_id"],
                "file": {
                    "filename": saved["filename"],
                    "format": saved["format"],
                    "content_type": saved["content_type"],
                    "size_bytes": saved["size_bytes"],
                    "download_url": saved["download_url"],
                },
            },
        )

    def generate_report(
        self,
        auth_header: str | None,
        body: dict[str, Any] | None,
    ) -> ServiceResponse:
        """Genera el reporte mensual bajo demanda (mes actual por defecto) y lo guarda en archivo."""
        user, token_header, err = self._authenticate(auth_header)
        if err is not None or user is None or token_header is None:
            return err or ServiceResponse(401, {"error": "No autorizado"})

        if body is None:
            return ServiceResponse(400, {"error": "Cuerpo JSON inválido"})

        resolved_month = _resolve_month(body.get("month"))
        if resolved_month is None:
            return ServiceResponse(400, {"error": "Formato de mes inválido (usa YYYY-MM)"})

        raw_format = body.get("format", self.config.default_report_format)
        fmt = str(raw_format or self.config.default_report_format).strip().lower()
        if fmt not in self.config.valid_report_formats:
            return ServiceResponse(
                400,
                {
                    "error": (
                        f"Formato inválido. Valores permitidos: "
                        f"{', '.join(self.config.valid_report_formats)}"
                    )
                },
            )

        report = self._collect_monthly_report(token_header, resolved_month)
        file_bytes = self._render_file_bytes(token_header, report, fmt)
        saved = self.repository.save_report_snapshot(
            user_id=int(user["id"]),
            report=report,
            file_format=fmt,
            file_bytes=file_bytes,
        )
        return ServiceResponse(
            201,
            {
                "snapshot_id": saved["snapshot_id"],
                "report": report,
                "file": {
                    "filename": saved["filename"],
                    "format": saved["format"],
                    "content_type": saved["content_type"],
                    "size_bytes": saved["size_bytes"],
                    "download_url": saved["download_url"],
                },
            },
        )

    def get_history(self, auth_header: str | None) -> ServiceResponse:
        user, _, err = self._authenticate(auth_header)
        if err is not None or user is None:
            return err or ServiceResponse(401, {"error": "No autorizado"})

        history = self.repository.list_history(user_id=int(user["id"]))
        return ServiceResponse(200, {"history": history})

    def list_files(self, auth_header: str | None) -> ServiceResponse:
        user, _, err = self._authenticate(auth_header)
        if err is not None or user is None:
            return err or ServiceResponse(401, {"error": "No autorizado"})

        files = self.repository.list_files(user_id=int(user["id"]))
        return ServiceResponse(200, {"files": files})

    def download_file(
        self, auth_header: str | None, report_id: int
    ) -> ServiceResponse | FileResponse:
        user, _, err = self._authenticate(auth_header)
        if err is not None or user is None:
            return err or ServiceResponse(401, {"error": "No autorizado"})

        stored = self.repository.get_report_file(user_id=int(user["id"]), report_id=report_id)
        if stored is None:
            return ServiceResponse(404, {"error": "Archivo de reporte no encontrado"})

        return FileResponse(
            status=200,
            filename=stored["filename"],
            content_type=stored["content_type"],
            content=stored["content"],
        )

    def export_csv(
        self, auth_header: str | None, *, month: str | None = None
    ) -> ServiceResponse | FileResponse:
        user, token_header, err = self._authenticate(auth_header)
        if err is not None or user is None or token_header is None:
            return err or ServiceResponse(401, {"error": "No autorizado"})

        resolved_month = _resolve_month(month)
        if resolved_month is None:
            return ServiceResponse(400, {"error": "Formato de mes inválido (usa YYYY-MM)"})

        report = self._collect_monthly_report(token_header, resolved_month)
        transactions = self.transactions_client.fetch_transactions(token_header, resolved_month)
        csv_text = render_report_csv(report, transactions or [])
        return FileResponse(
            status=200,
            filename=f"centavo-reporte-{resolved_month}.csv",
            content_type="text/csv; charset=utf-8",
            content=csv_text.encode("utf-8-sig"),
        )
