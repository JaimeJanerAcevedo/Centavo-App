"""Logging seguro para auth-service.

Garantiza que nunca se impriman contraseñas, credenciales ni tokens en texto plano.
"""

from __future__ import annotations

import re
import sys
from typing import TextIO

# Patrones para detectar y redactar tokens JWT, cabeceras Bearer y campos sensibles.
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_BEARER_PATTERN = re.compile(r"(?i)\b(Bearer)\s+([^\s,;\"']+)")
_SENSITIVE_KV_PATTERN = re.compile(
    r"(?i)\b(password|passwd|pwd|token|access_token|refresh_token|jwt|secret|authorization|salt|password_hash)"
    r"(\s*[:=]\s*)([^\s&;,\"'}]+)"
)


def sanitize_log_message(message: str) -> str:
    """Redacta credenciales y tokens en cualquier mensaje antes de emitirlo al log."""
    sanitized = _JWT_PATTERN.sub("[REDACTED_TOKEN]", message)
    sanitized = _BEARER_PATTERN.sub(r"\1 [REDACTED_TOKEN]", sanitized)
    sanitized = _SENSITIVE_KV_PATTERN.sub(r"\1\2[REDACTED]", sanitized)
    return sanitized


def safe_log(message: str, *, stream: TextIO | None = None) -> None:
    """Imprime un mensaje de log sanitizado con el prefijo del servicio."""
    target = stream if stream is not None else sys.stdout
    print(f"[auth-service] {sanitize_log_message(message)}", file=target)
