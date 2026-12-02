"""Centavo - reports-service (Port 8005).

Microservicio independiente de reportes financieros automáticos:
- Consolida información desde transactions-service, budgets-service y notifications-service.
- Calcula KPIs mensuales: tasa de ahorro, gasto diario promedio, salud financiera (0-100) y variación mes a mes.
- Genera recomendaciones e insights automáticos en español.
- Persiste instantáneas históricas en SQLite (reports-service/data/reports.db).
- Exporta reportes descargables en formato CSV.
"""

from __future__ import annotations

import calendar
import csv
import io
import json
import os
import sqlite3
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

PORT = int(os.environ.get("PORT", "8005"))
HOST = os.environ.get("HOST", "0.0.0.0")
AUTH_SERVICE_URL = os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
TRANSACTIONS_SERVICE_URL = os.environ.get("TRANSACTIONS_SERVICE_URL", "http://127.0.0.1:8002").rstrip("/")
BUDGETS_SERVICE_URL = os.environ.get("BUDGETS_SERVICE_URL", "http://127.0.0.1:8003").rstrip("/")
NOTIFICATIONS_SERVICE_URL = os.environ.get("NOTIFICATIONS_SERVICE_URL", "http://127.0.0.1:8004").rstrip("/")

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "reports.db"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def current_month_str() -> str:
    return datetime.now().strftime("%Y-%m")


def previous_month_str(month: str) -> str:
    try:
        year, mon = map(int, month.split("-"))
        if mon == 1:
            return f"{year - 1:04d}-12"
        return f"{year:04d}-{mon - 1:02d}"
    except ValueError:
        return month


