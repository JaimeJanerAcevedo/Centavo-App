"""Unit and HTTP tests for reports-service (monthly aggregation, on-demand generation, file storage)."""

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
REPORTS_SERVICE_DIR = ROOT / "reports-service"
if str(REPORTS_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(REPORTS_SERVICE_DIR))

from reports.config import ReportsConfig
from reports.logging_utils import safe_log, sanitize_log_message
from reports.repository import current_month_str
from reports.service import FileResponse


def _load_reports_app() -> Any:
    spec = importlib.util.spec_from_file_location(
        "reports_service_app", REPORTS_SERVICE_DIR / "app.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reports_app = _load_reports_app()
build_reports_service = reports_app.build_reports_service
create_server = reports_app.create_server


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
    """Cliente determinista de transacciones (simula transactions-service)."""

    def __init__(
        self,
        summaries_by_month: dict[str, dict[str, Any]] | None = None,
        transactions_by_month: dict[str, list[dict[str, Any]]] | None = None,
        *,
        unavailable: bool = False,
    ) -> None:
        self.summaries_by_month = summaries_by_month or {}
        self.transactions_by_month = transactions_by_month or {}
        self.unavailable = unavailable
        self.summary_calls: list[tuple[str, str]] = []
        self.tx_calls: list[tuple[str, str]] = []

    def fetch_summary(self, auth_header: str, month: str) -> dict[str, Any] | None:
        self.summary_calls.append((auth_header, month))
        if self.unavailable:
            return None
        return self.summaries_by_month.get(month)

    def fetch_transactions(self, auth_header: str, month: str) -> list[dict[str, Any]] | None:
        self.tx_calls.append((auth_header, month))
        if self.unavailable:
            return None
        return list(self.transactions_by_month.get(month, []))


class FakeBudgetsClient:
    """Cliente determinista de presupuestos (simula budgets-service)."""

    def __init__(
        self,
        budgets_by_month: dict[str, dict[str, Any]] | None = None,
        *,
        unavailable: bool = False,
    ) -> None:
        self.budgets_by_month = budgets_by_month or {}
        self.unavailable = unavailable
        self.calls: list[tuple[str, str]] = []

    def fetch_budgets_data(self, auth_header: str, month: str) -> dict[str, Any] | None:
        self.calls.append((auth_header, month))
        if self.unavailable:
            return None
        return self.budgets_by_month.get(month)


class FakeNotificationsClient:
    """Cliente determinista de alertas (simula notifications-service)."""

    def __init__(
        self,
        alerts_by_month: dict[str, dict[str, Any]] | None = None,
        *,
        unavailable: bool = False,
    ) -> None:
        self.alerts_by_month = alerts_by_month or {}
        self.unavailable = unavailable
        self.calls: list[tuple[str, str]] = []

    def fetch_notifications_data(self, auth_header: str, month: str) -> dict[str, Any] | None:
        self.calls.append((auth_header, month))
        if self.unavailable:
            return None
        return self.alerts_by_month.get(month)


def http_request(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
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
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read()


def http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, Any]]:
    status, _, body = http_request(method, url, payload=payload, token=token)
    return status, json.loads(body.decode("utf-8")) if body else {}


def _sample_clients(month: str) -> tuple[
    FakeAuthClient, FakeTransactionsClient, FakeBudgetsClient, FakeNotificationsClient
]:
    auth_client = FakeAuthClient(
        {
            "token-user-1": {"id": 1, "name": "Ana", "email": "ana@centavo.app"},
            "token-user-2": {"id": 2, "name": "Luis", "email": "luis@centavo.app"},
        }
    )
    tx_client = FakeTransactionsClient(
        summaries_by_month={
            month: {
                "total_income": 2000.0,
                "total_expense": 500.0,
                "balance": 1500.0,
                "transaction_count": 3,
                "by_category": [
                    {"category": "Alimentación", "total": 350.0, "count": 2, "percentage": 70.0},
                    {"category": "Transporte", "total": 150.0, "count": 1, "percentage": 30.0},
                ],
                "daily": [{"date": f"{month}-01", "expense": 350.0, "income": 2000.0}],
            }
        },
        transactions_by_month={
            month: [
                {
                    "date": f"{month}-01",
                    "type": "income",
                    "category": "Salario",
                    "description": "Pago mensual",
                    "amount": 2000.0,
                    "notes": "",
                },
                {
                    "date": f"{month}-02",
                    "type": "expense",
                    "category": "Alimentación",
                    "description": "Supermercado central",
                    "amount": 350.0,
                    "notes": "Compras",
                },
            ]
        },
    )
    budgets_client = FakeBudgetsClient(
        budgets_by_month={
            month: {
                "budgets": [
                    {
                        "id": 10,
                        "category": "Alimentación",
                        "month": month,
                        "limit_amount": 300.0,
                        "spent": 350.0,
                        "percentage": 116.7,
                        "status": "exceeded",
                    },
                    {
                        "id": 11,
                        "category": "Transporte",
                        "month": month,
                        "limit_amount": 200.0,
                        "spent": 150.0,
                        "percentage": 75.0,
                        "status": "ok",
                    },
                ],
                "summary": {
                    "total_budgeted": 500.0,
                    "total_spent": 500.0,
                    "exceeded_count": 1,
                    "warning_count": 0,
                },
            }
        }
    )
    notifications_client = FakeNotificationsClient(
        alerts_by_month={
            month: {
                "alerts": [{"id": 1, "severity": "exceeded", "category": "Alimentación"}],
                "unread_count": 1,
            }
        }
    )
    return auth_client, tx_client, budgets_client, notifications_client


class ReportsServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_reports_unit_")
        data_dir = Path(self.tmp_dir.name)
        self.month = current_month_str()
        self.config = ReportsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            transactions_service_url="http://127.0.0.1:8002",
            budgets_service_url="http://127.0.0.1:8003",
            notifications_service_url="http://127.0.0.1:8004",
            data_dir=data_dir,
            db_path=data_dir / "reports.db",
            files_dir=data_dir / "files",
        )
        (
            self.auth_client,
            self.tx_client,
            self.budgets_client,
            self.notifications_client,
        ) = _sample_clients(self.month)
        self.service = build_reports_service(
            self.config,
            auth_client=self.auth_client,
            transactions_client=self.tx_client,
            budgets_client=self.budgets_client,
            notifications_client=self.notifications_client,
        )
        self.service.initialize()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_generate_report_defaults_to_current_month_and_saves_accessible_json_file(
        self,
    ) -> None:
        res = self.service.generate_report("Bearer token-user-1", {})
        self.assertEqual(res.status, 201)
        self.assertEqual(res.payload["report"]["month"], self.month)
        self.assertEqual(res.payload["report"]["kpis"]["total_income"], 2000.0)
        self.assertEqual(res.payload["report"]["kpis"]["total_expense"], 500.0)
        self.assertEqual(res.payload["report"]["kpis"]["net_savings"], 1500.0)
        self.assertEqual(res.payload["report"]["alerts_count"], 1)

        file_meta = res.payload["file"]
        snapshot_id = res.payload["snapshot_id"]
        self.assertEqual(file_meta["format"], "json")
        self.assertEqual(file_meta["download_url"], f"/reports/files/{snapshot_id}")
        self.assertTrue((self.config.files_dir / file_meta["filename"]).is_file())

        # Retrieve saved file afterwards
        downloaded = self.service.download_file("Bearer token-user-1", snapshot_id)
        self.assertIsInstance(downloaded, FileResponse)
        assert isinstance(downloaded, FileResponse)
        parsed = json.loads(downloaded.content.decode("utf-8"))
        self.assertEqual(parsed["month"], self.month)
        self.assertEqual(parsed["kpis"]["total_expense"], 500.0)

    def test_generate_report_in_csv_format_and_retrieve_file(self) -> None:
        res = self.service.generate_report(
            "Bearer token-user-1", {"month": self.month, "format": "csv"}
        )
        self.assertEqual(res.status, 201)
        self.assertEqual(res.payload["file"]["format"], "csv")

        snapshot_id = res.payload["snapshot_id"]
        downloaded = self.service.download_file("Bearer token-user-1", snapshot_id)
        self.assertIsInstance(downloaded, FileResponse)
        assert isinstance(downloaded, FileResponse)
        csv_text = downloaded.content.decode("utf-8-sig")
        self.assertIn("Centavo - Reporte Mensual", csv_text)
        self.assertIn("Supermercado central", csv_text)

    def test_file_access_is_isolated_per_user(self) -> None:
        res = self.service.generate_report("Bearer token-user-1", {})
        snapshot_id = res.payload["snapshot_id"]

        other_files = self.service.list_files("Bearer token-user-2")
        self.assertEqual(other_files.status, 200)
        self.assertEqual(other_files.payload["files"], [])

        denied = self.service.download_file("Bearer token-user-2", snapshot_id)
        self.assertEqual(denied.status, 404)

    def test_validation_and_unauthorized_errors(self) -> None:
        unauth = self.service.generate_report(None, {})
        self.assertEqual(unauth.status, 401)

        bad_month = self.service.generate_report("Bearer token-user-1", {"month": "2026-99"})
        self.assertEqual(bad_month.status, 400)

        bad_format = self.service.generate_report("Bearer token-user-1", {"format": "pdf"})
        self.assertEqual(bad_format.status, 400)

        bad_body = self.service.generate_report("Bearer token-user-1", None)
        self.assertEqual(bad_body.status, 400)

    def test_graceful_degradation_when_downstream_services_unavailable(self) -> None:
        service = build_reports_service(
            self.config,
            auth_client=self.auth_client,
            transactions_client=FakeTransactionsClient(unavailable=True),
            budgets_client=FakeBudgetsClient(unavailable=True),
            notifications_client=FakeNotificationsClient(unavailable=True),
        )
        service.initialize()

        res = service.generate_report("Bearer token-user-1", {})
        self.assertEqual(res.status, 201)
        self.assertEqual(res.payload["report"]["kpis"]["total_expense"], 0.0)
        self.assertEqual(res.payload["report"]["alerts_count"], 0)
        self.assertGreaterEqual(len(res.payload["report"]["insights"]), 1)

    def test_logging_redacts_tokens(self) -> None:
        raw = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOjF9.sig123 token=secret123"
        sanitized = sanitize_log_message(raw)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", sanitized)
        self.assertNotIn("secret123", sanitized)

        buf = io.StringIO()
        safe_log("Bearer my-secret-token", stream=buf)
        self.assertIn("[reports-service]", buf.getvalue())
        self.assertNotIn("my-secret-token", buf.getvalue())


class ReportsHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="centavo_reports_http_")
        data_dir = Path(self.tmp_dir.name)
        self.month = current_month_str()
        config = ReportsConfig(
            host="127.0.0.1",
            port=0,
            auth_service_url="http://127.0.0.1:8001",
            transactions_service_url="http://127.0.0.1:8002",
            budgets_service_url="http://127.0.0.1:8003",
            notifications_service_url="http://127.0.0.1:8004",
            data_dir=data_dir,
            db_path=data_dir / "reports.db",
            files_dir=data_dir / "files",
        )
        auth_client, tx_client, budgets_client, notifications_client = _sample_clients(self.month)
        self.server, _ = create_server(
            config,
            auth_client=auth_client,
            transactions_client=tx_client,
            budgets_client=budgets_client,
            notifications_client=notifications_client,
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

    def test_health_generate_list_and_download_report_file(self) -> None:
        status, health = http_json("GET", f"{self.base_url}/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["service"], "reports-service")

        # On-demand generation with empty body defaults to current month
        status, gen = http_json(
            "POST",
            f"{self.base_url}/reports/generate",
            payload={},
            token="token-user-1",
        )
        self.assertEqual(status, 201)
        snapshot_id = gen["snapshot_id"]
        download_url = gen["file"]["download_url"]
        self.assertEqual(gen["report"]["month"], self.month)
        self.assertEqual(download_url, f"/reports/files/{snapshot_id}")

        # List saved report files
        status, files_resp = http_json(
            "GET",
            f"{self.base_url}/reports/files",
            token="token-user-1",
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(files_resp["files"]), 1)
        self.assertTrue(files_resp["files"][0]["available"])

        # Download the persisted file
        status, headers, raw = http_request(
            "GET",
            f"{self.base_url}{download_url}",
            token="token-user-1",
        )
        self.assertEqual(status, 200)
        self.assertIn("attachment; filename=", headers.get("Content-Disposition", ""))
        saved_report = json.loads(raw.decode("utf-8"))
        self.assertEqual(saved_report["kpis"]["total_expense"], 500.0)

        # History reflects the generated report and its file metadata
        status, hist = http_json("GET", f"{self.base_url}/reports/history", token="token-user-1")
        self.assertEqual(status, 200)
        self.assertEqual(len(hist["history"]), 1)
        self.assertEqual(hist["history"][0]["file"]["download_url"], download_url)

        # Export CSV endpoint continues to work
        status, _, csv_bytes = http_request(
            "GET",
            f"{self.base_url}/reports/export.csv?month={self.month}",
            token="token-user-1",
        )
        self.assertEqual(status, 200)
        self.assertIn("Supermercado central", csv_bytes.decode("utf-8-sig"))

        # Unknown route returns 404
        status, not_found = http_json("GET", f"{self.base_url}/reports/unknown")
        self.assertEqual(status, 404)
        self.assertIn("error", not_found)


if __name__ == "__main__":
    unittest.main()
