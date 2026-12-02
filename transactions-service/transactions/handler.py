"""Capa HTTP de transactions-service basada en BaseHTTPRequestHandler (stdlib)."""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse

from .logging_utils import safe_log
from .service import TransactionsService

_TX_ID_PATTERN = re.compile(r"^/transactions/(\d+)$")


class TransactionsHandler(BaseHTTPRequestHandler):
    """Manejador HTTP de transactions-service sin lógica de negocio ni SQL inline."""

    protocol_version = "HTTP/1.1"
    transactions_service: TransactionsService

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
                    "service": "transactions-service",
                    "port": self.transactions_service.config.port,
                },
            )
            return

        if path == "/transactions/categories":
            res = self.transactions_service.get_categories()
            self.send_json(res.status, res.payload)
            return

        if path == "/transactions/summary":
            res = self.transactions_service.get_summary(
                self.headers.get("Authorization"),
                month=qs.get("month", [None])[0],
            )
            self.send_json(res.status, res.payload)
            return

        if path == "/transactions":
            res = self.transactions_service.list_transactions(
                self.headers.get("Authorization"),
                month=qs.get("month", [None])[0],
                date=qs.get("date", [None])[0],
                category=qs.get("category", [None])[0],
                tx_type=qs.get("type", [None])[0],
                search=qs.get("search", [None])[0],
            )
            self.send_json(res.status, res.payload)
            return

        match = _TX_ID_PATTERN.match(path)
        if match:
            res = self.transactions_service.get_transaction(
                self.headers.get("Authorization"),
                int(match.group(1)),
            )
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        data = self.read_json()

        if path == "/transactions/categorize":
            res = self.transactions_service.categorize(data)
            self.send_json(res.status, res.payload)
            return

        if path == "/transactions":
            res = self.transactions_service.create_transaction(
                self.headers.get("Authorization"),
                data,
            )
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = _TX_ID_PATTERN.match(path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.transactions_service.update_transaction(
            self.headers.get("Authorization"),
            int(match.group(1)),
            self.read_json(),
        )
        self.send_json(res.status, res.payload)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = _TX_ID_PATTERN.match(path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.transactions_service.delete_transaction(
            self.headers.get("Authorization"),
            int(match.group(1)),
        )
        self.send_json(res.status, res.payload)


def create_transactions_handler(
    transactions_service: TransactionsService,
) -> type[TransactionsHandler]:
    """Crea una subclase de TransactionsHandler vinculada a una instancia de TransactionsService."""

    class BoundTransactionsHandler(TransactionsHandler):
        pass

    BoundTransactionsHandler.transactions_service = transactions_service
    return BoundTransactionsHandler
