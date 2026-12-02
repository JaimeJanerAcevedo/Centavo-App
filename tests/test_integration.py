"""End-to-end integration test across all 5 Centavo microservices + frontend."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.parent.resolve()

PORTS = {
    "frontend": 18000,
    "auth": 18001,
    "transactions": 18002,
    "budgets": 18003,
    "notifications": 18004,
    "reports": 18005,
}


def http_json(
    method: str,
    url: str,
    payload: dict | None = None,
    token: str | None = None,
) -> tuple[int, dict]:
    headers: dict[str, str] = {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8")
        return err.code, json.loads(body) if body else {}


def wait_health(port: int, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as resp:
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(0.15)
    raise RuntimeError(f"Service on port {port} failed health check")


def run_tests() -> None:
    procs: list[subprocess.Popen[bytes]] = []
    with tempfile.TemporaryDirectory(prefix="centavo_test_") as tmp_dir:
        base_env = os.environ.copy()
        base_env.update(
            {
                "AUTH_SERVICE_URL": f"http://127.0.0.1:{PORTS['auth']}",
                "TRANSACTIONS_SERVICE_URL": f"http://127.0.0.1:{PORTS['transactions']}",
                "BUDGETS_SERVICE_URL": f"http://127.0.0.1:{PORTS['budgets']}",
                "NOTIFICATIONS_SERVICE_URL": f"http://127.0.0.1:{PORTS['notifications']}",
                "REPORTS_SERVICE_URL": f"http://127.0.0.1:{PORTS['reports']}",
            }
        )

        specs = [
            ("auth", ROOT / "auth-service" / "app.py"),
            ("transactions", ROOT / "transactions-service" / "app.py"),
            ("budgets", ROOT / "budgets-service" / "app.py"),
            ("notifications", ROOT / "notifications-service" / "app.py"),
            ("reports", ROOT / "reports-service" / "app.py"),
            ("frontend", ROOT / "frontend" / "server.py"),
        ]

        try:
            for key, script in specs:
                env = base_env.copy()
                env["PORT"] = str(PORTS[key])
                env["DATA_DIR"] = str(Path(tmp_dir) / key)
                proc = subprocess.Popen(
                    [sys.executable, str(script)],
                    cwd=str(script.parent),
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
                procs.append(proc)

            for key, port in PORTS.items():
                wait_health(port)
            print("[PASS] 1. Todos los 6 servicios respondieron /health")

            # 2. Frontend serves HTML & dynamic config.js
            with urllib.request.urlopen(f"http://127.0.0.1:{PORTS['frontend']}/", timeout=3) as resp:
                html = resp.read().decode("utf-8")
                assert resp.status == 200 and "Centavo" in html
            with urllib.request.urlopen(f"http://127.0.0.1:{PORTS['frontend']}/config.js", timeout=3) as resp:
                cfg = resp.read().decode("utf-8")
                assert str(PORTS["auth"]) in cfg
            print("[PASS] 2. Frontend sirve index.html y /config.js correctamente")

            # 3. Auth register + login + verify
            status, reg = http_json(
                "POST",
                f"http://127.0.0.1:{PORTS['auth']}/auth/register",
                {"name": "Ana Prueba", "email": "ana@centavo.app", "password": "secret123", "currency": "USD"},
            )
            assert status == 201 and reg.get("token"), f"Register failed: {status} {reg}"
            token = reg["token"]

            status, verified = http_json("GET", f"http://127.0.0.1:{PORTS['auth']}/auth/verify", token=token)
            assert status == 200 and verified["valid"] is True and verified["user"]["email"] == "ana@centavo.app"
            print("[PASS] 3. auth-service registra, emite y verifica JWT")

            # 4. Create monthly budgets on budgets-service
            month = "2026-12"
            status, b_res = http_json(
                "POST",
                f"http://127.0.0.1:{PORTS['budgets']}/budgets",
                {"category": "Alimentación", "month": month, "limit_amount": 200.0, "alert_threshold": 0.8},
                token=token,
            )
            assert status == 201 and b_res["budget"]["limit_amount"] == 200.0
            print("[PASS] 4. budgets-service crea presupuesto mensual")

            # 5. Record income + auto-categorized expenses triggering warning then overspend
            status, inc = http_json(
                "POST",
                f"http://127.0.0.1:{PORTS['transactions']}/transactions",
                {"type": "income", "amount": 1500.0, "description": "Salario mensual", "date": f"{month}-01", "category": "auto"},
                token=token,
            )
            assert status == 201 and inc["transaction"]["category"] == "Salario"

            # Expense 1: $170 (85% of $200 -> triggers warning alert)
            status, tx1 = http_json(
                "POST",
                f"http://127.0.0.1:{PORTS['transactions']}/transactions",
                {"type": "expense", "amount": 170.0, "description": "Supermercado del mes", "date": f"{month}-02", "category": "auto"},
                token=token,
            )
            assert status == 201 and tx1["transaction"]["category"] == "Alimentación"
            assert tx1["transaction"]["auto_categorized"] is True

            status, alerts_warn = http_json(
                "GET", f"http://127.0.0.1:{PORTS['notifications']}/notifications?month={month}", token=token
            )
            assert status == 200 and alerts_warn["unread_count"] == 1
            assert alerts_warn["alerts"][0]["severity"] == "warning"

            # Expense 2: $60 (total $230 -> 115% -> escalates to exceeded alert)
            status, tx2 = http_json(
                "POST",
                f"http://127.0.0.1:{PORTS['transactions']}/transactions",
                {"type": "expense", "amount": 60.0, "description": "Restaurante pizza", "date": f"{month}-03", "category": "auto"},
                token=token,
            )
            assert status == 201 and tx2["transaction"]["category"] == "Alimentación"

            status, alerts_over = http_json(
                "GET", f"http://127.0.0.1:{PORTS['notifications']}/notifications?month={month}", token=token
            )
            assert status == 200 and alerts_over["unread_count"] == 1
            assert alerts_over["alerts"][0]["severity"] == "exceeded"
            print("[PASS] 5. transactions -> budgets -> notifications: auto-categorización y escalamiento de alerta de sobregasto")

            # 6. Reports service: monthly report, snapshot history, and CSV export
            status, rep = http_json(
                "POST",
                f"http://127.0.0.1:{PORTS['reports']}/reports/generate",
                {"month": month},
                token=token,
            )
            assert status == 201
            report = rep["report"]
            assert report["kpis"]["total_income"] == 1500.0
            assert report["kpis"]["total_expense"] == 230.0
            assert report["kpis"]["net_savings"] == 1270.0
            assert len(report["insights"]) >= 2

            status, hist = http_json("GET", f"http://127.0.0.1:{PORTS['reports']}/reports/history", token=token)
            assert status == 200 and len(hist["history"]) == 1

            req = urllib.request.Request(
                f"http://127.0.0.1:{PORTS['reports']}/reports/export.csv?month={month}",
                headers={"Authorization": f"Bearer {token}"},
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                csv_text = resp.read().decode("utf-8-sig")
                assert resp.status == 200 and "Supermercado del mes" in csv_text
            print("[PASS] 6. reports-service genera reporte automático, historial y exportación CSV")

            print("\nTODAS LAS PRUEBAS DE INTEGRACIÓN PASARON CORRECTAMENTE.")
        finally:
            for p in procs:
                if p.poll() is None:
                    p.terminate()
            for p in procs:
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    run_tests()
