"""Clientes HTTP hacia microservicios hermanos (auth-service y budgets-service)."""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Protocol


class AuthClientProtocol(Protocol):
    """Interfaz para validar sesiones contra auth-service."""

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None: ...


class BudgetsClientProtocol(Protocol):
    """Interfaz para disparar evaluación de presupuestos en budgets-service."""

    def evaluate_budget(
        self, auth_header: str, month: str, category: str
    ) -> dict[str, Any] | None: ...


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
    """Cliente HTTP que notifica gastos a POST /budgets/evaluate de budgets-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 3.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def evaluate_budget(
        self, auth_header: str, month: str, category: str
    ) -> dict[str, Any] | None:
        payload = json.dumps({"month": month, "category": category}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/budgets/evaluate",
            data=payload,
            headers={
                "Authorization": auth_header,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return {"skipped": True, "reason": str(exc)}
