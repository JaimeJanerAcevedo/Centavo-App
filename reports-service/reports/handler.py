"""Capa HTTP de reports-service basada en BaseHTTPRequestHandler (stdlib)."""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse

from .logging_utils import safe_log
from .service import FileResponse, ReportsService

_REPORT_FILE_ID_PATTERN = re.compile(r"^/reports/files/(\d+)$")


class ReportsHandler(BaseHTTPRequestHandler):
    """Manejador HTTP de reports-service sin lógica de negocio ni SQL inline."""

    protocol_version = "HTTP/1.1"
    reports_service: ReportsService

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

    def send_file(self, response: FileResponse) -> None:
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{response.filename}"')
        self.send_header("Content-Length", str(len(response.content)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(response.content)

    def read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            if not raw.strip():
                return {}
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
                    "service": "reports-service",
                    "port": self.reports_service.config.port,
                },
            )
            return

        if path == "/reports/monthly":
            save = (qs.get("save", ["false"])[0] or "false").lower() == "true"
            res = self.reports_service.get_monthly_report(
                self.headers.get("Authorization"),
                month=qs.get("month", [None])[0],
                save=save,
                file_format=qs.get("format", [None])[0],
            )
            self.send_json(res.status, res.payload)
            return

        if path == "/reports/history":
            res = self.reports_service.get_history(self.headers.get("Authorization"))
            self.send_json(res.status, res.payload)
            return

        if path == "/reports/files":
            res = self.reports_service.list_files(self.headers.get("Authorization"))
            self.send_json(res.status, res.payload)
            return

        file_match = _REPORT_FILE_ID_PATTERN.match(path)
        if file_match:
            res = self.reports_service.download_file(
                self.headers.get("Authorization"),
                int(file_match.group(1)),
            )
            if isinstance(res, FileResponse):
                self.send_file(res)
            else:
                self.send_json(res.status, res.payload)
            return

        if path == "/reports/export.csv":
            res = self.reports_service.export_csv(
                self.headers.get("Authorization"),
                month=qs.get("month", [None])[0],
            )
            if isinstance(res, FileResponse):
                self.send_file(res)
            else:
                self.send_json(res.status, res.payload)
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path != "/reports/generate":
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        res = self.reports_service.generate_report(
            self.headers.get("Authorization"),
            self.read_json(),
        )
        self.send_json(res.status, res.payload)


def create_reports_handler(
    reports_service: ReportsService,
) -> type[ReportsHandler]:
    """Crea una subclase de ReportsHandler vinculada a una instancia de ReportsService."""

    class BoundReportsHandler(ReportsHandler):
        pass

    BoundReportsHandler.reports_service = reports_service
    return BoundReportsHandler
