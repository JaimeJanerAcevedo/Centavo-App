"""Centavo - budgets-service (Port 8003).

Microservicio independiente de presupuestos mensuales:
- Define límites de gasto por categoría o un límite global mensual ('TOTAL').
- Consulta a transactions-service el gasto acumulado real del mes.
- Evalúa umbrales de advertencia (por defecto 80%) y sobregasto (>100%).
- Envía alertas automáticamente a notifications-service cuando se supera el umbral.
- Valida identidad consultando a auth-service.
- Persistencia aislada en SQLite (budgets-service/data/budgets.db).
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
from urllib.parse import parse_qs, quote, urlparse

PORT = int(os.environ.get("PORT", "8003"))
HOST = os.environ.get("HOST", "0.0.0.0")
AUTH_SERVICE_URL = os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
TRANSACTIONS_SERVICE_URL = os.environ.get("TRANSACTIONS_SERVICE_URL", "http://127.0.0.1:8002").rstrip("/")
NOTIFICATIONS_SERVICE_URL = os.environ.get("NOTIFICATIONS_SERVICE_URL", "http://127.0.0.1:8004").rstrip("/")

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "budgets.db"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def current_month_str() -> str:
    return datetime.now().strftime("%Y-%m")


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                month TEXT NOT NULL,
                limit_amount REAL NOT NULL CHECK(limit_amount > 0),
                alert_threshold REAL NOT NULL DEFAULT 0.8,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, category, month)
            )
            """
        )
        conn.commit()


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


