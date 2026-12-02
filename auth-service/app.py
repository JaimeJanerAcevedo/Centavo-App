"""Centavo - auth-service (Port 8001).

Microservicio independiente de autenticación:
- Registro e inicio de sesión de usuarios individuales.
- Hash seguro de contraseñas con PBKDF2-HMAC-SHA256 + salt aleatorio.
- Emisión y verificación de tokens JWT (HS256) mediante módulo central de sesiones.
- Persistencia local aislada en SQLite (auth-service/data/auth.db).
"""

from __future__ import annotations

import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

SERVICE_DIR = Path(__file__).resolve().parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from auth import (
    AuthConfig,
    AuthRepository,
    AuthService,
    SessionManager,
    create_auth_handler,
    hash_password,
    safe_log,
    serialize_user,
    utc_now_iso,
)

CONFIG = AuthConfig.from_env()
PORT = CONFIG.port
HOST = CONFIG.host
JWT_SECRET = CONFIG.jwt_secret
TOKEN_TTL_SECONDS = CONFIG.token_ttl_seconds
DATA_DIR = CONFIG.data_dir
DB_PATH = CONFIG.db_path


def build_auth_service(config: AuthConfig | None = None) -> AuthService:
    """Construye el grafo de dependencias de auth-service con validación central de sesión."""
    cfg = config or AuthConfig.from_env()
    repository = AuthRepository(data_dir=cfg.data_dir, db_path=cfg.db_path)
    sessions = SessionManager(
        jwt_secret=cfg.jwt_secret,
        token_ttl_seconds=cfg.token_ttl_seconds,
        user_lookup=repository.get_user_by_id,
    )
    return AuthService(config=cfg, repository=repository, sessions=sessions)


_DEFAULT_SERVICE = build_auth_service(CONFIG)
AuthHandler = create_auth_handler(_DEFAULT_SERVICE)


def init_db() -> None:
    _DEFAULT_SERVICE.initialize()


def create_jwt(payload: dict[str, Any]) -> str:
    return _DEFAULT_SERVICE.sessions.create_token(payload)


def verify_jwt(token: str) -> dict[str, Any] | None:
    return _DEFAULT_SERVICE.sessions.verify_token(token)


def create_server(config: AuthConfig | None = None) -> tuple[ThreadingHTTPServer, AuthService]:
    """Inicializa la base de datos y crea el servidor HTTP listo para atender solicitudes."""
    cfg = config or AuthConfig.from_env()
    service = build_auth_service(cfg)
    service.initialize()
    handler_cls = create_auth_handler(service)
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
    "CONFIG",
    "DATA_DIR",
    "DB_PATH",
    "HOST",
    "JWT_SECRET",
    "PORT",
    "TOKEN_TTL_SECONDS",
    "AuthHandler",
    "build_auth_service",
    "create_jwt",
    "create_server",
    "hash_password",
    "init_db",
    "main",
    "serialize_user",
    "utc_now_iso",
    "verify_jwt",
]


if __name__ == "__main__":
    main()
