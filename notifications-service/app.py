"""Centavo - notifications-service (Port 8004).

Microservicio independiente de alertas de sobregasto y notificaciones:
- Recibe eventos de alerta desde budgets-service cuando un presupuesto se acerca o supera su límite.
- Deduplica alertas no leídas del mismo mes/categoría/severidad actualizando montos en tiempo real.
- Permite gestionar preferencias de alertas por usuario y marcar alertas como leídas o eliminarlas.
- Valida identidad consultando a auth-service.
- Persistencia aislada en SQLite (notifications-service/data/notifications.db).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("PORT", "8004"))
HOST = os.environ.get("HOST", "0.0.0.0")
AUTH_SERVICE_URL = os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "notifications.db"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                severity TEXT NOT NULL,
                type TEXT NOT NULL,
                category TEXT NOT NULL,
                month TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                spent REAL NOT NULL DEFAULT 0,
                limit_amount REAL NOT NULL DEFAULT 0,
                percentage REAL NOT NULL DEFAULT 0,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS preferences (
                user_id INTEGER PRIMARY KEY,
                warning_enabled INTEGER NOT NULL DEFAULT 1,
                exceeded_enabled INTEGER NOT NULL DEFAULT 1,
                digest_enabled INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        conn.commit()


def serialize_alert(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "severity": row["severity"],
        "type": row["type"],
        "category": row["category"],
        "month": row["month"],
        "title": row["title"],
        "message": row["message"],
        "spent": round(float(row["spent"]), 2),
        "limit_amount": round(float(row["limit_amount"]), 2),
        "percentage": round(float(row["percentage"]), 1),
        "is_read": bool(row["is_read"]),
        "created_at": row["created_at"],
    }


def get_or_create_prefs(conn: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM preferences WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        conn.execute(
            "INSERT INTO preferences (user_id, warning_enabled, exceeded_enabled, digest_enabled) VALUES (?, 1, 1, 1)",
            (user_id,),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM preferences WHERE user_id = ?", (user_id,)).fetchone()
    return {
        "user_id": row["user_id"],
        "warning_enabled": bool(row["warning_enabled"]),
        "exceeded_enabled": bool(row["exceeded_enabled"]),
        "digest_enabled": bool(row["digest_enabled"]),
    }


def verify_user_with_auth_service(auth_header: str) -> dict[str, Any] | None:
    if not auth_header.startswith("Bearer "):
        return None
    req = urllib.request.Request(
        f"{AUTH_SERVICE_URL}/auth/verify",
        headers={"Authorization": auth_header},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("valid"):
                    return data.get("user")
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return None


class NotificationsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[notifications-service] {self.address_string()} - {format % args}")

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
            return json.loads(raw.decode("utf-8"))
        except (ValueError, json.JSONDecodeError):
            return None

    def require_user(self) -> dict[str, Any] | None:
        auth_header = self.headers.get("Authorization", "")
        user = verify_user_with_auth_service(auth_header)
        if not user:
            self.send_json(401, {"error": "No autorizado"})
            return None
        return user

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
            self.send_json(200, {"status": "ok", "service": "notifications-service", "port": PORT})
            return

        user = self.require_user()
        if not user:
            return
        user_id = int(user["id"])

        if path == "/notifications/preferences":
            with get_conn() as conn:
                prefs = get_or_create_prefs(conn, user_id)
            self.send_json(200, {"preferences": prefs})
            return

        if path == "/notifications":
            unread_only = (qs.get("unread_only", ["false"])[0] or "false").lower() == "true"
            month = qs.get("month", [None])[0]

            clauses = ["user_id = ?"]
            params: list[Any] = [user_id]
            if unread_only:
                clauses.append("is_read = 0")
            if month:
                clauses.append("month = ?")
                params.append(month.strip())

            where_sql = " AND ".join(clauses)
            with get_conn() as conn:
                rows = conn.execute(
                    f"SELECT * FROM alerts WHERE {where_sql} ORDER BY is_read ASC, created_at DESC, id DESC",
                    params,
                ).fetchall()
                unread_count = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM alerts WHERE user_id = ? AND is_read = 0",
                    (user_id,),
                ).fetchone()["cnt"]

            self.send_json(
                200,
                {
                    "alerts": [serialize_alert(r) for r in rows],
                    "unread_count": int(unread_count),
                },
            )
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        user = self.require_user()
        if not user:
            return
        user_id = int(user["id"])

        if path == "/notifications/read-all":
            with get_conn() as conn:
                conn.execute("UPDATE alerts SET is_read = 1 WHERE user_id = ?", (user_id,))
                conn.commit()
            self.send_json(200, {"marked_all_read": True})
            return

        if path == "/notifications/alerts":
            data = self.read_json()
            if data is None:
                self.send_json(400, {"error": "JSON inválido"})
                return

            severity = str(data.get("severity", "warning")).strip().lower()
            if severity not in ("info", "warning", "exceeded"):
                severity = "warning"

            alert_type = str(data.get("type", "overspend")).strip()
            category = str(data.get("category", "General")).strip()
            month = str(data.get("month", "")).strip()
            title = str(data.get("title", "Alerta de presupuesto")).strip()
            message = str(data.get("message", "")).strip()
            spent = float(data.get("spent", 0.0) or 0.0)
            limit_amount = float(data.get("limit_amount", 0.0) or 0.0)
            percentage = float(data.get("percentage", 0.0) or 0.0)

            with get_conn() as conn:
                prefs = get_or_create_prefs(conn, user_id)
                if severity == "warning" and not prefs["warning_enabled"]:
                    self.send_json(200, {"skipped": True, "reason": "warning_disabled"})
                    return
                if severity == "exceeded" and not prefs["exceeded_enabled"]:
                    self.send_json(200, {"skipped": True, "reason": "exceeded_disabled"})
                    return

                # Deduplicate unread alert for same month + category + severity
                existing = conn.execute(
                    """
                    SELECT * FROM alerts
                    WHERE user_id = ? AND month = ? AND category = ? AND severity = ? AND is_read = 0
                    ORDER BY id DESC LIMIT 1
                    """,
                    (user_id, month, category, severity),
                ).fetchone()

                now = utc_now_iso()
                if existing:
                    conn.execute(
                        """
                        UPDATE alerts
                        SET title = ?, message = ?, spent = ?, limit_amount = ?, percentage = ?, created_at = ?
                        WHERE id = ?
                        """,
                        (title, message, spent, limit_amount, percentage, now, existing["id"]),
                    )
                    conn.commit()
                    row = conn.execute("SELECT * FROM alerts WHERE id = ?", (existing["id"],)).fetchone()
                    self.send_json(200, {"alert": serialize_alert(row), "deduplicated": True})
                    return

                # If severity escalated to 'exceeded', mark previous unread 'warning' as read
                if severity == "exceeded":
                    conn.execute(
                        """
                        UPDATE alerts SET is_read = 1
                        WHERE user_id = ? AND month = ? AND category = ? AND severity = 'warning' AND is_read = 0
                        """,
                        (user_id, month, category),
                    )

                cur = conn.execute(
                    """
                    INSERT INTO alerts
                        (user_id, severity, type, category, month, title, message, spent, limit_amount, percentage, is_read, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (user_id, severity, alert_type, category, month, title, message, spent, limit_amount, percentage, now),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM alerts WHERE id = ?", (cur.lastrowid,)).fetchone()

            self.send_json(201, {"alert": serialize_alert(row), "deduplicated": False})
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = re.match(r"^/notifications/(\d+)/read$", path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        user = self.require_user()
        if not user:
            return
        user_id = int(user["id"])
        alert_id = int(match.group(1))

        with get_conn() as conn:
            cur = conn.execute(
                "UPDATE alerts SET is_read = 1 WHERE id = ? AND user_id = ?", (alert_id, user_id)
            )
            conn.commit()
            if cur.rowcount == 0:
                self.send_json(404, {"error": "Alerta no encontrada"})
                return
            row = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()

        self.send_json(200, {"alert": serialize_alert(row)})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path != "/notifications/preferences":
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        user = self.require_user()
        if not user:
            return
        user_id = int(user["id"])

        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        with get_conn() as conn:
            current = get_or_create_prefs(conn, user_id)
            warning_enabled = 1 if bool(data.get("warning_enabled", current["warning_enabled"])) else 0
            exceeded_enabled = 1 if bool(data.get("exceeded_enabled", current["exceeded_enabled"])) else 0
            digest_enabled = 1 if bool(data.get("digest_enabled", current["digest_enabled"])) else 0

            conn.execute(
                """
                UPDATE preferences
                SET warning_enabled = ?, exceeded_enabled = ?, digest_enabled = ?
                WHERE user_id = ?
                """,
                (warning_enabled, exceeded_enabled, digest_enabled, user_id),
            )
            conn.commit()
            updated = get_or_create_prefs(conn, user_id)

        self.send_json(200, {"preferences": updated})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = re.match(r"^/notifications/(\d+)$", path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        user = self.require_user()
        if not user:
            return
        user_id = int(user["id"])
        alert_id = int(match.group(1))

        with get_conn() as conn:
            cur = conn.execute("DELETE FROM alerts WHERE id = ? AND user_id = ?", (alert_id, user_id))
            conn.commit()
            if cur.rowcount == 0:
                self.send_json(404, {"error": "Alerta no encontrada"})
                return

        self.send_json(200, {"deleted": True, "id": alert_id})


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), NotificationsHandler)
    print(f"[notifications-service] Escuchando en http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[notifications-service] Detenido.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
