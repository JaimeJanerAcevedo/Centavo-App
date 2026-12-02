"""Paquete base modular de presupuestos para Centavo budgets-service."""

from .clients import (
    AuthClient,
    AuthClientProtocol,
    NotificationsClient,
    NotificationsClientProtocol,
    TransactionsClient,
    TransactionsClientProtocol,
)
from .config import (
    DEFAULT_ALERT_THRESHOLD,
    DEFAULT_PERIOD,
    VALID_PERIODS,
    BudgetsConfig,
)
from .handler import BudgetsHandler, create_budgets_handler
from .logging_utils import safe_log, sanitize_log_message
from .repository import (
    BudgetsRepository,
    current_month_str,
    serialize_budget,
    utc_now_iso,
)
from .service import BudgetsService, ServiceResponse, enrich_budget

__all__ = [
    "DEFAULT_ALERT_THRESHOLD",
    "DEFAULT_PERIOD",
    "VALID_PERIODS",
    "AuthClient",
    "AuthClientProtocol",
    "BudgetsConfig",
    "BudgetsHandler",
    "BudgetsRepository",
    "BudgetsService",
    "NotificationsClient",
    "NotificationsClientProtocol",
    "ServiceResponse",
    "TransactionsClient",
    "TransactionsClientProtocol",
    "create_budgets_handler",
    "current_month_str",
    "enrich_budget",
    "safe_log",
    "sanitize_log_message",
    "serialize_budget",
    "utc_now_iso",
]
