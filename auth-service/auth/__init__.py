"""Paquete base modular de autenticación para Centavo auth-service."""

from .config import ALLOWED_CURRENCIES, AuthConfig
from .handler import AuthHandler, create_auth_handler
from .logging_utils import safe_log, sanitize_log_message
from .passwords import (
    PBKDF2_ALGORITHM,
    PBKDF2_ITERATIONS,
    SALT_BYTES,
    hash_password,
    verify_password,
)
from .repository import AuthRepository, DuplicateEmailError, serialize_user, utc_now_iso
from .service import AuthService, ServiceResponse
from .session import SessionManager, SessionValidationResult

__all__ = [
    "ALLOWED_CURRENCIES",
    "PBKDF2_ALGORITHM",
    "PBKDF2_ITERATIONS",
    "SALT_BYTES",
    "AuthConfig",
    "AuthHandler",
    "AuthRepository",
    "AuthService",
    "DuplicateEmailError",
    "ServiceResponse",
    "SessionManager",
    "SessionValidationResult",
    "create_auth_handler",
    "hash_password",
    "safe_log",
    "sanitize_log_message",
    "serialize_user",
    "utc_now_iso",
    "verify_password",
]
