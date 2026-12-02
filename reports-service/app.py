"""Centavo - reports-service (Port 8005).

Microservicio independiente de reportes financieros automáticos:
- Consolida información desde transactions-service, budgets-service y notifications-service.
- Calcula KPIs mensuales: tasa de ahorro, gasto diario promedio, salud financiera (0-100)
  y variación mes a mes.
- Genera recomendaciones e insights automáticos en español.
- Expone generación bajo demanda (POST /reports/generate, mes actual por defecto) guardando
  snapshot en SQLite (reports-service/data/reports.db) y un archivo descargable en disco
  (reports-service/data/files/), accesible después vía GET /reports/files y GET /reports/files/{id}.
- Exporta reportes descargables en formato CSV (GET /reports/export.csv).
"""

from __future__ import annotations

import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from reports import (
    DEFAULT_REPORT_FORMAT,
    VALID_REPORT_FORMATS,
    AuthClient,
    AuthClientProtocol,
    BudgetsClient,
    BudgetsClientProtocol,
    NotificationsClient,
    NotificationsClientProtocol,
    ReportsConfig,
    ReportsRepository,
    ReportsService,
    TransactionsClient,
    TransactionsClientProtocol,
    build_monthly_report_payload,
    create_reports_handler,
    current_month_str,
    days_in_month,
    previous_month_str,
    render_report_csv,
    safe_log,
    utc_now_iso,
)

CONFIG = ReportsConfig.from_env()
PORT = CONFIG.port
HOST = CONFIG.host
AUTH_SERVICE_URL = CONFIG.auth_service_url
TRANSACTIONS_SERVICE_URL = CONFIG.transactions_service_url
BUDGETS_SERVICE_URL = CONFIG.budgets_service_url
NOTIFICATIONS_SERVICE_URL = CONFIG.notifications_service_url
DATA_DIR = CONFIG.data_dir
DB_PATH = CONFIG.db_path
FILES_DIR = CONFIG.files_dir


def build_reports_service(
    config: ReportsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    transactions_client: TransactionsClientProtocol | None = None,
    budgets_client: BudgetsClientProtocol | None = None,
    notifications_client: NotificationsClientProtocol | None = None,
) -> ReportsService:
    """Construye el grafo de dependencias de reports-service."""
    cfg = config or ReportsConfig.from_env()
    repository = ReportsRepository(
        data_dir=cfg.data_dir,
        db_path=cfg.db_path,
        files_dir=cfg.files_dir,
    )
    resolved_auth = auth_client or AuthClient(
        cfg.auth_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    resolved_transactions = transactions_client or TransactionsClient(
        cfg.transactions_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    resolved_budgets = budgets_client or BudgetsClient(
        cfg.budgets_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    resolved_notifications = notifications_client or NotificationsClient(
        cfg.notifications_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    return ReportsService(
        config=cfg,
        repository=repository,
        auth_client=resolved_auth,
        transactions_client=resolved_transactions,
        budgets_client=resolved_budgets,
        notifications_client=resolved_notifications,
    )


_DEFAULT_SERVICE = build_reports_service(CONFIG)
ReportsHandler = create_reports_handler(_DEFAULT_SERVICE)


def init_db() -> None:
    _DEFAULT_SERVICE.initialize()


def create_server(
    config: ReportsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    transactions_client: TransactionsClientProtocol | None = None,
    budgets_client: BudgetsClientProtocol | None = None,
    notifications_client: NotificationsClientProtocol | None = None,
) -> tuple[ThreadingHTTPServer, ReportsService]:
    """Inicializa la base de datos y crea el servidor HTTP listo para atender solicitudes."""
    cfg = config or ReportsConfig.from_env()
    service = build_reports_service(
        cfg,
        auth_client=auth_client,
        transactions_client=transactions_client,
        budgets_client=budgets_client,
        notifications_client=notifications_client,
    )
    service.initialize()
    handler_cls = create_reports_handler(service)
    server = ThreadingHTTPServer((cfg.host, cfg.port), handler_cls)
    return server, service


def main() -> None:
    server, service = create_server(CONFIG)
    safe_log(f"Escuchando en http://{service.config.host}:{service.config.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        safe_log("Detenido.")
    finally:
        server.server_close()


__all__ = [
    "AUTH_SERVICE_URL",
    "BUDGETS_SERVICE_URL",
    "CONFIG",
    "DATA_DIR",
    "DB_PATH",
    "DEFAULT_REPORT_FORMAT",
    "FILES_DIR",
    "HOST",
    "NOTIFICATIONS_SERVICE_URL",
    "PORT",
    "TRANSACTIONS_SERVICE_URL",
    "VALID_REPORT_FORMATS",
    "ReportsHandler",
    "build_monthly_report_payload",
    "build_reports_service",
    "create_server",
    "current_month_str",
    "days_in_month",
    "init_db",
    "main",
    "previous_month_str",
    "render_report_csv",
    "utc_now_iso",
]


if __name__ == "__main__":
    main()
