"""Clientes HTTP hacia microservicios hermanos (auth, transactions, budgets y notifications)."""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Protocol
from urllib.parse import quote


class AuthClientProtocol(Protocol):
    """Interfaz para validar sesiones contra auth-service."""

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None: ...


class TransactionsClientProtocol(Protocol):
    """Interfaz para consultar resúmenes y movimientos en transactions-service."""

    def fetch_summary(self, auth_header: str, month: str) -> dict[str, Any] | None: ...

    def fetch_transactions(self, auth_header: str, month: str) -> list[dict[str, Any]] | None: ...


class BudgetsClientProtocol(Protocol):
    """Interfaz para consultar presupuestos mensuales en budgets-service."""

    def fetch_budgets_data(self, auth_header: str, month: str) -> dict[str, Any] | None: ...


class NotificationsClientProtocol(Protocol):
    """Interfaz para consultar alertas mensuales en notifications-service."""

    def fetch_notifications_data(self, auth_header: str, month: str) -> dict[str, Any] | None: ...


def _http_get_json(url: str, auth_header: str, *, timeout_seconds: float) -> dict[str, Any] | None:
    req = urllib.request.Request(
        url,
        headers={"Authorization": auth_header},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            if resp.status == 200:
                parsed = json.loads(resp.read().decode("utf-8"))
                return parsed if isinstance(parsed, dict) else None
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return None


class AuthClient:
    """Cliente HTTP que valida tokens Bearer contra GET /auth/verify de auth-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 4.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None:
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        data = _http_get_json(
            f"{self.base_url}/auth/verify",
            auth_header,
            timeout_seconds=self.timeout_seconds,
        )
        if data and data.get("valid") and isinstance(data.get("user"), dict):
            return data["user"]
        return None


class TransactionsClient:
    """Cliente HTTP para consultar resúmenes y transacciones en transactions-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 4.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def fetch_summary(self, auth_header: str, month: str) -> dict[str, Any] | None:
        url = f"{self.base_url}/transactions/summary?month={quote(month)}"
        return _http_get_json(url, auth_header, timeout_seconds=self.timeout_seconds)

    def fetch_transactions(self, auth_header: str, month: str) -> list[dict[str, Any]] | None:
        url = f"{self.base_url}/transactions?month={quote(month)}"
        data = _http_get_json(url, auth_header, timeout_seconds=self.timeout_seconds)
        if not data:
            return None
        transactions = data.get("transactions")
        if isinstance(transactions, list):
            return [tx for tx in transactions if isinstance(tx, dict)]
        return None


class BudgetsClient:
    """Cliente HTTP que consulta GET /budgets?month=YYYY-MM en budgets-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 4.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def fetch_budgets_data(self, auth_header: str, month: str) -> dict[str, Any] | None:
        url = f"{self.base_url}/budgets?month={quote(month)}"
        return _http_get_json(url, auth_header, timeout_seconds=self.timeout_seconds)


class NotificationsClient:
    """Cliente HTTP que consulta GET /notifications?month=YYYY-MM en notifications-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 4.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def fetch_notifications_data(self, auth_header: str, month: str) -> dict[str, Any] | None:
        url = f"{self.base_url}/notifications?month={quote(month)}"
        return _http_get_json(url, auth_header, timeout_seconds=self.timeout_seconds)
