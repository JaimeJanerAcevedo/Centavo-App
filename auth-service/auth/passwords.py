"""Hashing y verificación de contraseñas para auth-service.

Preserva intacta la lógica existente definida en el servicio (PBKDF2-HMAC-SHA256,
120,000 iteraciones y salt aleatorio de 16 bytes) para cumplir con AGENTS.md y
mantener compatibilidad con los hashes persistidos en SQLite.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

PBKDF2_ALGORITHM = "sha256"
PBKDF2_ITERATIONS = 120_000
SALT_BYTES = 16


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Deriva el hash de una contraseña usando PBKDF2-HMAC-SHA256 + salt aleatorio."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(SALT_BYTES)
    dk = hashlib.pbkdf2_hmac(PBKDF2_ALGORITHM, password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return dk.hex(), salt.hex()


def verify_password(password: str, stored_hash: str, salt_hex: str) -> bool:
    """Compara una contraseña en texto plano contra el hash almacenado en tiempo constante."""
    if not password or not stored_hash or not salt_hex:
        return False
    try:
        computed_hash, _ = hash_password(password, salt_hex)
    except ValueError:
        return False
    return hmac.compare_digest(computed_hash, stored_hash)
