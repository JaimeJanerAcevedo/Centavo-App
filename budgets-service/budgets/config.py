"""Configuración del microservicio budgets-service (Port 8003)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

VALID_PERIODS: tuple[str, ...] = ("monthly", "weekly", "yearly")
DEFAULT_PERIOD = "monthly"
DEFAULT_ALERT_THRESHOLD = 0.8


@dataclass(frozen=True)
class BudgetsConfig:
    """Configuración inmutable de budgets-service cargada desde variables de entorno."""

    host: str
    port: int
    auth_service_url: str
    transactions_service_url: str
    notifications_service_url: str
    data_dir: Path
    db_path: Path
    http_timeout_seconds: float = 3.0
    default_period: str = DEFAULT_PERIOD
    default_alert_threshold: float = DEFAULT_ALERT_THRESHOLD
    valid_periods: tuple[str, ...] = VALID_PERIODS

    @classmethod
    def from_env(cls) -> BudgetsConfig:
        data_dir = Path(os.environ.get("DATA_DIR", str(SERVICE_DIR / "data")))
        return cls(
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8003")),
            auth_service_url=os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/"),
            transactions_service_url=os.environ.get(
                "TRANSACTIONS_SERVICE_URL", "http://127.0.0.1:8002"
            ).rstrip("/"),
            notifications_service_url=os.environ.get(
                "NOTIFICATIONS_SERVICE_URL", "http://127.0.0.1:8004"
            ).rstrip("/"),
            data_dir=data_dir,
            db_path=data_dir / "budgets.db",
            http_timeout_seconds=float(os.environ.get("HTTP_TIMEOUT_SECONDS", "3.0")),
        )

    def __repr__(self) -> str:
        return (
            f"BudgetsConfig(host={self.host!r}, port={self.port!r}, "
            f"auth_service_url={self.auth_service_url!r}, "
            f"transactions_service_url={self.transactions_service_url!r}, "
            f"notifications_service_url={self.notifications_service_url!r}, "
            f"data_dir={str(self.data_dir)!r}, db_path={str(self.db_path)!r})"
        )
