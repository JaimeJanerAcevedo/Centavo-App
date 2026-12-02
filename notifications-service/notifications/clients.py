"""Clientes HTTP hacia microservicios hermanos (auth y budgets)."""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Protocol
from urllib.parse import quote


class AuthClientProtocol(Protocol):
    """Interfaz para validar sesiones contra auth-service."""

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None: ...


class BudgetsClientProtocol(Protocol):
    """Interfaz para consultar presupuestos vigentes en budgets-service."""

    def fetch_budgets(self, auth_header: str, month: str) -> list[dict[str, Any]] | None: ...


class AuthClient:
    """Cliente HTTP que valida tokens Bearer contra GET /auth/verify de auth-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 3.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None:
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        req = urllib.request.Request(
            f"{self.base_url}/auth/verify",
            headers={"Authorization": auth_header},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if data.get("valid") and isinstance(data.get("user"), dict):
                        return data["user"]
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        return None


class BudgetsClient:
    """Cliente HTTP que consulta GET /budgets?month=YYYY-MM en budgets-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 3.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def fetch_budgets(self, auth_header: str, month: str) -> list[dict[str, Any]] | None:
        url = f"{self.base_url}/budgets?month={quote(month)}"
        req = urllib.request.Request(
            url,
            headers={"Authorization": auth_header},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    budgets = data.get("budgets") if isinstance(data, dict) else None
                    if isinstance(budgets, list):
                        return [b for b in budgets if isinstance(b, dict)]
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        return None
