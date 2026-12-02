"""Paquete base modular de alertas para Centavo notifications-service."""

from .clients import (
    AuthClient,
    AuthClientProtocol,
    BudgetsClient,
    BudgetsClientProtocol,
)
from .config import (
    DEFAULT_ALERT_THRESHOLD,
    VALID_SEVERITIES,
    VALID_TRANSACTION_TYPES,
    NotificationsConfig,
)
from .handler import NotificationsHandler, create_notifications_handler
from .logging_utils import safe_log, sanitize_log_message
from .repository import (
    NotificationsRepository,
    current_month_str,
    serialize_alert,
    serialize_preferences,
    utc_now_iso,
)
from .service import NotificationsService, ServiceResponse, evaluate_budget_impact

__all__ = [
    "DEFAULT_ALERT_THRESHOLD",
    "VALID_SEVERITIES",
    "VALID_TRANSACTION_TYPES",
    "AuthClient",
    "AuthClientProtocol",
    "BudgetsClient",
    "BudgetsClientProtocol",
    "NotificationsConfig",
    "NotificationsHandler",
    "NotificationsRepository",
    "NotificationsService",
    "ServiceResponse",
    "create_notifications_handler",
    "current_month_str",
    "evaluate_budget_impact",
    "safe_log",
    "sanitize_log_message",
    "serialize_alert",
    "serialize_preferences",
    "utc_now_iso",
]
