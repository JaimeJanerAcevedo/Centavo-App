"""Casos de uso de presupuestos: creación, consulta, actualización, eliminación y evaluación."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .clients import (
    AuthClientProtocol,
    NotificationsClientProtocol,
    TransactionsClientProtocol,
)
from .config import BudgetsConfig
from .repository import BudgetsRepository, current_month_str

_MONTH_PATTERN = re.compile(r"^\d{4}-\d{2}$")


@dataclass(frozen=True)
class ServiceResponse:
    """Respuesta estructurada de un caso de uso lista para serializar en HTTP."""

    status: int
    payload: dict[str, Any]


def _parse_positive_amount(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def _parse_threshold(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or not (0.1 <= value <= 1.0):
        return None
    return value


def _is_valid_month(month_str: str) -> bool:
    if not _MONTH_PATTERN.match(month_str):
        return False
    try:
        datetime.strptime(month_str, "%Y-%m")
    except ValueError:
        return False
    return True


def enrich_budget(budget: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
    """Enriquece un presupuesto con gasto acumulado, restante, porcentaje y estado."""
    cat_map = {item["category"]: float(item["total"]) for item in summary.get("by_category", [])}
    category = budget["category"]
    limit_amount = round(float(budget["limit_amount"]), 2)
    threshold = float(budget["alert_threshold"])

    spent = (
        round(float(summary.get("total_expense", 0.0)), 2)
        if category == "TOTAL"
        else round(cat_map.get(category, 0.0), 2)
    )
    remaining = round(limit_amount - spent, 2)
    percentage = round((spent / limit_amount) * 100.0, 1) if limit_amount > 0 else 0.0

    if spent > limit_amount:
        status = "exceeded"
    elif percentage >= threshold * 100.0:
        status = "warning"
    else:
        status = "ok"

    return {
        **budget,
        "limit_amount": limit_amount,
        "alert_threshold": threshold,
        "spent": spent,
        "remaining": remaining,
        "percentage": percentage,
        "status": status,
    }


class BudgetsService:
    """Coordina definición, consulta, actualización y evaluación de presupuestos."""

    def __init__(
        self,
        *,
        config: BudgetsConfig,
        repository: BudgetsRepository,
        auth_client: AuthClientProtocol,
        transactions_client: TransactionsClientProtocol,
        notifications_client: NotificationsClientProtocol,
    ) -> None:
        self.config = config
        self.repository = repository
        self.auth_client = auth_client
        self.transactions_client = transactions_client
        self.notifications_client = notifications_client

    def initialize(self) -> None:
        """Inicializa la base de datos SQLite local de budgets-service."""
        self.repository.init_db()

    def _authenticate(
        self, auth_header: str | None
    ) -> tuple[dict[str, Any], str] | ServiceResponse:
        header = auth_header or ""
        user = self.auth_client.verify_user(header)
        if not user or "id" not in user:
            return ServiceResponse(401, {"error": "No autorizado"})
        return user, header

    def _resolve_month_and_period(
        self,
        *,
        raw_month: Any,
        raw_period: Any,
    ) -> tuple[str, str] | ServiceResponse:
        month_str = str(raw_month).strip() if raw_month is not None else ""
        period_str = str(raw_period).strip() if raw_period is not None else ""

        # Permite enviar `period="YYYY-MM"` como alias de `month` cuando `month` no se especifica.
        if not month_str and period_str and _MONTH_PATTERN.match(period_str):
            month_str = period_str
            period_str = self.config.default_period

        if not month_str:
            month_str = current_month_str()
        if not _is_valid_month(month_str):
            return ServiceResponse(400, {"error": "El mes debe tener formato YYYY-MM"})

        resolved_period = (period_str or self.config.default_period).lower()
        if resolved_period not in self.config.valid_periods:
            valid = ", ".join(self.config.valid_periods)
            return ServiceResponse(
                400, {"error": f"El periodo debe ser uno de: {valid} (o YYYY-MM)"}
            )

        return month_str, resolved_period

    def _evaluate_and_notify(
        self,
        *,
        user_id: int,
        auth_header: str,
        month: str,
        target_category: str | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        summary = self.transactions_client.fetch_spending_summary(auth_header, month)
        rows = self.repository.list_budgets(
            user_id=user_id,
            month=month,
            category=target_category,
            include_total_for_category=bool(target_category),
        )
        enriched = [enrich_budget(row, summary) for row in rows]
        alerts_triggered: list[dict[str, Any]] = []

        for budget in enriched:
            if budget["status"] in ("warning", "exceeded"):
                label = (
                    "Presupuesto general"
                    if budget["category"] == "TOTAL"
                    else f"Categoría {budget['category']}"
                )
                if budget["status"] == "exceeded":
                    over = round(budget["spent"] - budget["limit_amount"], 2)
                    title = f"Sobregasto en {label}"
                    message = (
                        f"Superaste tu límite de {budget['limit_amount']:.2f} en {label} ({month}). "
                        f"Llevas gastado {budget['spent']:.2f} ({budget['percentage']:.1f}%), "
                        f"excediendo por {over:.2f}."
                    )
                    alert_type = "overspend"
                else:
                    title = f"Cerca del límite en {label}"
                    message = (
                        f"Alcanzaste el {budget['percentage']:.1f}% de tu presupuesto en {label} ({month}). "
                        f"Gastado: {budget['spent']:.2f} de {budget['limit_amount']:.2f}."
                    )
                    alert_type = "threshold_warning"

                alert_payload = {
                    "severity": budget["status"],
                    "type": alert_type,
                    "category": budget["category"],
                    "month": month,
                    "title": title,
                    "message": message,
                    "spent": budget["spent"],
                    "limit_amount": budget["limit_amount"],
                    "percentage": budget["percentage"],
                }
                resp = self.notifications_client.send_alert(auth_header, alert_payload)
                alerts_triggered.append(
                    {
                        "budget_category": budget["category"],
                        "severity": budget["status"],
                        "response": resp,
                    }
                )

        return enriched, alerts_triggered

    def list_budgets(
        self,
        auth_header: str | None,
        *,
        month: str | None = None,
        category: str | None = None,
        period: str | None = None,
    ) -> ServiceResponse:
        """Consulta los presupuestos del usuario autenticado enriquecidos con su gasto real."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        user_id = int(user["id"])

        raw_month = (month or "").strip()
        raw_period = (period or "").strip()
        if not raw_month and raw_period and _MONTH_PATTERN.match(raw_period):
            raw_month = raw_period
            raw_period = ""

        target_month = raw_month or current_month_str()
        if not _is_valid_month(target_month):
            return ServiceResponse(400, {"error": "El mes debe tener formato YYYY-MM"})

        period_filter: str | None = None
        if raw_period:
            period_filter = raw_period.lower()
            if period_filter not in self.config.valid_periods:
                valid = ", ".join(self.config.valid_periods)
                return ServiceResponse(
                    400, {"error": f"El periodo debe ser uno de: {valid} (o YYYY-MM)"}
                )

        summary = self.transactions_client.fetch_spending_summary(header, target_month)
        rows = self.repository.list_budgets(
            user_id=user_id,
            month=target_month,
            category=category,
            period=period_filter,
        )
        budgets = [enrich_budget(row, summary) for row in rows]
        category_budgets = [b for b in budgets if b["category"] != "TOTAL"]
        total_budget = next((b for b in budgets if b["category"] == "TOTAL"), None)

        total_budgeted = (
            total_budget["limit_amount"]
            if total_budget
            else round(sum(b["limit_amount"] for b in category_budgets), 2)
        )
        total_spent = round(float(summary.get("total_expense", 0.0)), 2)

        return ServiceResponse(
            200,
            {
                "month": target_month,
                "budgets": budgets,
                "summary": {
                    "total_budgeted": total_budgeted,
                    "total_spent": total_spent,
                    "overall_percentage": round((total_spent / total_budgeted) * 100.0, 1)
                    if total_budgeted > 0
                    else 0.0,
                    "exceeded_count": sum(1 for b in budgets if b["status"] == "exceeded"),
                    "warning_count": sum(1 for b in budgets if b["status"] == "warning"),
                },
            },
        )

    def get_budget(self, auth_header: str | None, budget_id: int) -> ServiceResponse:
        """Obtiene un presupuesto puntual perteneciente al usuario autenticado."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        budget = self.repository.get_budget(budget_id=budget_id, user_id=int(user["id"]))
        if not budget:
            return ServiceResponse(404, {"error": "Presupuesto no encontrado"})
        summary = self.transactions_client.fetch_spending_summary(header, budget["month"])
        return ServiceResponse(200, {"budget": enrich_budget(budget, summary)})

    def create_budget(
        self, auth_header: str | None, data: dict[str, Any] | None
    ) -> ServiceResponse:
        """Crea o actualiza (upsert) un presupuesto por categoría y periodo."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        user_id = int(user["id"])

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        category = str(data.get("category", "")).strip()
        if not category:
            return ServiceResponse(
                400, {"error": "La categoría es obligatoria (o 'TOTAL' para límite global)"}
            )

        limit_amount = _parse_positive_amount(data.get("limit_amount"))
        if limit_amount is None:
            return ServiceResponse(400, {"error": "El límite debe ser mayor a 0"})

        resolved = self._resolve_month_and_period(
            raw_month=data.get("month"),
            raw_period=data.get("period"),
        )
        if isinstance(resolved, ServiceResponse):
            return resolved
        month, period = resolved

        if "alert_threshold" in data and data.get("alert_threshold") is not None:
            alert_threshold = _parse_threshold(data.get("alert_threshold"))
            if alert_threshold is None:
                return ServiceResponse(
                    400, {"error": "El umbral de alerta debe estar entre 0.1 y 1.0"}
                )
        else:
            alert_threshold = self.config.default_alert_threshold

        saved = self.repository.upsert_budget(
            user_id=user_id,
            category=category,
            month=month,
            period=period,
            limit_amount=limit_amount,
            alert_threshold=alert_threshold,
        )

        evaluated, alerts = self._evaluate_and_notify(
            user_id=user_id,
            auth_header=header,
            month=month,
            target_category=None if category == "TOTAL" else category,
        )
        enriched = next((b for b in evaluated if b["id"] == saved["id"]), None)
        if not enriched:
            summary = self.transactions_client.fetch_spending_summary(header, month)
            enriched = enrich_budget(saved, summary)

        return ServiceResponse(201, {"budget": enriched, "alerts_triggered": alerts})

    def update_budget(
        self,
        auth_header: str | None,
        budget_id: int,
        data: dict[str, Any] | None,
    ) -> ServiceResponse:
        """Actualiza el monto límite, periodo o umbral de un presupuesto existente."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        user_id = int(user["id"])

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        existing = self.repository.get_budget(budget_id=budget_id, user_id=user_id)
        if not existing:
            return ServiceResponse(404, {"error": "Presupuesto no encontrado"})

        if "limit_amount" in data:
            limit_amount = _parse_positive_amount(data.get("limit_amount"))
            if limit_amount is None:
                return ServiceResponse(400, {"error": "El límite debe ser mayor a 0"})
        else:
            limit_amount = float(existing["limit_amount"])

        if "alert_threshold" in data:
            alert_threshold = _parse_threshold(data.get("alert_threshold"))
            if alert_threshold is None:
                return ServiceResponse(
                    400, {"error": "El umbral de alerta debe estar entre 0.1 y 1.0"}
                )
        else:
            alert_threshold = float(existing["alert_threshold"])

        if "period" in data:
            raw_period = str(data.get("period", "")).strip().lower()
            if raw_period not in self.config.valid_periods:
                valid = ", ".join(self.config.valid_periods)
                return ServiceResponse(400, {"error": f"El periodo debe ser uno de: {valid}"})
            period = raw_period
        else:
            period = existing["period"]

        updated = self.repository.update_budget(
            budget_id=budget_id,
            user_id=user_id,
            limit_amount=limit_amount,
            alert_threshold=alert_threshold,
            period=period,
        )
        if not updated:
            return ServiceResponse(404, {"error": "Presupuesto no encontrado"})

        evaluated, alerts = self._evaluate_and_notify(
            user_id=user_id,
            auth_header=header,
            month=updated["month"],
            target_category=None if updated["category"] == "TOTAL" else updated["category"],
        )
        enriched = next((b for b in evaluated if b["id"] == budget_id), None)
        if not enriched:
            summary = self.transactions_client.fetch_spending_summary(header, updated["month"])
            enriched = enrich_budget(updated, summary)

        return ServiceResponse(200, {"budget": enriched, "alerts_triggered": alerts})

    def delete_budget(self, auth_header: str | None, budget_id: int) -> ServiceResponse:
        """Elimina un presupuesto perteneciente al usuario autenticado."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        deleted = self.repository.delete_budget(budget_id=budget_id, user_id=int(user["id"]))
        if not deleted:
            return ServiceResponse(404, {"error": "Presupuesto no encontrado"})
        return ServiceResponse(200, {"deleted": True, "id": budget_id})

    def evaluate_budgets(
        self, auth_header: str | None, data: dict[str, Any] | None
    ) -> ServiceResponse:
        """Evalúa presupuestos contra el gasto real y dispara alertas si se supera el umbral."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        user_id = int(user["id"])

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        month = str(data.get("month") or current_month_str()).strip() or current_month_str()
        if not _is_valid_month(month):
            return ServiceResponse(400, {"error": "El mes debe tener formato YYYY-MM"})

        raw_category = data.get("category")
        category = str(raw_category).strip() or None if raw_category is not None else None

        evaluated, alerts = self._evaluate_and_notify(
            user_id=user_id,
            auth_header=header,
            month=month,
            target_category=category,
        )
        return ServiceResponse(
            200, {"month": month, "evaluated": evaluated, "alerts_triggered": alerts}
        )
