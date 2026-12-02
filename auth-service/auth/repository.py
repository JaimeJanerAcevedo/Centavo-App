"""Persistencia aislada en SQLite para auth-service (auth-service/data/auth.db)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .passwords import hash_password


class DuplicateEmailError(Exception):
    """Se lanza cuando se intenta registrar un correo electrónico ya existente."""


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def serialize_user(row: sqlite3.Row) -> dict[str, Any]:
    """Serializa únicamente los campos públicos del usuario (nunca hash ni salt)."""
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "currency": row["currency"],
        "created_at": row["created_at"],
    }


class AuthRepository:
    """Acceso a datos de usuarios en SQLite."""

    def __init__(self, data_dir: Path, db_path: Path) -> None:
        self.data_dir = data_dir
        self.db_path = db_path

    def get_conn(self) -> sqlite3.Connection:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Abre una conexión SQLite, gestiona la transacción y la cierra siempre al salir."""
        conn = self.get_conn()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_db(
        self,
        *,
        demo_name: str = "Usuario Demo",
        demo_email: str = "demo@centavo.app",
        demo_password: str = "demo1234",
        demo_currency: str = "USD",
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    created_at TEXT NOT NULL
                )
                """
            )
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ?", (demo_email,)
            ).fetchone()
            if not existing:
                pwd_hash, salt = hash_password(demo_password)
                conn.execute(
                    """
                    INSERT INTO users (name, email, password_hash, salt, currency, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (demo_name, demo_email, pwd_hash, salt, demo_currency, utc_now_iso()),
                )

    def create_user(
        self,
        *,
        name: str,
        email: str,
        password_hash: str,
        salt: str,
        currency: str,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        timestamp = created_at or utc_now_iso()
        try:
            with self.connection() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO users (name, email, password_hash, salt, currency, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (name, email, password_hash, salt, currency, timestamp),
                )
                row = conn.execute(
                    "SELECT * FROM users WHERE id = ?", (cur.lastrowid,)
                ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise DuplicateEmailError("Ya existe una cuenta con ese correo") from exc

        return serialize_user(row)

    def get_user_record_by_email(self, email: str) -> sqlite3.Row | None:
        """Obtiene el registro completo por correo únicamente para autenticación interna."""
        with self.connection() as conn:
            return conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        """Obtiene el usuario serializado (sin credenciales) por su identificador."""
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return serialize_user(row) if row else None

    def update_user_profile(
        self,
        *,
        user_id: int,
        name: str,
        currency: str,
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE users SET name = ?, currency = ? WHERE id = ?",
                (name, currency, user_id),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return serialize_user(row) if row else None
