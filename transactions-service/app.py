"""Centavo - transactions-service (Port 8002).

Microservicio independiente de registro y categorización de gastos e ingresos:
- CRUD completo de transacciones (gastos e ingresos) con filtros por mes, categoría, tipo y búsqueda.
- Motor de categorización automática basado en palabras clave en español e inglés.
- Resúmenes agregados por categoría y evolución diaria.
- Dispara evaluación de presupuestos en budgets-service al registrar o modificar gastos.
- Valida identidad consultando a auth-service.
- Persistencia aislada en SQLite (transactions-service/data/transactions.db).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("PORT", "8002"))
HOST = os.environ.get("HOST", "0.0.0.0")
AUTH_SERVICE_URL = os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
BUDGETS_SERVICE_URL = os.environ.get("BUDGETS_SERVICE_URL", "http://127.0.0.1:8003").rstrip("/")

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "transactions.db"

EXPENSE_CATEGORIES = [
    "Alimentación",
    "Transporte",
    "Vivienda",
    "Servicios",
    "Entretenimiento",
    "Salud",
    "Compras",
    "Educación",
    "Otros",
]

INCOME_CATEGORIES = [
    "Salario",
    "Freelance",
    "Inversiones",
    "Otros Ingresos",
]

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Alimentación": [
        "supermercado", "super", "mercado", "restaurante", "cafe", "cafeteria", "starbucks",
        "pizza", "hamburguesa", "sushi", "panaderia", "almuerzo", "cena", "desayuno",
        "comida", "rappi", "uber eats", "pedidosya", "didi food", "grocery", "carne",
        "frutas", "verduras", "tacos", "helado", "bar", "cerveza", "bakery",
    ],
    "Transporte": [
        "uber", "didi", "cabify", "taxi", "gasolina", "combustible", "nafta", "metro",
        "autobus", "bus", "tren", "boleto", "peaje", "estacionamiento", "parking",
        "vuelo", "avion", "aerolinea", "mecanico", "llantas", "bici", "transporte",
    ],
    "Vivienda": [
        "alquiler", "renta", "hipoteca", "arriendo", "condominio", "expensas",
        "mantenimiento hogar", "muebles", "ferreteria", "hogar", "casa", "departamento",
    ],
    "Servicios": [
        "luz", "electricidad", "agua", "gas", "internet", "wifi", "fibra", "telefono",
        "celular", "movil", "plan", "recarga", "seguro", "banco", "comision", "impuesto",
    ],
    "Entretenimiento": [
        "netflix", "spotify", "disney", "hbo", "max", "prime video", "youtube", "cine",
        "teatro", "concierto", "juego", "steam", "playstation", "xbox", "nintendo",
        "suscripcion", "evento", "fiesta", "viaje", "hotel", "airbnb",
    ],
    "Salud": [
        "farmacia", "medicina", "medicamento", "medico", "doctor", "clinica", "hospital",
        "dentista", "odontologo", "optica", "lentes", "gimnasio", "gym", "terapia",
        "psicologo", "laboratorio", "analisis", "salud",
    ],
    "Compras": [
        "amazon", "mercadolibre", "ropa", "zapatos", "tenis", "zapatillas", "camisa",
        "pantalon", "tienda", "mall", "centro comercial", "electronica", "celular nuevo",
        "regalo", "perfume", "cosmeticos", "shein", "zara",
    ],
    "Educación": [
        "curso", "udemy", "coursera", "platzi", "libro", "libros", "universidad",
        "colegio", "matricula", "taller", "certificacion", "idioma", "ingles", "clase",
    ],
}

INCOME_KEYWORDS: dict[str, list[str]] = {
    "Salario": ["salario", "sueldo", "nomina", "quincena", "pago mensual", "aguinaldo", "bono"],
    "Freelance": ["freelance", "cliente", "proyecto", "consultoria", "factura", "honorarios"],
    "Inversiones": ["dividendo", "interes", "rendimiento", "acciones", "cripto", "plazo fijo", "etf"],
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def current_month_str() -> str:
    return datetime.now().strftime("%Y-%m")


def current_date_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text.lower())
    without_accents = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", without_accents).strip()


def auto_categorize(description: str, tx_type: str = "expense") -> tuple[str, str | None]:
    norm = normalize_text(description)
    mapping = INCOME_KEYWORDS if tx_type == "income" else CATEGORY_KEYWORDS
    default_cat = "Otros Ingresos" if tx_type == "income" else "Otros"

    # Prefer longer keyword matches first (e.g. "uber eats" before "uber")
    candidates: list[tuple[int, str, str]] = []
    for category, keywords in mapping.items():
        for kw in keywords:
            if kw in norm:
                candidates.append((len(kw), category, kw))

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        _, best_category, matched_kw = candidates[0]
        return best_category, matched_kw

    return default_cat, None


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL CHECK(type IN ('expense', 'income')),
                amount REAL NOT NULL CHECK(amount > 0),
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                auto_categorized INTEGER NOT NULL DEFAULT 0,
                date TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions(user_id, date)"
        )
        conn.commit()


def serialize_tx(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "type": row["type"],
        "amount": round(float(row["amount"]), 2),
        "description": row["description"],
        "category": row["category"],
        "auto_categorized": bool(row["auto_categorized"]),
        "date": row["date"],
        "notes": row["notes"],
        "created_at": row["created_at"],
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


def notify_budgets_service(auth_header: str, month: str, category: str) -> dict[str, Any] | None:
    payload = json.dumps({"month": month, "category": category}).encode("utf-8")
    req = urllib.request.Request(
        f"{BUDGETS_SERVICE_URL}/budgets/evaluate",
        data=payload,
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
        return {"skipped": True, "reason": str(exc)}


class TransactionsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[transactions-service] {self.address_string()} - {format % args}")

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
            self.send_json(401, {"error": "No autorizado. Inicia sesión en auth-service."})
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
            self.send_json(200, {"status": "ok", "service": "transactions-service", "port": PORT})
            return

        if path == "/transactions/categories":
            self.send_json(
                200,
                {
                    "expense": EXPENSE_CATEGORIES,
                    "income": INCOME_CATEGORIES,
                },
            )
            return

        auth = self.require_user()
        if not auth:
            return
        user, _ = auth
        user_id = int(user["id"])

        if path == "/transactions/summary":
            month = (qs.get("month", [current_month_str()])[0] or current_month_str()).strip()
            with get_conn() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM transactions
                    WHERE user_id = ? AND substr(date, 1, 7) = ?
                    ORDER BY date ASC, id ASC
                    """,
                    (user_id, month),
                ).fetchall()

            total_income = 0.0
            total_expense = 0.0
            cat_totals: dict[str, dict[str, Any]] = {}
            daily_map: dict[str, dict[str, float]] = {}

            for r in rows:
                amt = float(r["amount"])
                day = r["date"]
                if day not in daily_map:
                    daily_map[day] = {"date": day, "expense": 0.0, "income": 0.0}
                if r["type"] == "income":
                    total_income += amt
                    daily_map[day]["income"] = round(daily_map[day]["income"] + amt, 2)
                else:
                    total_expense += amt
                    daily_map[day]["expense"] = round(daily_map[day]["expense"] + amt, 2)
                    cat = r["category"]
                    if cat not in cat_totals:
                        cat_totals[cat] = {"category": cat, "total": 0.0, "count": 0}
                    cat_totals[cat]["total"] += amt
                    cat_totals[cat]["count"] += 1

            by_category = []
            for item in sorted(cat_totals.values(), key=lambda x: x["total"], reverse=True):
                pct = (item["total"] / total_expense * 100.0) if total_expense > 0 else 0.0
                by_category.append(
                    {
                        "category": item["category"],
                        "total": round(item["total"], 2),
                        "count": item["count"],
                        "percentage": round(pct, 1),
                    }
                )

            daily = [daily_map[k] for k in sorted(daily_map.keys())]

            self.send_json(
                200,
                {
                    "month": month,
                    "total_income": round(total_income, 2),
                    "total_expense": round(total_expense, 2),
                    "balance": round(total_income - total_expense, 2),
                    "transaction_count": len(rows),
                    "by_category": by_category,
                    "daily": daily,
                },
            )
            return

        if path == "/transactions":
            month = qs.get("month", [None])[0]
            category = qs.get("category", [None])[0]
            tx_type = qs.get("type", [None])[0]
            search = qs.get("search", [None])[0]

            clauses = ["user_id = ?"]
            params: list[Any] = [user_id]

            if month:
                clauses.append("substr(date, 1, 7) = ?")
                params.append(month.strip())
            if category and category != "ALL":
                clauses.append("category = ?")
                params.append(category.strip())
            if tx_type in ("expense", "income"):
                clauses.append("type = ?")
                params.append(tx_type)
            if search:
                clauses.append("(LOWER(description) LIKE ? OR LOWER(notes) LIKE ? OR LOWER(category) LIKE ?)")
                pattern = f"%{search.strip().lower()}%"
                params.extend([pattern, pattern, pattern])

            where_sql = " AND ".join(clauses)
            with get_conn() as conn:
                rows = conn.execute(
                    f"SELECT * FROM transactions WHERE {where_sql} ORDER BY date DESC, id DESC",
                    params,
                ).fetchall()

            txs = [serialize_tx(r) for r in rows]
            income = sum(t["amount"] for t in txs if t["type"] == "income")
            expense = sum(t["amount"] for t in txs if t["type"] == "expense")
            self.send_json(
                200,
                {
                    "transactions": txs,
                    "totals": {
                        "income": round(income, 2),
                        "expense": round(expense, 2),
                        "balance": round(income - expense, 2),
                    },
                },
            )
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        if path == "/transactions/categorize":
            description = str(data.get("description", "")).strip()
            tx_type = str(data.get("type", "expense")).strip().lower()
            if tx_type not in ("expense", "income"):
                tx_type = "expense"
            category, matched = auto_categorize(description, tx_type)
            self.send_json(200, {"category": category, "matched_keyword": matched})
            return

        if path == "/transactions":
            auth = self.require_user()
            if not auth:
                return
            user, auth_header = auth
            user_id = int(user["id"])

            tx_type = str(data.get("type", "expense")).strip().lower()
            if tx_type not in ("expense", "income"):
                self.send_json(400, {"error": "type debe ser 'expense' o 'income'"})
                return

            try:
                amount = float(data.get("amount", 0))
            except (TypeError, ValueError):
                amount = 0.0
            if amount <= 0:
                self.send_json(400, {"error": "El monto debe ser mayor a 0"})
                return

            description = str(data.get("description", "")).strip()
            if not description:
                self.send_json(400, {"error": "La descripción es obligatoria"})
                return

            raw_category = str(data.get("category", "")).strip()
            auto_flag = 0
            if not raw_category or raw_category.lower() == "auto":
                category, _ = auto_categorize(description, tx_type)
                auto_flag = 1
            else:
                category = raw_category

            date_str = str(data.get("date", "")).strip() or current_date_str()
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
                self.send_json(400, {"error": "La fecha debe tener formato YYYY-MM-DD"})
                return

            notes = str(data.get("notes", "")).strip()
            created_at = utc_now_iso()

            with get_conn() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO transactions
                        (user_id, type, amount, description, category, auto_categorized, date, notes, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, tx_type, round(amount, 2), description, category, auto_flag, date_str, notes, created_at),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM transactions WHERE id = ?", (cur.lastrowid,)).fetchone()

            tx = serialize_tx(row)
            budget_check = None
            if tx_type == "expense":
                budget_check = notify_budgets_service(auth_header, date_str[:7], category)

            self.send_json(201, {"transaction": tx, "budget_check": budget_check})
            return

        self.send_json(404, {"error": "Ruta no encontrada"})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = re.match(r"^/transactions/(\d+)$", path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        auth = self.require_user()
        if not auth:
            return
        user, auth_header = auth
        user_id = int(user["id"])
        tx_id = int(match.group(1))

        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "JSON inválido"})
            return

        with get_conn() as conn:
            existing = conn.execute(
                "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user_id)
            ).fetchone()
            if not existing:
                self.send_json(404, {"error": "Transacción no encontrada"})
                return

            tx_type = str(data.get("type", existing["type"])).strip().lower()
            if tx_type not in ("expense", "income"):
                tx_type = existing["type"]

            try:
                amount = float(data.get("amount", existing["amount"]))
            except (TypeError, ValueError):
                amount = float(existing["amount"])
            if amount <= 0:
                self.send_json(400, {"error": "El monto debe ser mayor a 0"})
                return

            description = str(data.get("description", existing["description"])).strip() or existing["description"]
            raw_category = str(data.get("category", existing["category"])).strip()
            auto_flag = existing["auto_categorized"]
            if raw_category.lower() == "auto" or not raw_category:
                category, _ = auto_categorize(description, tx_type)
                auto_flag = 1
            else:
                category = raw_category
                if raw_category != existing["category"]:
                    auto_flag = 0

            date_str = str(data.get("date", existing["date"])).strip()
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
                self.send_json(400, {"error": "La fecha debe tener formato YYYY-MM-DD"})
                return

            notes = str(data.get("notes", existing["notes"])).strip()

            conn.execute(
                """
                UPDATE transactions
                SET type = ?, amount = ?, description = ?, category = ?,
                    auto_categorized = ?, date = ?, notes = ?
                WHERE id = ? AND user_id = ?
                """,
                (tx_type, round(amount, 2), description, category, auto_flag, date_str, notes, tx_id, user_id),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()

        tx = serialize_tx(updated)
        budget_check = None
        if tx["type"] == "expense":
            budget_check = notify_budgets_service(auth_header, tx["date"][:7], tx["category"])

        self.send_json(200, {"transaction": tx, "budget_check": budget_check})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        match = re.match(r"^/transactions/(\d+)$", path)
        if not match:
            self.send_json(404, {"error": "Ruta no encontrada"})
            return

        auth = self.require_user()
        if not auth:
            return
        user, _ = auth
        user_id = int(user["id"])
        tx_id = int(match.group(1))

        with get_conn() as conn:
            cur = conn.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user_id))
            conn.commit()
            if cur.rowcount == 0:
                self.send_json(404, {"error": "Transacción no encontrada"})
                return

        self.send_json(200, {"deleted": True, "id": tx_id})


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), TransactionsHandler)
    print(f"[transactions-service] Escuchando en http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[transactions-service] Detenido.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
