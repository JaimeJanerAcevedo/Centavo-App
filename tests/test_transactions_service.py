"""Unit and HTTP tests for transactions-service base structure (create, list, categorize, summary)."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TRANSACTIONS_SERVICE_DIR = ROOT / "transactions-service"
if str(TRANSACTIONS_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(TRANSACTIONS_SERVICE_DIR))

from transactions.categorizer import auto_categorize, normalize_text
from transactions.config import TransactionsConfig
from transactions.logging_utils import safe_log, sanitize_log_message


def _load_transactions_app() -> Any:
    spec = importlib.util.spec_from_file_location(
        "transactions_service_app", TRANSACTIONS_SERVICE_DIR / "app.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


transactions_app = _load_transactions_app()
build_transactions_service = transactions_app.build_transactions_service
create_server = transactions_app.create_server


class FakeAuthClient:
    """Cliente de autenticación determinista para pruebas aisladas."""

    def __init__(self, tokens_to_users: dict[str, dict[str, Any]]) -> None:
        self._tokens = tokens_to_users

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None:
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        token = auth_header[7:].strip()
        return self._tokens.get(token)


class FakeBudgetsClient:
    """Cliente de presupuestos que registra evaluaciones disparadas por gastos."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def evaluate_budget(
        self, auth_header: str, month: str, category: str
    ) -> dict[str, Any] | None:
        self.calls.append((auth_header, month, category))
        return {"evaluated": True, "month": month, "category": category}


