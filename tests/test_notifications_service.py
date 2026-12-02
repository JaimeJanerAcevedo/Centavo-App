"""Unit and HTTP tests for notifications-service (transaction event evaluation, alerts, preferences)."""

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
NOTIFICATIONS_SERVICE_DIR = ROOT / "notifications-service"
if str(NOTIFICATIONS_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(NOTIFICATIONS_SERVICE_DIR))

from notifications.config import NotificationsConfig
from notifications.logging_utils import safe_log, sanitize_log_message
from notifications.service import evaluate_budget_impact


def _load_notifications_app() -> Any:
    spec = importlib.util.spec_from_file_location(
        "notifications_service_app", NOTIFICATIONS_SERVICE_DIR / "app.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


notifications_app = _load_notifications_app()
build_notifications_service = notifications_app.build_notifications_service
create_server = notifications_app.create_server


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
    """Cliente determinista de presupuestos por mes (simula budgets-service)."""

    def __init__(
        self,
        budgets_by_month: dict[str, list[dict[str, Any]]] | None = None,
        *,
        unavailable: bool = False,
    ) -> None:
        self.budgets_by_month = budgets_by_month or {}
        self.unavailable = unavailable
        self.calls: list[tuple[str, str]] = []

    def fetch_budgets(self, auth_header: str, month: str) -> list[dict[str, Any]] | None:
        self.calls.append((auth_header, month))
        if self.unavailable:
            return None
        return list(self.budgets_by_month.get(month, []))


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


class NotificationsServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_notifications_unit_")
        data_dir = Path(self.tmp_dir.name)
        self.config = NotificationsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            budgets_service_url="http://127.0.0.1:8003",
            data_dir=data_dir,
            db_path=data_dir / "notifications.db",
        )
        self.auth_client = FakeAuthClient(
            {
                "token-user-1": {"id": 1, "name": "Ana", "email": "ana@centavo.app"},
                "token-user-2": {"id": 2, "name": "Luis", "email": "luis@centavo.app"},
            }
        )
        self.budgets_client = FakeBudgetsClient(
            {
                "2026-12": [
                    {
                        "id": 10,
                        "category": "Alimentación",
                        "month": "2026-12",
                        "limit_amount": 200.0,
                        "alert_threshold": 0.8,
                        "spent": 100.0,
                    },
                    {
                        "id": 11,
                        "category": "TOTAL",
                        "month": "2026-12",
                        "limit_amount": 500.0,
                        "alert_threshold": 0.8,
                        "spent": 350.0,
                    },
                ]
            }
        )
        self.service = build_notifications_service(
            self.config,
            auth_client=self.auth_client,
            budgets_client=self.budgets_client,
        )
        self.service.initialize()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_evaluate_budget_impact_states(self) -> None:
        budget = {
            "id": 1,
            "category": "Alimentación",
            "month": "2026-12",
            "limit_amount": 200.0,
            "alert_threshold": 0.8,
            "spent": 100.0,
        }

        ok_eval = evaluate_budget_impact(budget, 40.0)
        self.assertEqual(ok_eval["status"], "ok")
        self.assertFalse(ok_eval["should_alert"])
        self.assertEqual(ok_eval["evaluated_spent"], 140.0)
        self.assertEqual(ok_eval["percentage"], 70.0)

        warn_eval = evaluate_budget_impact(budget, 65.0)
        self.assertEqual(warn_eval["status"], "warning")
        self.assertTrue(warn_eval["should_alert"])
        self.assertEqual(warn_eval["evaluated_spent"], 165.0)
        self.assertEqual(warn_eval["percentage"], 82.5)

        over_eval = evaluate_budget_impact(budget, 120.0)
        self.assertEqual(over_eval["status"], "exceeded")
        self.assertTrue(over_eval["should_alert"])
        self.assertEqual(over_eval["evaluated_spent"], 220.0)
        self.assertEqual(over_eval["remaining"], -20.0)
        self.assertEqual(over_eval["percentage"], 110.0)

        recorded_eval = evaluate_budget_impact(
            {**budget, "spent": 210.0},
            50.0,
            amount_already_recorded=True,
        )
        self.assertEqual(recorded_eval["evaluated_spent"], 210.0)
        self.assertEqual(recorded_eval["status"], "exceeded")

    def test_transaction_event_under_threshold_generates_no_alert(self) -> None:
        res = self.service.process_transaction_event(
            "Bearer token-user-1",
            {
                "type": "expense",
                "category": "Alimentación",
                "amount": 20.0,
                "date": "2026-12-05",
                "description": "Café",
            },
        )
        self.assertEqual(res.status, 200)
        self.assertFalse(res.payload["should_alert"])
        self.assertEqual(res.payload["alerts"], [])
        self.assertEqual(len(res.payload["evaluated_budgets"]), 2)

        listed = self.service.list_notifications("Bearer token-user-1", month="2026-12")
        self.assertEqual(listed.payload["unread_count"], 0)
        self.assertEqual(listed.payload["alerts"], [])

    def test_transaction_event_triggers_warning_then_escalates_to_exceeded(self) -> None:
        # 100 + 70 = 170 (85% of 200) -> warning for Alimentación; 350 + 70 = 420 (84% of 500) -> warning for TOTAL
        res_warn = self.service.process_transaction_event(
            "Bearer token-user-1",
            {
                "type": "expense",
                "category": "Alimentación",
                "amount": 70.0,
                "date": "2026-12-06",
                "transaction_id": 101,
            },
        )
        self.assertEqual(res_warn.status, 201)
        self.assertTrue(res_warn.payload["should_alert"])
        self.assertEqual(len(res_warn.payload["alerts"]), 2)
        severities = {a["alert"]["category"]: a["alert"]["severity"] for a in res_warn.payload["alerts"]}
        self.assertEqual(severities, {"Alimentación": "warning", "TOTAL": "warning"})

        # Simulate spent updated in budgets-service and a new expense pushing Alimentación over 100%
        self.budgets_client.budgets_by_month["2026-12"][0]["spent"] = 170.0
        self.budgets_client.budgets_by_month["2026-12"][1]["spent"] = 420.0

        res_over = self.service.process_transaction_event(
            "Bearer token-user-1",
            {
                "type": "expense",
                "category": "Alimentación",
                "amount": 50.0,
                "month": "2026-12",
            },
        )
        self.assertEqual(res_over.status, 201)
        self.assertTrue(res_over.payload["should_alert"])

        # Alimentación escalated to exceeded (previous warning marked read); TOTAL warning deduplicated
        by_cat = {item["alert"]["category"]: item for item in res_over.payload["alerts"]}
        self.assertEqual(by_cat["Alimentación"]["alert"]["severity"], "exceeded")
        self.assertFalse(by_cat["Alimentación"]["deduplicated"])
        self.assertEqual(by_cat["TOTAL"]["alert"]["severity"], "warning")
        self.assertTrue(by_cat["TOTAL"]["deduplicated"])

        listed = self.service.list_notifications("Bearer token-user-1", unread_only=True, month="2026-12")
        self.assertEqual(listed.payload["unread_count"], 2)

    def test_transaction_event_ignores_income_and_unmatched_categories(self) -> None:
        income_res = self.service.process_transaction_event(
            "Bearer token-user-1",
            {"type": "income", "category": "Salario", "amount": 2000.0, "month": "2026-12"},
        )
        self.assertEqual(income_res.status, 200)
        self.assertFalse(income_res.payload["should_alert"])
        self.assertEqual(income_res.payload["reason"], "non_expense_transaction")
        self.assertEqual(self.budgets_client.calls, [])

        # Month without budgets
        no_budget_res = self.service.process_transaction_event(
            "Bearer token-user-1",
            {"type": "expense", "category": "Transporte", "amount": 50.0, "month": "2027-01"},
        )
        self.assertEqual(no_budget_res.status, 200)
        self.assertFalse(no_budget_res.payload["should_alert"])
        self.assertEqual(no_budget_res.payload["reason"], "no_matching_budget")

    def test_transaction_event_respects_user_preferences(self) -> None:
        self.service.update_preferences(
            "Bearer token-user-1",
            {"warning_enabled": False, "exceeded_enabled": True},
        )
        res = self.service.process_transaction_event(
            "Bearer token-user-1",
            {"type": "expense", "category": "Alimentación", "amount": 70.0, "month": "2026-12"},
        )
        self.assertEqual(res.status, 200)
        self.assertTrue(res.payload["should_alert"])
        self.assertEqual(res.payload["alerts"], [])
        self.assertEqual(len(res.payload["skipped"]), 2)
        self.assertTrue(all(s["reason"] == "warning_disabled" for s in res.payload["skipped"]))

    def test_transaction_event_returns_503_when_budgets_service_unavailable(self) -> None:
        self.budgets_client.unavailable = True
        res = self.service.process_transaction_event(
            "Bearer token-user-1",
            {"type": "expense", "category": "Alimentación", "amount": 50.0, "month": "2026-12"},
        )
        self.assertEqual(res.status, 503)
        self.assertIn("budgets-service", res.payload["error"])

    def test_transaction_event_validation_and_auth(self) -> None:
        self.assertEqual(
            self.service.process_transaction_event(None, {"category": "Alimentación", "amount": 10}).status,
            401,
        )
        self.assertEqual(
            self.service.process_transaction_event("Bearer token-user-1", None).status,
            400,
        )
        self.assertEqual(
            self.service.process_transaction_event(
                "Bearer token-user-1", {"type": "transfer", "category": "Alimentación", "amount": 10}
            ).status,
            400,
        )
        self.assertEqual(
            self.service.process_transaction_event(
                "Bearer token-user-1", {"category": "Alimentación", "amount": 0}
            ).status,
            400,
        )
        self.assertEqual(
            self.service.process_transaction_event(
                "Bearer token-user-1", {"category": "", "amount": 25}
            ).status,
            400,
        )
        self.assertEqual(
            self.service.process_transaction_event(
                "Bearer token-user-1", {"category": "Alimentación", "amount": 25, "date": "invalid"}
            ).status,
            400,
        )

    def test_alert_lifecycle_and_user_isolation(self) -> None:
        created = self.service.create_alert(
            "Bearer token-user-1",
            {
                "severity": "exceeded",
                "type": "overspend",
                "category": "Ocio",
                "month": "2026-12",
                "title": "Sobregasto en Ocio",
                "message": "Excedido",
                "spent": 120.0,
                "limit_amount": 100.0,
                "percentage": 120.0,
            },
        )
        self.assertEqual(created.status, 201)
        alert_id = created.payload["alert"]["id"]

        # User 2 cannot read, mark read, or delete User 1's alert
        u2_list = self.service.list_notifications("Bearer token-user-2")
        self.assertEqual(u2_list.payload["alerts"], [])
        self.assertEqual(self.service.mark_read("Bearer token-user-2", alert_id).status, 404)
        self.assertEqual(self.service.delete_alert("Bearer token-user-2", alert_id).status, 404)

        # User 1 marks read and deletes
        read_res = self.service.mark_read("Bearer token-user-1", alert_id)
        self.assertEqual(read_res.status, 200)
        self.assertTrue(read_res.payload["alert"]["is_read"])

        del_res = self.service.delete_alert("Bearer token-user-1", alert_id)
        self.assertEqual(del_res.status, 200)
        self.assertTrue(del_res.payload["deleted"])

    def test_safe_logging_redacts_tokens(self) -> None:
        raw = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig token=abc123"
        sanitized = sanitize_log_message(raw)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", sanitized)
        self.assertNotIn("abc123", sanitized)

        buf = io.StringIO()
        safe_log(raw, stream=buf)
        output = buf.getvalue()
        self.assertIn("[notifications-service]", output)
        self.assertNotIn("abc123", output)


class NotificationsServiceHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_notifications_http_")
        data_dir = Path(self.tmp_dir.name)
        config = NotificationsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            budgets_service_url="http://127.0.0.1:8003",
            data_dir=data_dir,
            db_path=data_dir / "notifications.db",
        )
        auth_client = FakeAuthClient(
            {"valid-token": {"id": 1, "name": "Ana", "email": "ana@centavo.app"}}
        )
        budgets_client = FakeBudgetsClient(
            {
                "2026-12": [
                    {
                        "id": 1,
                        "category": "Alimentación",
                        "month": "2026-12",
                        "limit_amount": 200.0,
                        "alert_threshold": 0.8,
                        "spent": 150.0,
                    }
                ]
            }
        )
        self.server, _ = create_server(
            config,
            auth_client=auth_client,
            budgets_client=budgets_client,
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

    def test_http_endpoints_end_to_end(self) -> None:
        status, health = http_json("GET", f"{self.base_url}/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["service"], "notifications-service")

        # Unauthorized
        status, _ = http_json(
            "POST",
            f"{self.base_url}/notifications/events/transaction",
            {"category": "Alimentación", "amount": 60.0, "month": "2026-12"},
        )
        self.assertEqual(status, 401)

        # New transaction event pushes spent from 150 -> 210 (> 200) => exceeded alert created
        status, ev = http_json(
            "POST",
            f"{self.base_url}/notifications/events/transaction",
            {
                "type": "expense",
                "category": "Alimentación",
                "amount": 60.0,
                "date": "2026-12-10",
                "description": "Cena",
            },
            token="valid-token",
        )
        self.assertEqual(status, 201)
        self.assertTrue(ev["should_alert"])
        self.assertEqual(len(ev["alerts"]), 1)
        alert = ev["alerts"][0]["alert"]
        self.assertEqual(alert["severity"], "exceeded")
        self.assertEqual(alert["spent"], 210.0)

        # List notifications with severity filter
        status, listed = http_json(
            "GET",
            f"{self.base_url}/notifications?month=2026-12&severity=exceeded",
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(listed["unread_count"], 1)
        self.assertEqual(len(listed["alerts"]), 1)

        # Preferences GET & PUT
        status, prefs = http_json("GET", f"{self.base_url}/notifications/preferences", token="valid-token")
        self.assertEqual(status, 200)
        self.assertTrue(prefs["preferences"]["exceeded_enabled"])

        status, updated_prefs = http_json(
            "PUT",
            f"{self.base_url}/notifications/preferences",
            {"warning_enabled": False},
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertFalse(updated_prefs["preferences"]["warning_enabled"])

        # Mark read & read-all & delete
        status, read_res = http_json(
            "PATCH",
            f"{self.base_url}/notifications/{alert['id']}/read",
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertTrue(read_res["alert"]["is_read"])

        status, read_all = http_json(
            "POST",
            f"{self.base_url}/notifications/read-all",
            {},
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertTrue(read_all["marked_all_read"])

        status, deleted = http_json(
            "DELETE",
            f"{self.base_url}/notifications/{alert['id']}",
            token="valid-token",
        )
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])


if __name__ == "__main__":
    unittest.main()
