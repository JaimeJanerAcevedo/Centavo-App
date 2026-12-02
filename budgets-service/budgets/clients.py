"""Clientes HTTP hacia microservicios hermanos (auth, transactions y notifications)."""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Protocol
from urllib.parse import quote


class AuthClientProtocol(Protocol):
    """Interfaz para validar sesiones contra auth-service."""

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None: ...


class TransactionsClientProtocol(Protocol):
    """Interfaz para consultar el resumen de gasto en transactions-service."""

    def fetch_spending_summary(self, auth_header: str, month: str) -> dict[str, Any]: ...


class NotificationsClientProtocol(Protocol):
    """Interfaz para enviar alertas de umbral y sobregasto a notifications-service."""

    def send_alert(self, auth_header: str, payload: dict[str, Any]) -> dict[str, Any] | None: ...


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


class TransactionsClient:
    """Cliente HTTP que consulta GET /transactions/summary en transactions-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 3.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def fetch_spending_summary(self, auth_header: str, month: str) -> dict[str, Any]:
        url = f"{self.base_url}/transactions/summary?month={quote(month)}"
        req = urllib.request.Request(url, headers={"Authorization": auth_header}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if isinstance(data, dict):
                        return data
        except (OSError, ValueError, json.JSONDecodeError):
            return {"total_expense": 0.0, "by_category": []}
        return {"total_expense": 0.0, "by_category": []}


class NotificationsClient:
    """Cliente HTTP que envía alertas a POST /notifications/alerts de notifications-service."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 3.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def send_alert(self, auth_header: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/notifications/alerts",
            data=body,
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
            return {"error": str(exc)}