def fetch_spending_summary(auth_header: str, month: str) -> dict[str, Any]:
    url = f"{TRANSACTIONS_SERVICE_URL}/transactions/summary?month={quote(month)}"
    req = urllib.request.Request(url, headers={"Authorization": auth_header}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {"total_expense": 0.0, "by_category": []}
    return {"total_expense": 0.0, "by_category": []}


def send_alert_to_notifications(auth_header: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{NOTIFICATIONS_SERVICE_URL}/notifications/alerts",
        data=body,
        headers={
            "Authorization": auth_header,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"error": str(exc)}


def enrich_budget(row: sqlite3.Row, summary: dict[str, Any]) -> dict[str, Any]:
    cat_map = {item["category"]: float(item["total"]) for item in summary.get("by_category", [])}
    category = row["category"]
    limit_amount = round(float(row["limit_amount"]), 2)
    threshold = float(row["alert_threshold"])

    spent = (
        round(float(summary.get("total_expense", 0.0)), 2)
        if category == "TOTAL"
        else round(cat_map.get(category, 0.0), 2)
    )
    remaining = round(limit_amount - spent, 2)
    percentage = round((spent / limit_amount) * 100.0, 1) if limit_amount > 0 else 0.0

    if spent > limit_amount:
        status = "exceeded"
    elif percentage >= threshold * 100.0:
        status = "warning"
    else:
        status = "ok"

    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "category": category,
        "month": row["month"],
        "limit_amount": limit_amount,
        "alert_threshold": threshold,
        "spent": spent,
        "remaining": remaining,
        "percentage": percentage,
        "status": status,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def evaluate_and_notify(
    user_id: int,
    auth_header: str,
    month: str,
    target_category: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    summary = fetch_spending_summary(auth_header, month)
    with get_conn() as conn:
        if target_category:
            rows = conn.execute(
                """
                SELECT * FROM budgets
                WHERE user_id = ? AND month = ? AND (category = ? OR category = 'TOTAL')
                ORDER BY CASE WHEN category = 'TOTAL' THEN 0 ELSE 1 END, category ASC
                """,
                (user_id, month, target_category),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM budgets
                WHERE user_id = ? AND month = ?
                ORDER BY CASE WHEN category = 'TOTAL' THEN 0 ELSE 1 END, category ASC
                """,
                (user_id, month),
            ).fetchall()

    enriched = [enrich_budget(r, summary) for r in rows]
    alerts_triggered: list[dict[str, Any]] = []

    for b in enriched:
        if b["status"] in ("warning", "exceeded"):
            label = "Presupuesto general" if b["category"] == "TOTAL" else f"Categoría {b['category']}"
            if b["status"] == "exceeded":
                over = round(b["spent"] - b["limit_amount"], 2)
                title = f"Sobregasto en {label}"
                message = (
                    f"Superaste tu límite de {b['limit_amount']:.2f} en {label} ({month}). "
                    f"Llevas gastado {b['spent']:.2f} ({b['percentage']:.1f}%), excediendo por {over:.2f}."
                )
                alert_type = "overspend"
            else:
                title = f"Cerca del límite en {label}"
                message = (
                    f"Alcanzaste el {b['percentage']:.1f}% de tu presupuesto en {label} ({month}). "
                    f"Gastado: {b['spent']:.2f} de {b['limit_amount']:.2f}."
                )
                alert_type = "threshold_warning"

            alert_payload = {
                "severity": b["status"],
                "type": alert_type,
                "category": b["category"],
                "month": month,
                "title": title,
                "message": message,
                "spent": b["spent"],
                "limit_amount": b["limit_amount"],
                "percentage": b["percentage"],
            }
            resp = send_alert_to_notifications(auth_header, alert_payload)
            alerts_triggered.append({"budget_category": b["category"], "severity": b["status"], "response": resp})

    return enriched, alerts_triggered


class BudgetsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[budgets-service] {self.address_string()} - {format % args}")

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

    def require_user(self) -> tuple[dict[str, Any], str] | None:
        auth_header = self.headers.get("Authorization", "")
        user = verify_user_with_auth_service(auth_header)
        if not user:
            self.send_json(401, {"error": "No autorizado"})
            return None
        return user, auth_header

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
            self.send_json(200, {"status": "ok", "service": "budgets-service", "port": PORT})
            return

        if path == "/budgets":
            auth = self.require_user()
            if not auth:
                return
            user, auth_header = auth
            user_id = int(user["id"])
            month = (qs.get("month", [current_month_str()])[0] or current_month_str()).strip()

            summary = fetch_spending_summary(auth_header, month)
            with get_conn() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM budgets
                    WHERE user_id = ? AND month = ?
                    ORDER BY CASE WHEN category = 'TOTAL' THEN 0 ELSE 1 END, category ASC
                    """,
                    (user_id, month),
                ).fetchall()

            budgets = [enrich_budget(r, summary) for r in rows]
            category_budgets = [b for b in budgets if b["category"] != "TOTAL"]
            total_budget = next((b for b in budgets if b["category"] == "TOTAL"), None)

            total_budgeted = (
                total_budget["limit_amount"]
                if total_budget
                else round(sum(b["limit_amount"] for b in category_budgets), 2)
            )
            total_spent = round(float(summary.get("total_expense", 0.0)), 2)

            self.send_json(
                200,
                {
                    "month": month,
                    "budgets": budgets,
                    "summary": {
                        "total_budgeted": total_budgeted,
                        "total_spent": total_spent,
                        "overall_percentage": round((total_spent / total_budgeted) * 100.0, 1)
                        if total_budgeted > 0
                        else 0.0,
                        "exceeded_count": sum(1 for b in budgets if b["status"] == "exceeded"),
                        "warning_count": sum(1 for b in budgets if b["status"] == "warning"),
                    },
                },
            )
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        auth = self.require_user()
        if not auth:
            return
        user, auth_header = auth
        user_id = int(user["id"])

        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        if path == "/budgets/evaluate":
            month = str(data.get("month", current_month_str())).strip() or current_month_str()
            category = data.get("category")
            if category is not None:
                category = str(category).strip() or None
            evaluated, alerts = evaluate_and_notify(user_id, auth_header, month, category)
            self.send_json(200, {"month": month, "evaluated": evaluated, "alerts_triggered": alerts})
            return

        if path == "/budgets":
            category = str(data.get("category", "")).strip()
            month = str(data.get("month", current_month_str())).strip() or current_month_str()
            try:
                limit_amount = float(data.get("limit_amount", 0))
            except (TypeError, ValueError):
                limit_amount = 0.0
            try:
                alert_threshold = float(data.get("alert_threshold", 0.8))
            except (TypeError, ValueError):
                alert_threshold = 0.8

            if not category:
                self.send_json(400, {"error": "La categoría es obligatoria (o 'TOTAL' para límite global)"})
                return
            if not re.match(r"^\d{4}-\d{2}$", month):
                self.send_json(400, {"error": "El mes debe tener formato YYYY-MM"})
                return
            if limit_amount <= 0:
                self.send_json(400, {"error": "El límite debe ser mayor a 0"})
                return
            if not (0.1 <= alert_threshold <= 1.0):
                alert_threshold = 0.8

            now = utc_now_iso()
            with get_conn() as conn:
                existing = conn.execute(
                    "SELECT id FROM budgets WHERE user_id = ? AND category = ? AND month = ?",
                    (user_id, category, month),
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE budgets
                        SET limit_amount = ?, alert_threshold = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (round(limit_amount, 2), alert_threshold, now, existing["id"]),
                    )
                    budget_id = existing["id"]
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO budgets (user_id, category, month, limit_amount, alert_threshold, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (user_id, category, month, round(limit_amount, 2), alert_threshold, now, now),
                    )
                    budget_id = cur.lastrowid
                conn.commit()
                row = conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()

            evaluated, alerts = evaluate_and_notify(
                user_id, auth_header, month, None if category == "TOTAL" else category
            )
            enriched = next((b for b in evaluated if b["id"] == budget_id), None)
            if not enriched:
                summary = fetch_spending_summary(auth_header, month)
                enriched = enrich_budget(row, summary)

            self.send_json(201, {"budget": enriched, "alerts_triggered": alerts})
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = re.match(r"^/budgets/(\d+)$", path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        auth = self.require_user()
        if not auth:
            return
        user, auth_header = auth
        user_id = int(user["id"])
        budget_id = int(match.group(1))

        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        with get_conn() as conn:
            existing = conn.execute(
                "SELECT * FROM budgets WHERE id = ? AND user_id = ?", (budget_id, user_id)
            ).fetchone()
            if not existing:
                self.send_json(404, {"error": "Presupuesto no encontrado"})
                return

            try:
                limit_amount = float(data.get("limit_amount", existing["limit_amount"]))
            except (TypeError, ValueError):
                limit_amount = float(existing["limit_amount"])
            if limit_amount <= 0:
                self.send_json(400, {"error": "El límite debe ser mayor a 0"})
                return

            try:
                alert_threshold = float(data.get("alert_threshold", existing["alert_threshold"]))
            except (TypeError, ValueError):
                alert_threshold = float(existing["alert_threshold"])
            if not (0.1 <= alert_threshold <= 1.0):
                alert_threshold = float(existing["alert_threshold"])

            conn.execute(
                "UPDATE budgets SET limit_amount = ?, alert_threshold = ?, updated_at = ? WHERE id = ?",
                (round(limit_amount, 2), alert_threshold, utc_now_iso(), budget_id),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()

        evaluated, alerts = evaluate_and_notify(
            user_id, auth_header, updated["month"], None if updated["category"] == "TOTAL" else updated["category"]
        )
        enriched = next((b for b in evaluated if b["id"] == budget_id), None)
        if not enriched:
            summary = fetch_spending_summary(auth_header, updated["month"])
            enriched = enrich_budget(updated, summary)

        self.send_json(200, {"budget": enriched, "alerts_triggered": alerts})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = re.match(r"^/budgets/(\d+)$", path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        auth = self.require_user()
        if not auth:
            return
        user, _ = auth
        user_id = int(user["id"])
        budget_id = int(match.group(1))

        with get_conn() as conn:
            cur = conn.execute("DELETE FROM budgets WHERE id = ? AND user_id = ?", (budget_id, user_id))
            conn.commit()
            if cur.rowcount == 0:
                self.send_json(404, {"error": "Presupuesto no encontrado"})
                return

        self.send_json(200, {"deleted": True, "id": budget_id})


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), BudgetsHandler)
    print(f"[budgets-service] Escuchando en http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[budgets-service] Detenido.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
