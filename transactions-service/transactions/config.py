"""Configuración del microservicio transactions-service (Port 8002)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

EXPENSE_CATEGORIES: tuple[str, ...] = (
    "Alimentación",
    "Transporte",
    "Vivienda",
    "Servicios",
    "Entretenimiento",
    "Salud",
    "Compras",
    "Educación",
    "Otros",
)

INCOME_CATEGORIES: tuple[str, ...] = (
    "Salario",
    "Freelance",
    "Inversiones",
    "Otros Ingresos",
)


@dataclass(frozen=True)
class TransactionsConfig:
    """Configuración inmutable de transactions-service cargada desde variables de entorno."""

    host: str
    port: int
    auth_service_url: str
    budgets_service_url: str
    data_dir: Path
    db_path: Path
    http_timeout_seconds: float = 3.0
    expense_categories: tuple[str, ...] = EXPENSE_CATEGORIES
    income_categories: tuple[str, ...] = INCOME_CATEGORIES

    @classmethod
    def from_env(cls) -> TransactionsConfig:
        data_dir = Path(os.environ.get("DATA_DIR", str(SERVICE_DIR / "data")))
        return cls(
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8002")),
            auth_service_url=os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/"),
            budgets_service_url=os.environ.get(
                "BUDGETS_SERVICE_URL", "http://127.0.0.1:8003"
            ).rstrip("/"),
            data_dir=data_dir,
            db_path=data_dir / "transactions.db",
            http_timeout_seconds=float(os.environ.get("HTTP_TIMEOUT_SECONDS", "3.0")),
        )

    def __repr__(self) -> str:
        return (
            f"TransactionsConfig(host={self.host!r}, port={self.port!r}, "
            f"auth_service_url={self.auth_service_url!r}, "
            f"budgets_service_url={self.budgets_service_url!r}, "
            f"data_dir={str(self.data_dir)!r}, db_path={str(self.db_path)!r})"
        )