def days_in_month(month: str) -> int:
    try:
        year, mon = map(int, month.split("-"))
        now = datetime.now()
        if year == now.year and mon == now.month:
            return max(1, now.day)
        return calendar.monthrange(year, mon)[1]
    except ValueError:
        return 30


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                month TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
            """
        )
        conn.commit()


def http_get_json(url: str, auth_header: str) -> dict[str, Any] | None:
    req = urllib.request.Request(url, headers={"Authorization": auth_header}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=4) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return None


def verify_user_with_auth_service(auth_header: str) -> dict[str, Any] | None:
    if not auth_header.startswith("Bearer "):
        return None
    data = http_get_json(f"{AUTH_SERVICE_URL}/auth/verify", auth_header)
    if data and data.get("valid"):
        return data.get("user")
    return None


def build_monthly_report(auth_header: str, month: str) -> dict[str, Any]:
    prev_month = previous_month_str(month)

    tx_summary = http_get_json(
        f"{TRANSACTIONS_SERVICE_URL}/transactions/summary?month={quote(month)}", auth_header
    ) or {"total_income": 0.0, "total_expense": 0.0, "balance": 0.0, "transaction_count": 0, "by_category": [], "daily": []}

    prev_summary = http_get_json(
        f"{TRANSACTIONS_SERVICE_URL}/transactions/summary?month={quote(prev_month)}", auth_header
    ) or {"total_income": 0.0, "total_expense": 0.0, "balance": 0.0}

    budgets_data = http_get_json(
        f"{BUDGETS_SERVICE_URL}/budgets?month={quote(month)}", auth_header
    ) or {"budgets": [], "summary": {"total_budgeted": 0.0, "total_spent": 0.0, "exceeded_count": 0, "warning_count": 0}}

    alerts_data = http_get_json(
        f"{NOTIFICATIONS_SERVICE_URL}/notifications?month={quote(month)}", auth_header
    ) or {"alerts": [], "unread_count": 0}

    total_income = round(float(tx_summary.get("total_income", 0.0)), 2)
    total_expense = round(float(tx_summary.get("total_expense", 0.0)), 2)
    net_savings = round(total_income - total_expense, 2)
    savings_rate = round((net_savings / total_income) * 100.0, 1) if total_income > 0 else 0.0

    prev_expense = round(float(prev_summary.get("total_expense", 0.0)), 2)
    if prev_expense > 0:
        expense_mom_pct = round(((total_expense - prev_expense) / prev_expense) * 100.0, 1)
    else:
        expense_mom_pct = None

    elapsed_days = days_in_month(month)
    avg_daily_expense = round(total_expense / elapsed_days, 2) if elapsed_days > 0 else 0.0

    by_category = tx_summary.get("by_category", [])
    budgets_list = budgets_data.get("budgets", [])
    budget_by_cat = {b["category"]: b for b in budgets_list}

    # Merge spending categories with budget limits
    all_categories = sorted(
        {item["category"] for item in by_category}
        | {b["category"] for b in budgets_list if b["category"] != "TOTAL"}
    )
    spend_map = {item["category"]: item for item in by_category}

    category_breakdown = []
    for cat in all_categories:
        spent = round(float(spend_map.get(cat, {}).get("total", 0.0)), 2)
        count = int(spend_map.get(cat, {}).get("count", 0))
        share = round(float(spend_map.get(cat, {}).get("percentage", 0.0)), 1)
        b = budget_by_cat.get(cat)
        limit_amt = round(float(b["limit_amount"]), 2) if b else None
        variance = round(limit_amt - spent, 2) if limit_amt is not None else None
        status = b["status"] if b else "unbudgeted"
        category_breakdown.append(
            {
                "category": cat,
                "spent": spent,
                "count": count,
                "share_pct": share,
                "budget_limit": limit_amt,
                "variance": variance,
                "status": status,
            }
        )
    category_breakdown.sort(key=lambda x: x["spent"], reverse=True)

    # Financial Health Score (0 - 100)
    score = 70
    if total_income > 0:
        if savings_rate >= 25:
            score += 20
        elif savings_rate >= 10:
            score += 10
        elif savings_rate < 0:
            score -= 25
    exceeded_count = int(budgets_data.get("summary", {}).get("exceeded_count", 0))
    warning_count = int(budgets_data.get("summary", {}).get("warning_count", 0))
    score -= exceeded_count * 12
    score -= warning_count * 4
    if budgets_list and exceeded_count == 0:
        score += 10
    health_score = max(0, min(100, score))

    # Automatic Spanish insights
    insights: list[dict[str, str]] = []
    if total_expense == 0 and total_income == 0:
        insights.append(
            {
                "tone": "info",
                "text": f"Aún no hay movimientos registrados en {month}. Registra tus gastos e ingresos para obtener un análisis automático.",
            }
        )
    else:
        if total_income > 0:
            if savings_rate >= 20:
                insights.append(
                    {
                        "tone": "positive",
                        "text": f"Excelente disciplina: tu tasa de ahorro es del {savings_rate:.1f}% ({net_savings:.2f} ahorrados).",
                    }
                )
            elif savings_rate >= 0:
                insights.append(
                    {
                        "tone": "info",
                        "text": f"Tu tasa de ahorro actual es del {savings_rate:.1f}%. Intenta apuntar al 20% reduciendo gastos variables.",
                    }
                )
            else:
                insights.append(
                    {
                        "tone": "danger",
                        "text": f"Tus gastos superan tus ingresos en {abs(net_savings):.2f} este mes.",
                    }
                )

        if by_category:
            top = by_category[0]
            insights.append(
                {
                    "tone": "info",
                    "text": f"Tu mayor categoría de gasto fue {top['category']} con {top['total']:.2f} ({top['percentage']:.1f}% del total).",
                }
            )

        for b in budgets_list:
            if b["status"] == "exceeded":
                over = round(b["spent"] - b["limit_amount"], 2)
                label = "Presupuesto general" if b["category"] == "TOTAL" else b["category"]
                insights.append(
                    {
                        "tone": "danger",
                        "text": f"Sobregasto en {label}: excediste el límite en {over:.2f} ({b['percentage']:.1f}% usado).",
                    }
                )
            elif b["status"] == "warning":
                label = "Presupuesto general" if b["category"] == "TOTAL" else b["category"]
                insights.append(
                    {
                        "tone": "warning",
                        "text": f"Atención en {label}: llevas consumido el {b['percentage']:.1f}% del presupuesto mensual.",
                    }
                )

        if expense_mom_pct is not None:
            if expense_mom_pct > 10:
                insights.append(
                    {
                        "tone": "warning",
                        "text": f"Tus gastos aumentaron un {expense_mom_pct:.1f}% respecto a {prev_month}.",
                    }
                )
            elif expense_mom_pct < -5:
                insights.append(
                    {
                        "tone": "positive",
                        "text": f"Redujiste tus gastos un {abs(expense_mom_pct):.1f}% en comparación con {prev_month}.",
                    }
                )

    return {
        "month": month,
        "previous_month": prev_month,
        "generated_at": utc_now_iso(),
        "kpis": {
            "total_income": total_income,
            "total_expense": total_expense,
            "net_savings": net_savings,
            "savings_rate_pct": savings_rate,
            "avg_daily_expense": avg_daily_expense,
            "transaction_count": int(tx_summary.get("transaction_count", 0)),
            "expense_mom_pct": expense_mom_pct,
            "health_score": health_score,
        },
        "budgets_summary": budgets_data.get("summary", {}),
        "alerts_count": len(alerts_data.get("alerts", [])),
        "category_breakdown": category_breakdown,
        "daily_trend": tx_summary.get("daily", []),
        "insights": insights,
    }


def save_report_snapshot(user_id: int, report: dict[str, Any]) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO reports (user_id, month, generated_at, payload_json) VALUES (?, ?, ?, ?)",
            (user_id, report["month"], report["generated_at"], json.dumps(report, ensure_ascii=False)),
        )
        conn.commit()
        return int(cur.lastrowid)


class ReportsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[reports-service] {self.address_string()} - {format % args}")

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

    def send_csv(self, filename: str, csv_text: str) -> None:
        body = csv_text.encode("utf-8-sig")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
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
            self.send_json(200, {"status": "ok", "service": "reports-service", "port": PORT})
            return

        auth = self.require_user()
        if not auth:
            return
        user, auth_header = auth
        user_id = int(user["id"])

        if path == "/reports/monthly":
            month = (qs.get("month", [current_month_str()])[0] or current_month_str()).strip()
            save = (qs.get("save", ["false"])[0] or "false").lower() == "true"
            report = build_monthly_report(auth_header, month)
            report_id = save_report_snapshot(user_id, report) if save else None
            self.send_json(200, {"report": report, "snapshot_id": report_id})
            return

        if path == "/reports/history":
            with get_conn() as conn:
                rows = conn.execute(
                    "SELECT id, month, generated_at, payload_json FROM reports WHERE user_id = ? ORDER BY id DESC LIMIT 24",
                    (user_id,),
                ).fetchall()
            history = []
            for r in rows:
                payload = json.loads(r["payload_json"])
                history.append(
                    {
                        "id": r["id"],
                        "month": r["month"],
                        "generated_at": r["generated_at"],
                        "kpis": payload.get("kpis", {}),
                        "insights_count": len(payload.get("insights", [])),
                    }
                )
            self.send_json(200, {"history": history})
            return

        if path == "/reports/export.csv":
            month = (qs.get("month", [current_month_str()])[0] or current_month_str()).strip()
            tx_data = http_get_json(
                f"{TRANSACTIONS_SERVICE_URL}/transactions?month={quote(month)}", auth_header
            ) or {"transactions": []}
            report = build_monthly_report(auth_header, month)

            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["Centavo - Reporte Mensual", month])
            writer.writerow(["Ingresos", report["kpis"]["total_income"]])
            writer.writerow(["Gastos", report["kpis"]["total_expense"]])
            writer.writerow(["Ahorro Neto", report["kpis"]["net_savings"]])
            writer.writerow(["Tasa de Ahorro (%)", report["kpis"]["savings_rate_pct"]])
            writer.writerow(["Puntaje de Salud Financiera", report["kpis"]["health_score"]])
            writer.writerow([])
            writer.writerow(["Fecha", "Tipo", "Categoría", "Descripción", "Monto", "Notas"])
            for tx in tx_data.get("transactions", []):
                writer.writerow(
                    [
                        tx["date"],
                        "Ingreso" if tx["type"] == "income" else "Gasto",
                        tx["category"],
                        tx["description"],
                        f"{tx['amount']:.2f}",
                        tx.get("notes", ""),
                    ]
                )
            self.send_csv(f"centavo-reporte-{month}.csv", buf.getvalue())
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path != "/reports/generate":
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        auth = self.require_user()
        if not auth:
            return
        user, auth_header = auth
        user_id = int(user["id"])

        data = self.read_json() or {}
        month = str(data.get("month", current_month_str())).strip() or current_month_str()
        report = build_monthly_report(auth_header, month)
        snapshot_id = save_report_snapshot(user_id, report)
        self.send_json(201, {"snapshot_id": snapshot_id, "report": report})


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), ReportsHandler)
    print(f"[reports-service] Escuchando en http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[reports-service] Detenido.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
