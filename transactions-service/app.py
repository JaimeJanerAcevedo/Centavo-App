"""Centavo - transactions-service (Port 8002).

Microservicio independiente de registro y categorización de gastos e ingresos:
- CRUD de transacciones (monto, categoría, fecha, descripción y notas) con filtros.
- Motor de categorización automática basado en palabras clave en español e inglés.
- Resúmenes agregados por categoría y evolución diaria.
- Dispara evaluación de presupuestos en budgets-service al registrar o modificar gastos.
- Valida identidad consultando a auth-service.
- Persistencia local aislada en SQLite (transactions-service/data/transactions.db).
"""

from __future__ import annotations

import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from transactions import (
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    AuthClient,
    AuthClientProtocol,
    BudgetsClient,
    BudgetsClientProtocol,
    TransactionsConfig,
    TransactionsRepository,
    TransactionsService,
    auto_categorize,
    create_transactions_handler,
    normalize_text,
    safe_log,
    serialize_tx,
    utc_now_iso,
)

CONFIG = TransactionsConfig.from_env()
PORT = CONFIG.port
HOST = CONFIG.host
AUTH_SERVICE_URL = CONFIG.auth_service_url
BUDGETS_SERVICE_URL = CONFIG.budgets_service_url
DATA_DIR = CONFIG.data_dir
DB_PATH = CONFIG.db_path


def build_transactions_service(
    config: TransactionsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    budgets_client: BudgetsClientProtocol | None = None,
) -> TransactionsService:
    """Construye el grafo de dependencias de transactions-service."""
    cfg = config or TransactionsConfig.from_env()
    repository = TransactionsRepository(data_dir=cfg.data_dir, db_path=cfg.db_path)
    resolved_auth = auth_client or AuthClient(
        cfg.auth_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    resolved_budgets = budgets_client or BudgetsClient(
        cfg.budgets_service_url, timeout_seconds=cfg.http_timeout_seconds
    )
    return TransactionsService(
        config=cfg,
        repository=repository,
        auth_client=resolved_auth,
        budgets_client=resolved_budgets,
    )


_DEFAULT_SERVICE = build_transactions_service(CONFIG)
TransactionsHandler = create_transactions_handler(_DEFAULT_SERVICE)


def init_db() -> None:
    _DEFAULT_SERVICE.initialize()


def create_server(
    config: TransactionsConfig | None = None,
    *,
    auth_client: AuthClientProtocol | None = None,
    budgets_client: BudgetsClientProtocol | None = None,
) -> tuple[ThreadingHTTPServer, TransactionsService]:
    """Inicializa la base de datos y crea el servidor HTTP listo para atender solicitudes."""
    cfg = config or TransactionsConfig.from_env()
    service = build_transactions_service(
        cfg, auth_client=auth_client, budgets_client=budgets_client
    )
    service.initialize()
    handler_cls = create_transactions_handler(service)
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
    "EXPENSE_CATEGORIES",
    "HOST",
    "INCOME_CATEGORIES",
    "PORT",
    "TransactionsHandler",
    "auto_categorize",
    "build_transactions_service",
    "create_server",
    "init_db",
    "main",
    "normalize_text",
    "serialize_tx",
    "utc_now_iso",
]


if __name__ == "__main__":
    main()
