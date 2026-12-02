"""Unit and HTTP tests for budgets-service base structure (create, query, evaluate, update, delete)."""

from __future__ import annotations

import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BUDGETS_SERVICE_DIR = ROOT / "budgets-service"
if str(BUDGETS_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(BUDGETS_SERVICE_DIR))

from budgets.config import BudgetsConfig
from budgets.logging_utils import safe_log, sanitize_log_message


def _load_budgets_app() -> Any:
    spec = importlib.util.spec_from_file_location(
        "budgets_service_app", BUDGETS_SERVICE_DIR / "app.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


budgets_app = _load_budgets_app()
build_budgets_service = budgets_app.build_budgets_service
create_server = budgets_app.create_server


class FakeAuthClient:
    """Cliente de autenticación determinista para pruebas aisladas."""

    def __init__(self, tokens_to_users: dict[str, dict[str, Any]]) -> None:
        self._tokens = tokens_to_users

    def verify_user(self, auth_header: str | None) -> dict[str, Any] | None:
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        token = auth_header[7:].strip()
        return self._tokens.get(token)


class FakeTransactionsClient:
    """Cliente de transacciones determinista que devuelve gastos acumulados por mes."""

    def __init__(self, summaries_by_month: dict[str, dict[str, Any]] | None = None) -> None:
        self.summaries = summaries_by_month or {}
        self.calls: list[tuple[str, str]] = []

    def fetch_spending_summary(self, auth_header: str, month: str) -> dict[str, Any]:
        self.calls.append((auth_header, month))
        return self.summaries.get(month, {"total_expense": 0.0, "by_category": []})


class FakeNotificationsClient:
    """Cliente de notificaciones que registra alertas emitidas por budgets-service."""

    def __init__(self) -> None:
        self.alerts: list[tuple[str, dict[str, Any]]] = []

    def send_alert(self, auth_header: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        self.alerts.append((auth_header, payload))
        return {"received": True, "severity": payload.get("severity")}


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


class BudgetsServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_budgets_unit_")
        data_dir = Path(self.tmp_dir.name)
        self.config = BudgetsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            transactions_service_url="http://127.0.0.1:8002",
            notifications_service_url="http://127.0.0.1:8004",
            data_dir=data_dir,
            db_path=data_dir / "budgets.db",
        )
        self.auth_client = FakeAuthClient(
            {
                "token-user-1": {"id": 1, "name": "Ana", "email": "ana@centavo.app"},
                "token-user-2": {"id": 2, "name": "Luis", "email": "luis@centavo.app"},
            }
        )
        self.transactions_client = FakeTransactionsClient(
            {
                "2026-12": {
                    "total_expense": 310.0,
                    "by_category": [
                        {"category": "Alimentación", "total": 170.0, "count": 3},
                        {"category": "Transporte", "total": 140.0, "count": 2},
                    ],
                }
            }
        )
        self.notifications_client = FakeNotificationsClient()
        self.service = build_budgets_service(
            self.config,
            auth_client=self.auth_client,
            transactions_client=self.transactions_client,
            notifications_client=self.notifications_client,
        )
        self.service.initialize()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_create_query_and_upsert_budgets_with_period_and_enrichment(self) -> None:
        header = "Bearer token-user-1"

        # Crear presupuesto con categoría, monto límite y periodo explícito (monthly)
        created = self.service.create_budget(
            header,
            {
                "category": "Alimentación",
                "limit_amount": 200.0,
                "month": "2026-12",
                "period": "monthly",
            },
        )
        self.assertEqual(created.status, 201)
        b1 = created.payload["budget"]
        self.assertEqual(b1["category"], "Alimentación")
        self.assertEqual(b1["limit_amount"], 200.0)
        self.assertEqual(b1["month"], "2026-12")
        self.assertEqual(b1["period"], "monthly")
        self.assertEqual(b1["spent"], 170.0)
        self.assertEqual(b1["remaining"], 30.0)
        self.assertEqual(b1["percentage"], 85.0)
        self.assertEqual(b1["status"], "warning")
        self.assertEqual(len(self.notifications_client.alerts), 1)
        self.assertEqual(self.notifications_client.alerts[0][1]["severity"], "warning")

        # Crear presupuesto pasando `period="2026-12"` como alias de mes
        created_transport = self.service.create_budget(
            header,
            {
                "category": "Transporte",
                "limit_amount": 100.0,
                "period": "2026-12",
            },
        )
        self.assertEqual(created_transport.status, 201)
        b2 = created_transport.payload["budget"]
        self.assertEqual(b2["month"], "2026-12")
        self.assertEqual(b2["period"], "monthly")
        self.assertEqual(b2["status"], "exceeded")
        self.assertEqual(b2["remaining"], -40.0)

        # Upsert sobre la misma categoría y mes actualiza el monto y periodo
        upserted = self.service.create_budget(
            header,
            {
                "category": "Transporte",
                "limit_amount": 250.0,
                "month": "2026-12",
                "period": "weekly",
            },
        )
        self.assertEqual(upserted.status, 201)
        self.assertEqual(upserted.payload["budget"]["id"], b2["id"])
        self.assertEqual(upserted.payload["budget"]["limit_amount"], 250.0)
        self.assertEqual(upserted.payload["budget"]["period"], "weekly")
        self.assertEqual(upserted.payload["budget"]["status"], "ok")

        # Consultar presupuestos del mes y validar resumen
        listed = self.service.list_budgets(header, month="2026-12")
        self.assertEqual(listed.status, 200)
        self.assertEqual(len(listed.payload["budgets"]), 2)
        self.assertEqual(listed.payload["summary"]["total_budgeted"], 450.0)
        self.assertEqual(listed.payload["summary"]["total_spent"], 310.0)
        self.assertEqual(listed.payload["summary"]["warning_count"], 1)
        self.assertEqual(listed.payload["summary"]["exceeded_count"], 0)

        # Filtrar por categoría y periodo
        filtered = self.service.list_budgets(header, month="2026-12", period="weekly")
        self.assertEqual(filtered.status, 200)
        self.assertEqual(len(filtered.payload["budgets"]), 1)
        self.assertEqual(filtered.payload["budgets"][0]["category"], "Transporte")

    def test_validation_and_user_isolation(self) -> None:
        header_u1 = "Bearer token-user-1"
        header_u2 = "Bearer token-user-2"

        # Sin autenticación
        unauth = self.service.list_budgets(None)
        self.assertEqual(unauth.status, 401)

        # Validaciones de entrada
        self.assertEqual(
            self.service.create_budget(header_u1, {"limit_amount": 100, "month": "2026-12"}).status,
            400,
        )
        self.assertEqual(
            self.service.create_budget(
                header_u1, {"category": "Otros", "limit_amount": -50, "month": "2026-12"}
            ).status,
            400,
        )
        self.assertEqual(
            self.service.create_budget(
                header_u1, {"category": "Otros", "limit_amount": True, "month": "2026-12"}
            ).status,
            400,
        )
        self.assertEqual(
            self.service.create_budget(
                header_u1, {"category": "Otros", "limit_amount": 100, "month": "2026-13"}
            ).status,
            400,
        )
        self.assertEqual(
            self.service.create_budget(
                header_u1,
                {"category": "Otros", "limit_amount": 100, "month": "2026-12", "period": "daily"},
            ).status,
            400,
        )
        self.assertEqual(
            self.service.create_budget(
                header_u1,
                {
                    "category": "Otros",
                    "limit_amount": 100,
                    "month": "2026-12",
                    "alert_threshold": 1.5,
                },
            ).status,
            400,
        )

        # Usuario 1 crea presupuesto; Usuario 2 no debe verlo ni modificarlo
        created = self.service.create_budget(
            header_u1, {"category": "Salud", "limit_amount": 300.0, "month": "2026-12"}
        )
        budget_id = created.payload["budget"]["id"]

        u2_list = self.service.list_budgets(header_u2, month="2026-12")
        self.assertEqual(u2_list.status, 200)
        self.assertEqual(u2_list.payload["budgets"], [])

        self.assertEqual(self.service.get_budget(header_u2, budget_id).status, 404)
        self.assertEqual(
            self.service.update_budget(header_u2, budget_id, {"limit_amount": 500.0}).status, 404
        )
        self.assertEqual(self.service.delete_budget(header_u2, budget_id).status, 404)

    def test_legacy_db_migration_adds_period_column(self) -> None:
        with tempfile.TemporaryDirectory(prefix="centavo_budgets_legacy_") as legacy_dir:
            db_path = Path(legacy_dir) / "budgets.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE budgets (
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
            conn.close()

            cfg = BudgetsConfig(
                host="127.0.0.1",
                port=0,
                auth_service_url="http://127.0.0.1:8001",
                transactions_service_url="http://127.0.0.1:8002",
                notifications_service_url="http://127.0.0.1:8004",
                data_dir=Path(legacy_dir),
                db_path=db_path,
            )
            svc = build_budgets_service(
                cfg,
                auth_client=self.auth_client,
                transactions_client=self.transactions_client,
                notifications_client=self.notifications_client,
            )
            svc.initialize()
            res = svc.create_budget(
                "Bearer token-user-1",
                {"category": "Compras", "limit_amount": 150.0, "month": "2026-12"},
            )
            self.assertEqual(res.status, 201)
            self.assertEqual(res.payload["budget"]["period"], "monthly")

    def test_logging_never_exposes_tokens(self) -> None:
        fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOjF9.signatureValue123"
        raw_msg = f"GET /budgets Authorization: Bearer {fake_jwt} token={fake_jwt}"
        sanitized = sanitize_log_message(raw_msg)
        self.assertNotIn(fake_jwt, sanitized)
        self.assertIn("[REDACTED_TOKEN]", sanitized)

        buf = io.StringIO()
        safe_log(raw_msg, stream=buf)
        output = buf.getvalue()
        self.assertIn("[budgets-service]", output)
        self.assertNotIn(fake_jwt, output)


class BudgetsServiceHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_budgets_http_")
        data_dir = Path(self.tmp_dir.name)
        config = BudgetsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            transactions_service_url="http://127.0.0.1:8002",
            notifications_service_url="http://127.0.0.1:8004",
            data_dir=data_dir,
            db_path=data_dir / "budgets.db",
        )
        self.auth_client = FakeAuthClient(
            {"valid-token": {"id": 7, "name": "Carlos", "email": "carlos@centavo.app"}}
        )
        self.transactions_client = FakeTransactionsClient(
            {
                "2026-12": {
                    "total_expense": 180.0,
                    "by_category": [{"category": "Alimentación", "total": 180.0, "count": 4}],
                }
            }
        )
        self.notifications_client = FakeNotificationsClient()
        self.server, _ = create_server(
            config,
            auth_client=self.auth_client,
            transactions_client=self.transactions_client,
            notifications_client=self.notifications_client,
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

    def test_http_endpoints_create_query_evaluate_update_and_delete(self) -> None:
        # Health (público)
        status, health = http_json("GET", f"{self.base_url}/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["service"], "budgets-service")

        # Rechaza sin token
        status, _ = http_json(
            "POST",
            f"{self.base_url}/budgets",
            {"category": "Alimentación", "limit_amount": 200.0, "period": "monthly"},
        )
        self.assertEqual(status, 401)

        # Crear presupuesto (categoría, monto límite, periodo)
        status, created = http_json(
            "POST",
            f"{self.base_url}/budgets",
            {
                "category": "Alimentación",
                "limit_amount": 200.0,
                "month": "2026-12",
                "period": "monthly",
            },
            token="valid-token",
        )
        self.assertEqual(status, 201)
        budget_id = created["budget"]["id"]
        self.assertEqual(created["budget"]["category"], "Alimentación")
        self.assertEqual(created["budget"]["limit_amount"], 200.0)
        self.assertEqual(created["budget"]["period"], "monthly")
        self.assertEqual(created["budget"]["status"], "warning")

        # Consultar presupuestos
        status, listed = http_json(
            "GET", f"{self.base_url}/budgets?month=2026-12", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["budgets"]), 1)
        self.assertEqual(listed["summary"]["total_budgeted"], 200.0)
        self.assertEqual(listed["summary"]["total_spent"], 180.0)

        # Consultar presupuesto por ID
        status, single = http_json(
            "GET", f"{self.base_url}/budgets/{budget_id}", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(single["budget"]["id"], budget_id)

        # Evaluar presupuestos explícitamente
        status, evaluated = http_json(
            "POST",
            f"{self.base_url}/budgets/evaluate",
            {"month": "2026-12", "category": "Alimentación"},
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(evaluated["evaluated"]), 1)
        self.assertEqual(len(evaluated["alerts_triggered"]), 1)

        # Actualizar presupuesto
        status, updated = http_json(
            "PUT",
            f"{self.base_url}/budgets/{budget_id}",
            {"limit_amount": 300.0, "period": "yearly"},
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["budget"]["limit_amount"], 300.0)
        self.assertEqual(updated["budget"]["period"], "yearly")
        self.assertEqual(updated["budget"]["status"], "ok")

        # Eliminar presupuesto
        status, deleted = http_json(
            "DELETE", f"{self.base_url}/budgets/{budget_id}", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

        status, empty = http_json(
            "GET", f"{self.base_url}/budgets?month=2026-12", token="valid-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(empty["budgets"], [])


if __name__ == "__main__":
    unittest.main()
