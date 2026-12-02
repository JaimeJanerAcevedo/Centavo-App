"""Centavo - notifications-service (Port 8004).

Microservicio independiente de alertas de sobregasto y notificaciones:
- Recibe eventos de nueva transacción (POST /notifications/events/transaction) y evalúa
  contra budgets-service si corresponde generar una alerta preventiva o de sobregasto.
- Recibe alertas directas desde budgets-service (POST /notifications/alerts).
- Deduplica alertas no leídas del mismo mes/categoría/severidad y escala warning -> exceeded.
- Permite gestionar preferencias de alertas por usuario y marcar alertas como leídas o eliminarlas.
- Valida identidad consultando a auth-service.
- Persistencia local aislada en SQLite (notifications-service/data/notifications.db).
"""

from __future__ import annotations

import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from notifications import (
    DEFAULT_ALERT_THRESHOLD,
    VALID_SEVERITIES,
    VALID_TRANSACTION_TYPES,
    AuthClient,
    AuthClientProtocol,
    BudgetsClient,
    BudgetsClientProtocol,
    NotificationsConfig,
    NotificationsRepository,
    NotificationsService,
    create_notifications_handler,
    current_month_str,
    evaluate_budget_impact,
    safe_log,
    serialize_alert,
    serialize_preferences,
    utc_now_iso,
)

CONFIG = NotificationsConfig.from_env()
PORT = CONFIG.port
HOST = CONFIG.host
AUTH_SERVICE_URL = CONFIG.auth_service_url
BUDGETS_SERVICE_URL = CONFIG.budgets_service_url
DATA_DIR = CONFIG.data_dir
DB_PATH = CONFIG.db_path


def build_notifications_service(
    config: NotificationsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    budgets_client: BudgetsClientProtocol | None = None,
) -> NotificationsService:
    """Construye el grafo de dependencias de notifications-service."""
    cfg = config or NotificationsConfig.from_env()
    repository = NotificationsRepository(data_dir=cfg.data_dir, db_path=cfg.db_path)
    resolved_auth = auth_client or AuthClient(
        cfg.auth_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    resolved_budgets = budgets_client or BudgetsClient(
        cfg.budgets_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    return NotificationsService(
        config=cfg,
        repository=repository,
        auth_client=resolved_auth,
        budgets_client=resolved_budgets,
    )


_DEFAULT_SERVICE = build_notifications_service(CONFIG)
NotificationsHandler = create_notifications_handler(_DEFAULT_SERVICE)


def init_db() -> None:
    _DEFAULT_SERVICE.initialize()


def create_server(
    config: NotificationsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    budgets_client: BudgetsClientProtocol | None = None,
) -> tuple[ThreadingHTTPServer, NotificationsService]:
    """Inicializa la base de datos y crea el servidor HTTP listo para atender solicitudes."""
    cfg = config or NotificationsConfig.from_env()
    service = build_notifications_service(
        cfg,
        auth_client=auth_client,
        budgets_client=budgets_client,
    )
    service.initialize()
    handler_cls = create_notifications_handler(service)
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
    "DEFAULT_ALERT_THRESHOLD",
    "HOST",
    "PORT",
    "VALID_SEVERITIES",
    "VALID_TRANSACTION_TYPES",
    "NotificationsHandler",
    "build_notifications_service",
    "create_server",
    "current_month_str",
    "evaluate_budget_impact",
    "init_db",
    "main",
    "serialize_alert",
    "serialize_preferences",
    "utc_now_iso",
]


if __name__ == "__main__":
    main()
