"""Casos de uso de alertas de sobregasto, evaluación de eventos y preferencias."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .clients import AuthClientProtocol, BudgetsClientProtocol
from .config import VALID_TRANSACTION_TYPES, NotificationsConfig
from .repository import NotificationsRepository, current_month_str

_MONTH_PATTERN = re.compile(r"^\d{4}-\d{2}$")
_DATE_PREFIX_PATTERN = re.compile(r"^(\d{4}-\d{2})-\d{2}")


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


def _parse_non_negative_float(raw: Any, default: float = 0.0) -> float:
    if isinstance(raw, bool) or raw is None:
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(value) or value < 0:
        return default
    return value


def _is_valid_month(month_str: str) -> bool:
    if not _MONTH_PATTERN.match(month_str):
        return False
    try:
        datetime.strptime(month_str, "%Y-%m")
    except ValueError:
        return False
    return True


def _extract_event_month(raw_month: Any, raw_date: Any) -> str | None:
    if raw_month is not None and str(raw_month).strip():
        candidate = str(raw_month).strip()
        return candidate if _is_valid_month(candidate) else None

    if raw_date is not None and str(raw_date).strip():
        date_str = str(raw_date).strip()
        match = _DATE_PREFIX_PATTERN.match(date_str)
        if not match:
            return None
        candidate = match.group(1)
        return candidate if _is_valid_month(candidate) else None

    return current_month_str()


def evaluate_budget_impact(
    budget: dict[str, Any],
    transaction_amount: float,
    *,
    amount_already_recorded: bool = False,
    default_threshold: float = 0.8,
) -> dict[str, Any]:
    """Evalúa el impacto de una nueva transacción contra un presupuesto y determina si genera alerta."""
    category = str(budget.get("category", "")).strip()
    month = str(budget.get("month", "")).strip()
    limit_amount = round(_parse_non_negative_float(budget.get("limit_amount"), 0.0), 2)
    threshold = _parse_non_negative_float(budget.get("alert_threshold"), default_threshold)
    if threshold <= 0 or threshold > 1.0:
        threshold = default_threshold

    previous_spent = round(_parse_non_negative_float(budget.get("spent"), 0.0), 2)
    evaluated_spent = (
        previous_spent
        if amount_already_recorded
        else round(previous_spent + transaction_amount, 2)
    )
    remaining = round(limit_amount - evaluated_spent, 2)
    percentage = round((evaluated_spent / limit_amount) * 100.0, 1) if limit_amount > 0 else 0.0

    if limit_amount > 0 and evaluated_spent > limit_amount:
        status = "exceeded"
    elif limit_amount > 0 and percentage >= threshold * 100.0:
        status = "warning"
    else:
        status = "ok"

    return {
        "budget_id": budget.get("id"),
        "category": category,
        "month": month,
        "limit_amount": limit_amount,
        "alert_threshold": threshold,
        "previous_spent": previous_spent,
        "evaluated_spent": evaluated_spent,
        "remaining": remaining,
        "percentage": percentage,
        "status": status,
        "should_alert": status in ("warning", "exceeded"),
    }


def _build_alert_copy(evaluation: dict[str, Any]) -> tuple[str, str, str]:
    """Construye (alert_type, title, message) consistente con el dominio de Centavo."""
    category = evaluation["category"]
    month = evaluation["month"]
    spent = evaluation["evaluated_spent"]
    limit_amount = evaluation["limit_amount"]
    percentage = evaluation["percentage"]
    label = "Presupuesto general" if category == "TOTAL" else f"Categoría {category}"

    if evaluation["status"] == "exceeded":
        over = round(spent - limit_amount, 2)
        title = f"Sobregasto en {label}"
        message = (
            f"Superaste tu límite de {limit_amount:.2f} en {label} ({month}). "
            f"Llevas gastado {spent:.2f} ({percentage:.1f}%), excediendo por {over:.2f}."
        )
        return "overspend", title, message

    title = f"Cerca del límite en {label}"
    message = (
        f"Alcanzaste el {percentage:.1f}% de tu presupuesto en {label} ({month}). "
        f"Gastado: {spent:.2f} de {limit_amount:.2f}."
    )
    return "threshold_warning", title, message


class NotificationsService:
    """Coordina alertas de sobregasto, evaluación de eventos de transacción y preferencias."""

    def __init__(
        self,
        *,
        config: NotificationsConfig,
        repository: NotificationsRepository,
        auth_client: AuthClientProtocol,
        budgets_client: BudgetsClientProtocol,
    ) -> None:
        self.config = config
        self.repository = repository
        self.auth_client = auth_client
        self.budgets_client = budgets_client

    def initialize(self) -> None:
        """Inicializa la base de datos SQLite local de notifications-service."""
        self.repository.init_db()

    def _authenticate(
        self, auth_header: str | None
    ) -> tuple[dict[str, Any], str] | ServiceResponse:
        header = auth_header or ""
        user = self.auth_client.verify_user(header)
        if not user or "id" not in user:
            return ServiceResponse(401, {"error": "No autorizado"})
        return user, header

    def _persist_alert_respecting_preferences(
        self,
        *,
        user_id: int,
        severity: str,
        alert_type: str,
        category: str,
        month: str,
        title: str,
        message: str,
        spent: float,
        limit_amount: float,
        percentage: float,
    ) -> dict[str, Any]:
        prefs = self.repository.get_or_create_preferences(user_id)
        if severity == "warning" and not prefs["warning_enabled"]:
            return {"skipped": True, "reason": "warning_disabled"}
        if severity == "exceeded" and not prefs["exceeded_enabled"]:
            return {"skipped": True, "reason": "exceeded_disabled"}

        alert, deduplicated = self.repository.upsert_alert(
            user_id=user_id,
            severity=severity,
            alert_type=alert_type,
            category=category,
            month=month,
            title=title,
            message=message,
            spent=spent,
            limit_amount=limit_amount,
            percentage=percentage,
        )
        return {"skipped": False, "alert": alert, "deduplicated": deduplicated}

    def list_notifications(
        self,
        auth_header: str | None,
        *,
        unread_only: bool = False,
        month: str | None = None,
        severity: str | None = None,
    ) -> ServiceResponse:
        """Lista alertas del usuario autenticado con conteo de no leídas."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth

        clean_month = month.strip() if month else None
        if clean_month and not _is_valid_month(clean_month):
            return ServiceResponse(400, {"error": "El mes debe tener formato YYYY-MM"})

        clean_severity = severity.strip().lower() if severity else None
        if clean_severity and clean_severity not in self.config.valid_severities:
            valid = ", ".join(self.config.valid_severities)
            return ServiceResponse(400, {"error": f"La severidad debe ser una de: {valid}"})

        alerts, unread_count = self.repository.list_alerts(
            user_id=int(user["id"]),
            unread_only=unread_only,
            month=clean_month,
            severity=clean_severity,
        )
        return ServiceResponse(200, {"alerts": alerts, "unread_count": unread_count})

    def create_alert(
        self, auth_header: str | None, data: dict[str, Any] | None
    ) -> ServiceResponse:
        """Recibe y almacena una alerta directa (compatible con budgets-service)."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        user_id = int(user["id"])

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        severity = str(data.get("severity", "warning")).strip().lower()
        if severity not in self.config.valid_severities:
            severity = "warning"

        alert_type = str(data.get("type", "overspend")).strip() or "overspend"
        category = str(data.get("category", "General")).strip() or "General"
        month = str(data.get("month", "")).strip()
        title = str(data.get("title", "Alerta de presupuesto")).strip() or "Alerta de presupuesto"
        message = str(data.get("message", "")).strip()
        spent = _parse_non_negative_float(data.get("spent"), 0.0)
        limit_amount = _parse_non_negative_float(data.get("limit_amount"), 0.0)
        percentage = _parse_non_negative_float(data.get("percentage"), 0.0)

        result = self._persist_alert_respecting_preferences(
            user_id=user_id,
            severity=severity,
            alert_type=alert_type,
            category=category,
            month=month,
            title=title,
            message=message,
            spent=spent,
            limit_amount=limit_amount,
            percentage=percentage,
        )
        if result["skipped"]:
            return ServiceResponse(200, {"skipped": True, "reason": result["reason"]})

        status_code = 200 if result["deduplicated"] else 201
        return ServiceResponse(
            status_code,
            {"alert": result["alert"], "deduplicated": result["deduplicated"]},
        )

    def process_transaction_event(
        self, auth_header: str | None, data: dict[str, Any] | None
    ) -> ServiceResponse:
        """Recibe un evento de nueva transacción, consulta el presupuesto y genera alerta si aplica."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        user_id = int(user["id"])

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        tx_type = str(data.get("type", "expense")).strip().lower() or "expense"
        if tx_type not in VALID_TRANSACTION_TYPES:
            valid = ", ".join(VALID_TRANSACTION_TYPES)
            return ServiceResponse(400, {"error": f"El tipo de transacción debe ser uno de: {valid}"})

        amount = _parse_positive_amount(data.get("amount"))
        if amount is None:
            return ServiceResponse(400, {"error": "El monto de la transacción debe ser mayor a 0"})

        category = str(data.get("category", "")).strip()
        if not category:
            return ServiceResponse(400, {"error": "La categoría de la transacción es obligatoria"})

        month = _extract_event_month(data.get("month"), data.get("date"))
        if month is None:
            return ServiceResponse(
                400, {"error": "El mes o fecha del evento debe tener formato YYYY-MM o YYYY-MM-DD"}
            )

        amount_already_recorded = bool(data.get("amount_already_recorded", False))
        event_summary: dict[str, Any] = {
            "type": tx_type,
            "category": category,
            "amount": round(amount, 2),
            "month": month,
            "amount_already_recorded": amount_already_recorded,
        }
        if data.get("transaction_id") is not None:
            event_summary["transaction_id"] = data.get("transaction_id")
        if data.get("description") is not None:
            event_summary["description"] = str(data.get("description")).strip()

        if tx_type != "expense":
            return ServiceResponse(
                200,
                {
                    "event": event_summary,
                    "should_alert": False,
                    "reason": "non_expense_transaction",
                    "evaluated_budgets": [],
                    "alerts": [],
                    "skipped": [],
                },
            )

        budgets = self.budgets_client.fetch_budgets(header, month)
        if budgets is None:
            return ServiceResponse(
                503,
                {"error": "No se pudo consultar budgets-service para evaluar el presupuesto"},
            )

        matching_budgets = [
            budget
            for budget in budgets
            if str(budget.get("category", "")).strip() in (category, "TOTAL")
        ]
        if not matching_budgets:
            return ServiceResponse(
                200,
                {
                    "event": event_summary,
                    "should_alert": False,
                    "reason": "no_matching_budget",
                    "evaluated_budgets": [],
                    "alerts": [],
                    "skipped": [],
                },
            )

        evaluated_budgets: list[dict[str, Any]] = []
        alerts_emitted: list[dict[str, Any]] = []
        skipped_alerts: list[dict[str, Any]] = []
        created_new_alert = False

        for budget in matching_budgets:
            evaluation = evaluate_budget_impact(
                budget,
                amount,
                amount_already_recorded=amount_already_recorded,
                default_threshold=self.config.default_alert_threshold,
            )
            evaluated_budgets.append(evaluation)

            if not evaluation["should_alert"]:
                continue

            alert_type, title, message = _build_alert_copy(evaluation)
            persisted = self._persist_alert_respecting_preferences(
                user_id=user_id,
                severity=evaluation["status"],
                alert_type=alert_type,
                category=evaluation["category"],
                month=evaluation["month"] or month,
                title=title,
                message=message,
                spent=evaluation["evaluated_spent"],
                limit_amount=evaluation["limit_amount"],
                percentage=evaluation["percentage"],
            )
            if persisted["skipped"]:
                skipped_alerts.append(
                    {
                        "category": evaluation["category"],
                        "severity": evaluation["status"],
                        "reason": persisted["reason"],
                    }
                )
            else:
                if not persisted["deduplicated"]:
                    created_new_alert = True
                alerts_emitted.append(
                    {
                        "alert": persisted["alert"],
                        "deduplicated": persisted["deduplicated"],
                    }
                )

        should_alert = any(item["should_alert"] for item in evaluated_budgets)
        status_code = 201 if created_new_alert else 200
        return ServiceResponse(
            status_code,
            {
                "event": event_summary,
                "should_alert": should_alert,
                "evaluated_budgets": evaluated_budgets,
                "alerts": alerts_emitted,
                "skipped": skipped_alerts,
            },
        )

    def mark_read(self, auth_header: str | None, alert_id: int) -> ServiceResponse:
        """Marca una alerta puntual como leída."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        alert = self.repository.mark_alert_read(alert_id=alert_id, user_id=int(user["id"]))
        if not alert:
            return ServiceResponse(404, {"error": "Alerta no encontrada"})
        return ServiceResponse(200, {"alert": alert})

    def mark_all_read(self, auth_header: str | None) -> ServiceResponse:
        """Marca todas las alertas del usuario autenticado como leídas."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        updated_count = self.repository.mark_all_read(user_id=int(user["id"]))
        return ServiceResponse(200, {"marked_all_read": True, "updated_count": updated_count})

    def delete_alert(self, auth_header: str | None, alert_id: int) -> ServiceResponse:
        """Elimina una alerta perteneciente al usuario autenticado."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        deleted = self.repository.delete_alert(alert_id=alert_id, user_id=int(user["id"]))
        if not deleted:
            return ServiceResponse(404, {"error": "Alerta no encontrada"})
        return ServiceResponse(200, {"deleted": True, "id": alert_id})

    def get_preferences(self, auth_header: str | None) -> ServiceResponse:
        """Obtiene las preferencias de alertas del usuario autenticado."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        prefs = self.repository.get_or_create_preferences(int(user["id"]))
        return ServiceResponse(200, {"preferences": prefs})

    def update_preferences(
        self, auth_header: str | None, data: dict[str, Any] | None
    ) -> ServiceResponse:
        """Actualiza las preferencias de alertas del usuario autenticado."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        prefs = self.repository.update_preferences(
            user_id=int(user["id"]),
            warning_enabled=bool(data["warning_enabled"]) if "warning_enabled" in data else None,
            exceeded_enabled=bool(data["exceeded_enabled"]) if "exceeded_enabled" in data else None,
            digest_enabled=bool(data["digest_enabled"]) if "digest_enabled" in data else None,
        )
        return ServiceResponse(200, {"preferences": prefs})