def http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    headers: dict[str, str] = {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8")
        return err.code, json.loads(body) if body else {}


class TransactionsServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_tx_unit_")
        data_dir = Path(self.tmp_dir.name)
        self.config = TransactionsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            budgets_service_url="http://127.0.0.1:8003",
            data_dir=data_dir,
            db_path=data_dir / "transactions.db",
        )
        self.auth_client = FakeAuthClient(
            {
                "token-user-1": {"id": 1, "name": "Ana", "email": "ana@centavo.app"},
                "token-user-2": {"id": 2, "name": "Luis", "email": "luis@centavo.app"},
            }
        )
        self.budgets_client = FakeBudgetsClient()
        self.service = build_transactions_service(
            self.config,
            auth_client=self.auth_client,
            budgets_client=self.budgets_client,
        )
        self.service.initialize()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_auto_categorize_normalizes_accents_and_prefers_longest_match(self) -> None:
        self.assertEqual(normalize_text("  Café   Rápido  "), "cafe rapido")

        # "uber eats" (Alimentación) debe ganar sobre "uber" (Transporte)
        cat, kw = auto_categorize("Pedido en Uber Eats", "expense")
        self.assertEqual(cat, "Alimentación")
        self.assertEqual(kw, "uber eats")

        cat_transport, kw_transport = auto_categorize("Uber al centro", "expense")
        self.assertEqual(cat_transport, "Transporte")
        self.assertEqual(kw_transport, "uber")

        cat_income, kw_income = auto_categorize("Pago de Nómina empresa", "income")
        self.assertEqual(cat_income, "Salario")
        self.assertEqual(kw_income, "nomina")

        cat_default, kw_default = auto_categorize("Movimiento sin coincidencia", "expense")
        self.assertEqual(cat_default, "Otros")
        self.assertIsNone(kw_default)

    def test_create_and_list_transactions_with_minimal_payload_and_auto_categorize(self) -> None:
        header = "Bearer token-user-1"

        # Crear gasto con los campos mínimos (monto, categoría, fecha)
        created = self.service.create_transaction(
            header,
            {"amount": 45.5, "category": "Alimentación", "date": "2026-12-02"},
        )
        self.assertEqual(created.status, 201)
        tx1 = created.payload["transaction"]
        self.assertEqual(tx1["amount"], 45.5)
        self.assertEqual(tx1["category"], "Alimentación")
        self.assertEqual(tx1["date"], "2026-12-02")
        self.assertEqual(tx1["type"], "expense")
        self.assertFalse(tx1["auto_categorized"])
        self.assertEqual(len(self.budgets_client.calls), 1)
        self.assertEqual(self.budgets_client.calls[0], (header, "2026-12", "Alimentación"))

        # Crear gasto con auto-categorización
        auto_tx = self.service.create_transaction(
            header,
            {
                "amount": 18.0,
                "description": "Uber al aeropuerto",
                "category": "auto",
                "date": "2026-12-03",
            },
        )
        self.assertEqual(auto_tx.status, 201)
        self.assertEqual(auto_tx.payload["transaction"]["category"], "Transporte")
        self.assertTrue(auto_tx.payload["transaction"]["auto_categorized"])

        # Crear ingreso (no debe disparar evaluación de presupuestos)
        income_tx = self.service.create_transaction(
            header,
            {
                "type": "income",
                "amount": 1200.0,
                "description": "Salario diciembre",
                "category": "auto",
                "date": "2026-12-01",
            },
        )
        self.assertEqual(income_tx.status, 201)
        self.assertEqual(income_tx.payload["transaction"]["category"], "Salario")
        self.assertIsNone(income_tx.payload["budget_check"])
        self.assertEqual(len(self.budgets_client.calls), 2)

        # Listar todas las transacciones del mes
        listed = self.service.list_transactions(header, month="2026-12")
        self.assertEqual(listed.status, 200)
        self.assertEqual(len(listed.payload["transactions"]), 3)
        self.assertEqual(listed.payload["totals"]["income"], 1200.0)
        self.assertEqual(listed.payload["totals"]["expense"], 63.5)
        self.assertEqual(listed.payload["totals"]["balance"], 1136.5)

        # Filtrar por categoría y fecha
        filtered = self.service.list_transactions(header, category="Alimentación", date="2026-12-02")
        self.assertEqual(filtered.status, 200)
        self.assertEqual(len(filtered.payload["transactions"]), 1)
        self.assertEqual(filtered.payload["transactions"][0]["id"], tx1["id"])

    def test_validation_and_user_isolation(self) -> None:
        header_u1 = "Bearer token-user-1"
        header_u2 = "Bearer token-user-2"

        # Sin autenticación
        unauth = self.service.list_transactions(None)
        self.assertEqual(unauth.status, 401)

        # Validaciones de entrada
        bad_amount = self.service.create_transaction(
            header_u1, {"amount": -10, "category": "Otros", "date": "2026-12-02"}
        )
        self.assertEqual(bad_amount.status, 400)

        bool_amount = self.service.create_transaction(
            header_u1, {"amount": True, "category": "Otros", "date": "2026-12-02"}
        )
        self.assertEqual(bool_amount.status, 400)

        bad_date = self.service.create_transaction(
            header_u1, {"amount": 10, "category": "Otros", "date": "2026-02-30"}
        )
        self.assertEqual(bad_date.status, 400)

        missing_cat_and_desc = self.service.create_transaction(
            header_u1, {"amount": 25.0, "date": "2026-12-02"}
        )
        self.assertEqual(missing_cat_and_desc.status, 400)

        # Usuario 1 crea transacción; Usuario 2 no debe verla ni eliminarla
        created = self.service.create_transaction(
            header_u1, {"amount": 99.0, "category": "Compras", "date": "2026-12-02"}
        )
        tx_id = created.payload["transaction"]["id"]

        u2_list = self.service.list_transactions(header_u2)
        self.assertEqual(u2_list.status, 200)
        self.assertEqual(u2_list.payload["transactions"], [])

        u2_get = self.service.get_transaction(header_u2, tx_id)
        self.assertEqual(u2_get.status, 404)

        u2_del = self.service.delete_transaction(header_u2, tx_id)
        self.assertEqual(u2_del.status, 404)

    def test_logging_never_exposes_tokens(self) -> None:
        fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOjF9.signatureValue123"
        raw_msg = f"GET /transactions Authorization: Bearer {fake_jwt} token={fake_jwt}"
        sanitized = sanitize_log_message(raw_msg)
        self.assertNotIn(fake_jwt, sanitized)
        self.assertIn("[REDACTED_TOKEN]", sanitized)

        buf = io.StringIO()
        safe_log(raw_msg, stream=buf)
        output = buf.getvalue()
        self.assertIn("[transactions-service]", output)
        self.assertNotIn(fake_jwt, output)


class TransactionsServiceHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_tx_http_")
        data_dir = Path(self.tmp_dir.name)
        config = TransactionsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            budgets_service_url="http://127.0.0.1:8003",
            data_dir=data_dir,
            db_path=data_dir / "transactions.db",
        )
        self.auth_client = FakeAuthClient(
            {"valid-token": {"id": 7, "name": "Carlos", "email": "carlos@centavo.app"}}
        )
        self.budgets_client = FakeBudgetsClient()
        self.server, _ = create_server(
            config,
            auth_client=self.auth_client,
            budgets_client=self.budgets_client,
        )
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp_dir.cleanup()

    def test_http_endpoints_create_list_summary_update_and_delete(self) -> None:
        # Health & categories (públicos)
        status, health = http_json("GET", f"{self.base_url}/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["service"], "transactions-service")

        status, cats = http_json("GET", f"{self.base_url}/transactions/categories")
        self.assertEqual(status, 200)
        self.assertIn("Alimentación", cats["expense"])
        self.assertIn("Salario", cats["income"])

        # Previsualización de categorización
        status, preview = http_json(
            "POST",
            f"{self.base_url}/transactions/categorize",
            {"description": "Suscripción Netflix mensual", "type": "expense"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(preview["category"], "Entretenimiento")

        # Rechaza sin token
        status, _ = http_json(
            "POST",
            f"{self.base_url}/transactions",
            {"amount": 35.0, "category": "Alimentación", "date": "2026-12-02"},
        )
        self.assertEqual(status, 401)

        # Crear gasto (monto, categoría, fecha)
        status, created = http_json(
            "POST",
            f"{self.base_url}/transactions",
            {"amount": 35.0, "category": "Alimentación", "date": "2026-12-02"},
            token="valid-token",
        )
        self.assertEqual(status, 201)
        tx_id = created["transaction"]["id"]
        self.assertEqual(created["transaction"]["amount"], 35.0)
        self.assertEqual(created["transaction"]["category"], "Alimentación")
        self.assertEqual(created["transaction"]["date"], "2026-12-02")

        # Listar transacciones
        status, listed = http_json(
            "GET", f"{self.base_url}/transactions?month=2026-12", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["transactions"]), 1)
        self.assertEqual(listed["totals"]["expense"], 35.0)

        # Consultar por ID
        status, single = http_json(
            "GET", f"{self.base_url}/transactions/{tx_id}", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(single["transaction"]["id"], tx_id)

        # Resumen mensual
        status, summary = http_json(
            "GET", f"{self.base_url}/transactions/summary?month=2026-12", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(summary["total_expense"], 35.0)
        self.assertEqual(summary["by_category"][0]["category"], "Alimentación")

        # Actualizar transacción
        status, updated = http_json(
            "PUT",
            f"{self.base_url}/transactions/{tx_id}",
            {"amount": 50.0, "category": "Transporte", "date": "2026-12-03"},
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["transaction"]["amount"], 50.0)
        self.assertEqual(updated["transaction"]["category"], "Transporte")

        # Eliminar transacción
        status, deleted = http_json(
            "DELETE", f"{self.base_url}/transactions/{tx_id}", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

        status, empty = http_json(
            "GET", f"{self.base_url}/transactions?month=2026-12", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(empty["transactions"], [])


if __name__ == "__main__":
    unittest.main()
