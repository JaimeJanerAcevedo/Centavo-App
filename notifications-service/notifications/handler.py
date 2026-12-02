"""Capa HTTP de notifications-service basada en BaseHTTPRequestHandler (stdlib)."""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse

from .logging_utils import safe_log
from .service import NotificationsService

_NOTIFICATION_READ_PATTERN = re.compile(r"^/notifications/(\d+)/read$")
_NOTIFICATION_ID_PATTERN = re.compile(r"^/notifications/(\d+)$")


class NotificationsHandler(BaseHTTPRequestHandler):
    """Manejador HTTP de notifications-service sin lógica de negocio ni SQL inline."""

    protocol_version = "HTTP/1.1"
    notifications_service: NotificationsService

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
                    "service": "notifications-service",
                    "port": self.notifications_service.config.port,
                },
            )
            return

        if path == "/notifications/preferences":
            res = self.notifications_service.get_preferences(self.headers.get("Authorization"))
            self.send_json(res.status, res.payload)
            return

        if path == "/notifications":
            unread_only = (qs.get("unread_only", ["false"])[0] or "false").lower() == "true"
            res = self.notifications_service.list_notifications(
                self.headers.get("Authorization"),
                unread_only=unread_only,
                month=qs.get("month", [None])[0],
                severity=qs.get("severity", [None])[0],
            )
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"

        if path == "/notifications/read-all":
            res = self.notifications_service.mark_all_read(self.headers.get("Authorization"))
            self.send_json(res.status, res.payload)
            return

        if path == "/notifications/alerts":
            res = self.notifications_service.create_alert(
                self.headers.get("Authorization"),
                self.read_json(),
            )
            self.send_json(res.status, res.payload)
            return

        if path == "/notifications/events/transaction":
            res = self.notifications_service.process_transaction_event(
                self.headers.get("Authorization"),
                self.read_json(),
            )
            self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = _NOTIFICATION_READ_PATTERN.match(path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.notifications_service.mark_read(
            self.headers.get("Authorization"),
            int(match.group(1)),
        )
        self.send_json(res.status, res.payload)

    def do_PUT(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path != "/notifications/preferences":
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.notifications_service.update_preferences(
            self.headers.get("Authorization"),
            self.read_json(),
        )
        self.send_json(res.status, res.payload)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = _NOTIFICATION_ID_PATTERN.match(path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.notifications_service.delete_alert(
            self.headers.get("Authorization"),
            int(match.group(1)),
        )
        self.send_json(res.status, res.payload)


def create_notifications_handler(
    notifications_service: NotificationsService,
) -> type[NotificationsHandler]:
    """Crea una subclase de NotificationsHandler vinculada a una instancia de NotificationsService."""

    class BoundNotificationsHandler(NotificationsHandler):
        pass

    BoundNotificationsHandler.notifications_service = notifications_service
    return BoundNotificationsHandler
