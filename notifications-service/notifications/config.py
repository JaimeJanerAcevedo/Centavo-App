"""Configuración del microservicio notifications-service (Port 8004)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

VALID_SEVERITIES: tuple[str, ...] = ("info", "warning", "exceeded")
VALID_TRANSACTION_TYPES: tuple[str, ...] = ("expense", "income")
DEFAULT_ALERT_THRESHOLD = 0.8


@dataclass(frozen=True)
class NotificationsConfig:
    """Configuración inmutable de notifications-service cargada desde variables de entorno."""

    host: str
    port: int
    auth_service_url: str
    budgets_service_url: str
    data_dir: Path
    db_path: Path
    http_timeout_seconds: float = 3.0
    default_alert_threshold: float = DEFAULT_ALERT_THRESHOLD
    valid_severities: tuple[str, ...] = VALID_SEVERITIES

    @classmethod
    def from_env(cls) -> NotificationsConfig:
        data_dir = Path(os.environ.get("DATA_DIR", str(SERVICE_DIR / "data")))
        return cls(
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8004")),
            auth_service_url=os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip(
                "/"
            ),
            budgets_service_url=os.environ.get(
                "BUDGETS_SERVICE_URL", "http://127.0.0.1:8003"
            ).rstrip("/"),
            data_dir=data_dir,
            db_path=data_dir / "notifications.db",
            http_timeout_seconds=float(os.environ.get("HTTP_TIMEOUT_SECONDS", "3.0")),
        )

    def __repr__(self) -> str:
        return (
            f"NotificationsConfig(host={self.host!r}, port={self.port!r}, "
            f"auth_service_url={self.auth_service_url!r}, "
            f"budgets_service_url={self.budgets_service_url!r}, "
            f"data_dir={str(self.data_dir)!r}, db_path={str(self.db_path)!r})"
        )
