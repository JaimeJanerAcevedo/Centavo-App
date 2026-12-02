"""Capa HTTP de budgets-service basada en BaseHTTPRequestHandler (stdlib)."""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse

from .logging_utils import safe_log
from .service import BudgetsService

_BUDGET_ID_PATTERN = re.compile(r"^/budgets/(\d+)$")


class BudgetsHandler(BaseHTTPRequestHandler):
    """Manejador HTTP de budgets-service sin lógica de negocio ni SQL inline."""

    protocol_version = "HTTP/1.1"
    budgets_service: BudgetsService

    def log_message(self, format: str, *args: Any) -> None:
        safe_log(f"{self.address_string()} - {format % args}")

    def send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else None
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return None

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = parse_qs(parsed.query)

        if path == "/health":
            self.send_json(
                200,
                {
                    "status": "ok",
                    "service": "budgets-service",
                    "port": self.budgets_service.config.port,
                },
            )
            return

        if path == "/budgets":
            res = self.budgets_service.list_budgets(
                self.headers.get("Authorization"),
                month=qs.get("month", [None])[0],
                category=qs.get("category", [None])[0],
                period=qs.get("period", [None])[0],
            )
            self.send_json(res.status, res.payload)
            return

        match = _BUDGET_ID_PATTERN.match(path)
        if match:
            res = self.budgets_service.get_budget(
                self.headers.get("Authorization"),
                int(match.group(1)),
            )
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        data = self.read_json()

        if path == "/budgets/evaluate":
            res = self.budgets_service.evaluate_budgets(
                self.headers.get("Authorization"),
                data,
            )
            self.send_json(res.status, res.payload)
            return

        if path == "/budgets":
            res = self.budgets_service.create_budget(
                self.headers.get("Authorization"),
                data,
            )
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = _BUDGET_ID_PATTERN.match(path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.budgets_service.update_budget(
            self.headers.get("Authorization"),
            int(match.group(1)),
            self.read_json(),
        )
        self.send_json(res.status, res.payload)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = _BUDGET_ID_PATTERN.match(path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.budgets_service.delete_budget(
            self.headers.get("Authorization"),
            int(match.group(1)),
        )
        self.send_json(res.status, res.payload)


def create_budgets_handler(budgets_service: BudgetsService) -> type[BudgetsHandler]:
    """Crea una subclase de BudgetsHandler vinculada a una instancia de BudgetsService."""

    class BoundBudgetsHandler(BudgetsHandler):
        pass

    BoundBudgetsHandler.budgets_service = budgets_service
    return BoundBudgetsHandler
