"""Centavo - frontend (Port 8000).

Servidor ligero de archivos estáticos para el dashboard SPA de Centavo.
Expone /config.js dinámicamente con las URLs de los 5 microservicios.
"""

from __future__ import annotations

import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "0.0.0.0")
PUBLIC_DIR = Path(__file__).parent / "public"

SERVICE_CONFIG = {
    "auth": os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/"),
    "transactions": os.environ.get("TRANSACTIONS_SERVICE_URL", "http://127.0.0.1:8002").rstrip("/"),
    "budgets": os.environ.get("BUDGETS_SERVICE_URL", "http://127.0.0.1:8003").rstrip("/"),
    "notifications": os.environ.get("NOTIFICATIONS_SERVICE_URL", "http://127.0.0.1:8004").rstrip("/"),
    "reports": os.environ.get("REPORTS_SERVICE_URL", "http://127.0.0.1:8005").rstrip("/"),
}


class FrontendHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[frontend] {self.address_string()} - {format % args}")

    def send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        if path == "/health":
            payload = json.dumps({"status": "ok", "service": "frontend", "port": PORT}).encode("utf-8")
            self.send_bytes(200, "application/json; charset=utf-8", payload)
            return

        if path == "/config.js":
            js = f"window.CENTAVO_CONFIG = {json.dumps(SERVICE_CONFIG)};\n".encode()
            self.send_bytes(200, "application/javascript; charset=utf-8", js)
            return

        rel = path.lstrip("/") or "index.html"
        target = (PUBLIC_DIR / rel).resolve()
        if not str(target).startswith(str(PUBLIC_DIR.resolve())) or not target.is_file():
            target = PUBLIC_DIR / "index.html"

        mime, _ = mimetypes.guess_type(str(target))
        content_type = mime or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"

        self.send_bytes(200, content_type, target.read_bytes())


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), FrontendHandler)
    print(f"[frontend] Dashboard disponible en http://127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[frontend] Detenido.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
