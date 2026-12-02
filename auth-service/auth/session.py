"""Módulo central único de gestión y validación de sesiones (JWT HS256).

Según AGENTS.md, toda validación de sesión del servicio debe pasar exclusivamente
por este módulo central (`SessionManager.validate_session`).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


@dataclass(frozen=True)
class SessionValidationResult:
    """Resultado de la validación central de sesión."""

    valid: bool
    user: dict[str, Any] | None = None
    claims: dict[str, Any] | None = None
    error: str | None = None

    def __repr__(self) -> str:
        user_id = self.user["id"] if self.user else None
        return f"SessionValidationResult(valid={self.valid!r}, user_id={user_id!r}, error={self.error!r})"


class SessionManager:
    """Único punto central para emitir y validar tokens/sesiones JWT (HS256)."""

    def __init__(
        self,
        *,
        jwt_secret: str,
        token_ttl_seconds: int,
        user_lookup: Callable[[int], dict[str, Any] | None],
    ) -> None:
        self._jwt_secret = jwt_secret
        self._token_ttl_seconds = token_ttl_seconds
        self._user_lookup = user_lookup

    @staticmethod
    def extract_bearer_token(auth_header: str | None) -> str | None:
        """Extrae el token de una cabecera Authorization: Bearer <token>."""
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        token = auth_header[7:].strip()
        return token or None

    def create_token(self, payload: dict[str, Any], *, now: int | None = None) -> str:
        """Firma y emite un token JWT HS256 con marcas iat y exp."""
        issued_at = int(time.time()) if now is None else int(now)
        header = {"alg": "HS256", "typ": "JWT"}
        body = {
            **payload,
            "iat": issued_at,
            "exp": issued_at + self._token_ttl_seconds,
        }
        header_b64 = b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        body_b64 = b64url_encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
        signing_input = f"{header_b64}.{body_b64}".encode("ascii")
        sig = hmac.new(
            self._jwt_secret.encode("utf-8"),
            signing_input,
            hashlib.sha256,
        ).digest()
        return f"{header_b64}.{body_b64}.{b64url_encode(sig)}"

    def issue_session_token(self, user: dict[str, Any], *, now: int | None = None) -> str:
        """Emite un token de sesión con los claims estándar del usuario."""
        return self.create_token(
            {
                "sub": user["id"],
                "email": user["email"],
                "name": user["name"],
            },
            now=now,
        )

    def verify_token(self, token: str, *, now: int | None = None) -> dict[str, Any] | None:
        """Verifica estructura, algoritmo HS256, firma HMAC-SHA256 y expiración de un JWT."""
        if not token or not isinstance(token, str):
            return None
        try:
            parts = token.split(".")
            if len(parts) != 3:
                return None
            header_b64, body_b64, sig_b64 = parts

            header = json.loads(b64url_decode(header_b64).decode("utf-8"))
            if not isinstance(header, dict) or header.get("alg") != "HS256" or header.get("typ") != "JWT":
                return None

            signing_input = f"{header_b64}.{body_b64}".encode("ascii")
            expected_sig = hmac.new(
                self._jwt_secret.encode("utf-8"),
                signing_input,
                hashlib.sha256,
            ).digest()
            actual_sig = b64url_decode(sig_b64)
            if not hmac.compare_digest(expected_sig, actual_sig):
                return None

            payload = json.loads(b64url_decode(body_b64).decode("utf-8"))
            if not isinstance(payload, dict):
                return None

            exp = payload.get("exp")
            current_ts = int(time.time()) if now is None else int(now)
            if not isinstance(exp, (int, float)) or isinstance(exp, bool) or exp < current_ts:
                return None

            return payload
        except (ValueError, KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
            return None

    def validate_session(
        self,
        auth_header: str | None,
        *,
        now: int | None = None,
    ) -> SessionValidationResult:
        """Valida integralmente una sesión a partir de la cabecera Authorization."""
        token = self.extract_bearer_token(auth_header)
        if not token:
            return SessionValidationResult(valid=False, error="Token inválido o expirado")

        payload = self.verify_token(token, now=now)
        if not payload or "sub" not in payload:
            return SessionValidationResult(valid=False, error="Token inválido o expirado")

        sub = payload["sub"]
        if isinstance(sub, bool) or not isinstance(sub, int):
            return SessionValidationResult(valid=False, error="Token inválido o expirado")

        user = self._user_lookup(sub)
        if not user:
            return SessionValidationResult(valid=False, error="Token inválido o expirado")

        return SessionValidationResult(valid=True, user=user, claims=payload)
