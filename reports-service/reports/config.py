"""Configuración del microservicio reports-service (Port 8005)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

VALID_REPORT_FORMATS: tuple[str, ...] = ("json", "csv")
DEFAULT_REPORT_FORMAT = "json"


@dataclass(frozen=True)
class ReportsConfig:
    """Configuración inmutable de reports-service cargada desde variables de entorno."""

    host: str
    port: int
    auth_service_url: str
    transactions_service_url: str
    budgets_service_url: str
    notifications_service_url: str
    data_dir: Path
    db_path: Path
    files_dir: Path
    http_timeout_seconds: float = 4.0
    default_report_format: str = DEFAULT_REPORT_FORMAT
    valid_report_formats: tuple[str, ...] = VALID_REPORT_FORMATS

    @classmethod
    def from_env(cls) -> ReportsConfig:
        data_dir = Path(os.environ.get("DATA_DIR", str(SERVICE_DIR / "data")))
        files_dir = Path(os.environ.get("REPORTS_FILES_DIR", str(data_dir / "files")))
        return cls(
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8005")),
            auth_service_url=os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip(
                "/"
            ),
            transactions_service_url=os.environ.get(
                "TRANSACTIONS_SERVICE_URL", "http://127.0.0.1:8002"
            ).rstrip("/"),
            budgets_service_url=os.environ.get(
                "BUDGETS_SERVICE_URL", "http://127.0.0.1:8003"
            ).rstrip("/"),
            notifications_service_url=os.environ.get(
                "NOTIFICATIONS_SERVICE_URL", "http://127.0.0.1:8004"
            ).rstrip("/"),
            data_dir=data_dir,
            db_path=data_dir / "reports.db",
            files_dir=files_dir,
            http_timeout_seconds=float(os.environ.get("HTTP_TIMEOUT_SECONDS", "4.0")),
        )

    def __repr__(self) -> str:
        return (
            f"ReportsConfig(host={self.host!r}, port={self.port!r}, "
            f"auth_service_url={self.auth_service_url!r}, "
            f"transactions_service_url={self.transactions_service_url!r}, "
            f"budgets_service_url={self.budgets_service_url!r}, "
            f"notifications_service_url={self.notifications_service_url!r}, "
            f"data_dir={str(self.data_dir)!r}, db_path={str(self.db_path)!r}, "
            f"files_dir={str(self.files_dir)!r})"
        )
