"""Casos de uso de transacciones: registro, listado, resumen y categorización."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .categorizer import auto_categorize
from .clients import AuthClientProtocol, BudgetsClientProtocol
from .config import TransactionsConfig
from .repository import TransactionsRepository, current_date_str, current_month_str

_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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


def _is_valid_iso_date(date_str: str) -> bool:
    if not _DATE_PATTERN.match(date_str):
        return False
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return False
    return True


class TransactionsService:
    """Coordina registro, categorización, consulta y resúmenes de transacciones."""

    def __init__(
        self,
        *,
        config: TransactionsConfig,
        repository: TransactionsRepository,
        auth_client: AuthClientProtocol,
        budgets_client: BudgetsClientProtocol,
    ) -> None:
        self.config = config
        self.repository = repository
        self.auth_client = auth_client
        self.budgets_client = budgets_client

    def initialize(self) -> None:
        """Inicializa la base de datos SQLite local de transactions-service."""
        self.repository.init_db()

    def _authenticate(
        self, auth_header: str | None
    ) -> tuple[dict[str, Any], str] | ServiceResponse:
        header = auth_header or ""
        user = self.auth_client.verify_user(header)
        if not user or "id" not in user:
            return ServiceResponse(
                401, {"error": "No autorizado. Inicia sesión en auth-service."}
            )
        return user, header

    def get_categories(self) -> ServiceResponse:
        """Devuelve el catálogo de categorías disponibles para gastos e ingresos."""
        return ServiceResponse(
            200,
            {
                "expense": list(self.config.expense_categories),
                "income": list(self.config.income_categories),
            },
        )

    def categorize(self, data: dict[str, Any] | None) -> ServiceResponse:
        """Previsualiza la categoría sugerida para una descripción."""
        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        description = str(data.get("description", "")).strip()
        tx_type = str(data.get("type", "expense")).strip().lower()
        if tx_type not in ("expense", "income"):
            tx_type = "expense"

        category, matched = auto_categorize(description, tx_type)
        return ServiceResponse(200, {"category": category, "matched_keyword": matched})

    def list_transactions(
        self,
        auth_header: str | None,
        *,
        month: str | None = None,
        date: str | None = None,
        category: str | None = None,
        tx_type: str | None = None,
        search: str | None = None,
    ) -> ServiceResponse:
        """Lista las transacciones del usuario autenticado con filtros opcionales."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        user_id = int(user["id"])

        txs = self.repository.list_transactions(
            user_id=user_id,
            month=month,
            date=date,
            category=category,
            tx_type=tx_type,
            search=search,
        )
        income = sum(t["amount"] for t in txs if t["type"] == "income")
        expense = sum(t["amount"] for t in txs if t["type"] == "expense")
        return ServiceResponse(
            200,
            {
                "transactions": txs,
                "totals": {
                    "income": round(income, 2),
                    "expense": round(expense, 2),
                    "balance": round(income - expense, 2),
                },
            },
        )

    def get_transaction(self, auth_header: str | None, tx_id: int) -> ServiceResponse:
        """Obtiene una transacción puntual perteneciente al usuario autenticado."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        tx = self.repository.get_transaction(tx_id=tx_id, user_id=int(user["id"]))
        if not tx:
            return ServiceResponse(404, {"error": "Transacción no encontrada"})
        return ServiceResponse(200, {"transaction": tx})

    def get_summary(
        self, auth_header: str | None, *, month: str | None = None
    ) -> ServiceResponse:
        """Genera el resumen mensual por categoría y evolución diaria."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        user_id = int(user["id"])

        target_month = (month or current_month_str()).strip() or current_month_str()
        rows = self.repository.list_transactions_for_month(user_id=user_id, month=target_month)

        total_income = 0.0
        total_expense = 0.0
        cat_totals: dict[str, dict[str, Any]] = {}
        daily_map: dict[str, dict[str, Any]] = {}

        for tx in rows:
            amt = float(tx["amount"])
            day = tx["date"]
            if day not in daily_map:
                daily_map[day] = {"date": day, "expense": 0.0, "income": 0.0}
            if tx["type"] == "income":
                total_income += amt
                daily_map[day]["income"] = round(daily_map[day]["income"] + amt, 2)
            else:
                total_expense += amt
                daily_map[day]["expense"] = round(daily_map[day]["expense"] + amt, 2)
                cat = tx["category"]
                if cat not in cat_totals:
                    cat_totals[cat] = {"category": cat, "total": 0.0, "count": 0}
                cat_totals[cat]["total"] += amt
                cat_totals[cat]["count"] += 1

        by_category = []
        for item in sorted(cat_totals.values(), key=lambda x: x["total"], reverse=True):
            pct = (item["total"] / total_expense * 100.0) if total_expense > 0 else 0.0
            by_category.append(
                {
                    "category": item["category"],
                    "total": round(item["total"], 2),
                    "count": item["count"],
                    "percentage": round(pct, 1),
                }
            )

        daily = [daily_map[key] for key in sorted(daily_map.keys())]

        return ServiceResponse(
            200,
            {
                "month": target_month,
                "total_income": round(total_income, 2),
                "total_expense": round(total_expense, 2),
                "balance": round(total_income - total_expense, 2),
                "transaction_count": len(rows),
                "by_category": by_category,
                "daily": daily,
            },
        )

    def create_transaction(
        self, auth_header: str | None, data: dict[str, Any] | None
    ) -> ServiceResponse:
        """Registra una nueva transacción (gasto o ingreso) y evalúa presupuestos si aplica."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        user_id = int(user["id"])

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        tx_type = str(data.get("type", "expense")).strip().lower() or "expense"
        if tx_type not in ("expense", "income"):
            return ServiceResponse(400, {"error": "type debe ser 'expense' o 'income'"})

        amount = _parse_positive_amount(data.get("amount"))
        if amount is None:
            return ServiceResponse(400, {"error": "El monto debe ser mayor a 0"})

        description = str(data.get("description", "")).strip()
        raw_category = str(data.get("category", "")).strip()

        if not raw_category or raw_category.lower() == "auto":
            if not description:
                return ServiceResponse(
                    400,
                    {"error": "Debes indicar una categoría o una descripción para categorizar la transacción"},
                )
            category, _ = auto_categorize(description, tx_type)
            auto_flag = True
        else:
            category = raw_category
            auto_flag = False

        date_str = str(data.get("date", "")).strip() or current_date_str()
        if not _is_valid_iso_date(date_str):
            return ServiceResponse(400, {"error": "La fecha debe tener formato YYYY-MM-DD"})

        notes = str(data.get("notes", "")).strip()

        tx = self.repository.create_transaction(
            user_id=user_id,
            tx_type=tx_type,
            amount=amount,
            description=description,
            category=category,
            auto_categorized=auto_flag,
            date=date_str,
            notes=notes,
        )

        budget_check = None
        if tx_type == "expense":
            budget_check = self.budgets_client.evaluate_budget(header, date_str[:7], category)

        return ServiceResponse(201, {"transaction": tx, "budget_check": budget_check})

    def update_transaction(
        self,
        auth_header: str | None,
        tx_id: int,
        data: dict[str, Any] | None,
    ) -> ServiceResponse:
        """Actualiza una transacción existente y re-evalúa presupuestos si es un gasto."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, header = auth
        user_id = int(user["id"])

        if data is None:
            return ServiceResponse(400, {"error": "JSON inválido"})

        existing = self.repository.get_transaction(tx_id=tx_id, user_id=user_id)
        if not existing:
            return ServiceResponse(404, {"error": "Transacción no encontrada"})

        tx_type = str(data.get("type", existing["type"])).strip().lower()
        if tx_type not in ("expense", "income"):
            tx_type = existing["type"]

        if "amount" in data:
            amount = _parse_positive_amount(data.get("amount"))
            if amount is None:
                return ServiceResponse(400, {"error": "El monto debe ser mayor a 0"})
        else:
            amount = float(existing["amount"])

        description = (
            str(data.get("description", existing["description"])).strip()
            if "description" in data
            else existing["description"]
        )
        raw_category = str(data.get("category", existing["category"])).strip()
        auto_flag = bool(existing["auto_categorized"])
        if raw_category.lower() == "auto" or not raw_category:
            category, _ = auto_categorize(description, tx_type)
            auto_flag = True
        else:
            category = raw_category
            if raw_category != existing["category"]:
                auto_flag = False

        date_str = str(data.get("date", existing["date"])).strip()
        if not _is_valid_iso_date(date_str):
            return ServiceResponse(400, {"error": "La fecha debe tener formato YYYY-MM-DD"})

        notes = str(data.get("notes", existing["notes"])).strip()

        updated = self.repository.update_transaction(
            tx_id=tx_id,
            user_id=user_id,
            tx_type=tx_type,
            amount=amount,
            description=description,
            category=category,
            auto_categorized=auto_flag,
            date=date_str,
            notes=notes,
        )
        if not updated:
            return ServiceResponse(404, {"error": "Transacción no encontrada"})

        budget_check = None
        if updated["type"] == "expense":
            budget_check = self.budgets_client.evaluate_budget(
                header, updated["date"][:7], updated["category"]
            )

        return ServiceResponse(200, {"transaction": updated, "budget_check": budget_check})

    def delete_transaction(self, auth_header: str | None, tx_id: int) -> ServiceResponse:
        """Elimina una transacción perteneciente al usuario autenticado."""
        auth = self._authenticate(auth_header)
        if isinstance(auth, ServiceResponse):
            return auth
        user, _ = auth
        deleted = self.repository.delete_transaction(tx_id=tx_id, user_id=int(user["id"]))
        if not deleted:
            return ServiceResponse(404, {"error": "Transacción no encontrada"})
        return ServiceResponse(200, {"deleted": True, "id": tx_id})
