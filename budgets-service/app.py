"""Centavo - budgets-service (Port 8003).

Microservicio independiente de presupuestos por categoría:
- Define límites de gasto por categoría o un límite global ('TOTAL') con periodo configurable.
- Consulta a transactions-service el gasto acumulado real del mes.
- Evalúa umbrales de advertencia (por defecto 80%) y sobregasto (>100%).
- Envía alertas automáticamente a notifications-service cuando se supera el umbral.
- Valida identidad consultando a auth-service.
- Persistencia local aislada en SQLite (budgets-service/data/budgets.db).
"""

from __future__ import annotations

import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from budgets import (
    DEFAULT_ALERT_THRESHOLD,
    DEFAULT_PERIOD,
    VALID_PERIODS,
    AuthClient,
    AuthClientProtocol,
    BudgetsConfig,
    BudgetsRepository,
    BudgetsService,
    NotificationsClient,
    NotificationsClientProtocol,
    TransactionsClient,
    TransactionsClientProtocol,
    create_budgets_handler,
    current_month_str,
    enrich_budget,
    safe_log,
    serialize_budget,
    utc_now_iso,
)

CONFIG = BudgetsConfig.from_env()
PORT = CONFIG.port
HOST = CONFIG.host
AUTH_SERVICE_URL = CONFIG.auth_service_url
TRANSACTIONS_SERVICE_URL = CONFIG.transactions_service_url
NOTIFICATIONS_SERVICE_URL = CONFIG.notifications_service_url
DATA_DIR = CONFIG.data_dir
DB_PATH = CONFIG.db_path


def build_budgets_service(
    config: BudgetsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    transactions_client: TransactionsClientProtocol | None = None,
    notifications_client: NotificationsClientProtocol | None = None,
) -> BudgetsService:
    """Construye el grafo de dependencias de budgets-service."""
    cfg = config or BudgetsConfig.from_env()
    repository = BudgetsRepository(data_dir=cfg.data_dir, db_path=cfg.db_path)
    resolved_auth = auth_client or AuthClient(
        cfg.auth_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    resolved_transactions = transactions_client or TransactionsClient(
        cfg.transactions_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    resolved_notifications = notifications_client or NotificationsClient(
        cfg.notifications_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    return BudgetsService(
        config=cfg,
        repository=repository,
        auth_client=resolved_auth,
        transactions_client=resolved_transactions,
        notifications_client=resolved_notifications,
    )


_DEFAULT_SERVICE = build_budgets_service(CONFIG)
BudgetsHandler = create_budgets_handler(_DEFAULT_SERVICE)


def init_db() -> None:
    _DEFAULT_SERVICE.initialize()


def create_server(
    config: BudgetsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    transactions_client: TransactionsClientProtocol | None = None,
    notifications_client: NotificationsClientProtocol | None = None,
) -> tuple[ThreadingHTTPServer, BudgetsService]:
    """Inicializa la base de datos y crea el servidor HTTP listo para atender solicitudes."""
    cfg = config or BudgetsConfig.from_env()
    service = build_budgets_service(
        cfg,
        auth_client=auth_client,
        transactions_client=transactions_client,
        notifications_client=notifications_client,
    )
    service.initialize()
    handler_cls = create_budgets_handler(service)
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
    "CONFIG",
    "DATA_DIR",
    "DB_PATH",
    "DEFAULT_ALERT_THRESHOLD",
    "DEFAULT_PERIOD",
    "HOST",
    "NOTIFICATIONS_SERVICE_URL",
    "PORT",
    "TRANSACTIONS_SERVICE_URL",
    "VALID_PERIODS",
    "BudgetsHandler",
    "build_budgets_service",
    "create_server",
    "current_month_str",
    "enrich_budget",
    "init_db",
    "main",
    "serialize_budget",
    "utc_now_iso",
]


if __name__ == "__main__":
    main()
