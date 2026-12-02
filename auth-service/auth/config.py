"""Configuración del microservicio auth-service (Port 8001)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

ALLOWED_CURRENCIES: frozenset[str] = frozenset(
    {"USD", "EUR", "MXN", "COP", "ARS", "CLP", "PEN", "BRL"}
)


@dataclass(frozen=True)
class AuthConfig:
    """Configuración inmutable de auth-service cargada desde variables de entorno."""

    host: str
    port: int
    jwt_secret: str
    token_ttl_seconds: int
    data_dir: Path
    db_path: Path
    allowed_currencies: frozenset[str] = ALLOWED_CURRENCIES
    min_password_length: int = 6
    demo_name: str = "Usuario Demo"
    demo_email: str = "demo@centavo.app"
    demo_password: str = "demo1234"
    demo_currency: str = "USD"

    @classmethod
    def from_env(cls) -> AuthConfig:
        data_dir = Path(os.environ.get("DATA_DIR", str(SERVICE_DIR / "data")))
        return cls(
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8001")),
            jwt_secret=os.environ.get("JWT_SECRET", "centavo-dev-secret-change-in-prod"),
            token_ttl_seconds=int(os.environ.get("TOKEN_TTL_SECONDS", str(7 * 24 * 3600))),
            data_dir=data_dir,
            db_path=data_dir / "auth.db",
        )

    def __repr__(self) -> str:
        return (
            f"AuthConfig(host={self.host!r}, port={self.port!r}, "
            f"jwt_secret='[REDACTED]', token_ttl_seconds={self.token_ttl_seconds!r}, "
            f"data_dir={str(self.data_dir)!r}, db_path={str(self.db_path)!r})"
        )
