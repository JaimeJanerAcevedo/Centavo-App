"""Paquete base modular de transacciones para Centavo transactions-service."""

from .categorizer import (
    CATEGORY_KEYWORDS,
    INCOME_KEYWORDS,
    auto_categorize,
    normalize_text,
)
from .clients import (
    AuthClient,
    AuthClientProtocol,
    BudgetsClient,
    BudgetsClientProtocol,
)
from .config import EXPENSE_CATEGORIES, INCOME_CATEGORIES, TransactionsConfig
from .handler import TransactionsHandler, create_transactions_handler
from .logging_utils import safe_log, sanitize_log_message
from .repository import (
    TransactionsRepository,
    current_date_str,
    current_month_str,
    serialize_tx,
    utc_now_iso,
)
from .service import ServiceResponse, TransactionsService

__all__ = [
    "CATEGORY_KEYWORDS",
    "EXPENSE_CATEGORIES",
    "INCOME_CATEGORIES",
    "INCOME_KEYWORDS",
    "AuthClient",
    "AuthClientProtocol",
    "BudgetsClient",
    "BudgetsClientProtocol",
    "ServiceResponse",
    "TransactionsConfig",
    "TransactionsHandler",
    "TransactionsRepository",
    "TransactionsService",
    "auto_categorize",
    "create_transactions_handler",
    "current_date_str",
    "current_month_str",
    "normalize_text",
    "safe_log",
    "sanitize_log_message",
    "serialize_tx",
    "utc_now_iso",
]
