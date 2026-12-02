"""Capa HTTP de auth-service basada en BaseHTTPRequestHandler (stdlib)."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import urlparse

from .logging_utils import safe_log
from .service import AuthService


class AuthHandler(BaseHTTPRequestHandler):
    """Manejador HTTP de auth-service sin lógica de sesión ni hashing inline."""

    protocol_version = "HTTP/1.1"
    auth_service: AuthService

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
        path = urlparse(self.path).path.rstrip("/") or "/"

        if path == "/health":
            self.send_json(
                200,
                {
                    "status": "ok",
                    "service": "auth-service",
                    "port": self.auth_service.config.port,
                },
            )
            return

        if path == "/auth/verify":
            res = self.auth_service.verify_session(self.headers.get("Authorization"))
            self.send_json(res.status, res.payload)
            return

        if path == "/auth/me":
            res = self.auth_service.get_current_user(self.headers.get("Authorization"))
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        if path == "/auth/register":
            res = self.auth_service.register(data)
            self.send_json(res.status, res.payload)
            return

        if path == "/auth/login":
            res = self.auth_service.login(data)
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path != "/auth/me":
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.auth_service.update_current_user(
            self.headers.get("Authorization"),
            self.read_json(),
        )
        self.send_json(res.status, res.payload)


def create_auth_handler(auth_service: AuthService) -> type[AuthHandler]:
    """Crea una subclase de AuthHandler vinculada a una instancia concreta de AuthService."""

    class BoundAuthHandler(AuthHandler):
        pass

    BoundAuthHandler.auth_service = auth_service
    return BoundAuthHandler
