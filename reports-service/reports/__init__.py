"""Paquete base modular de reportes financieros para Centavo reports-service."""

from .clients import (
    AuthClient,
    AuthClientProtocol,
    BudgetsClient,
    BudgetsClientProtocol,
    NotificationsClient,
    NotificationsClientProtocol,
    TransactionsClient,
    TransactionsClientProtocol,
)
from .config import (
    DEFAULT_REPORT_FORMAT,
    VALID_REPORT_FORMATS,
    ReportsConfig,
)
from .handler import ReportsHandler, create_reports_handler
from .logging_utils import safe_log, sanitize_log_message
from .repository import (
    ReportsRepository,
    content_type_for_format,
    current_month_str,
    days_in_month,
    previous_month_str,
    utc_now_iso,
)
from .service import (
    FileResponse,
    ReportsService,
    ServiceResponse,
    build_monthly_report_payload,
    render_report_csv,
)

__all__ = [
    "DEFAULT_REPORT_FORMAT",
    "VALID_REPORT_FORMATS",
    "AuthClient",
    "AuthClientProtocol",
    "BudgetsClient",
    "BudgetsClientProtocol",
    "FileResponse",
    "NotificationsClient",
    "NotificationsClientProtocol",
    "ReportsConfig",
    "ReportsHandler",
    "ReportsRepository",
    "ReportsService",
    "ServiceResponse",
    "TransactionsClient",
    "TransactionsClientProtocol",
    "build_monthly_report_payload",
    "content_type_for_format",
    "create_reports_handler",
    "current_month_str",
    "days_in_month",
    "previous_month_str",
    "render_report_csv",
    "safe_log",
    "sanitize_log_message",
    "utc_now_iso",
]
