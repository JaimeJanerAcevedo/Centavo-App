"""Persistencia aislada en SQLite para notifications-service (data/notifications.db)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def current_month_str() -> str:
    return datetime.now().strftime("%Y-%m")


def serialize_alert(row: sqlite3.Row) -> dict[str, Any]:
    """Serializa una fila de la tabla alerts al contrato JSON base del servicio."""
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "severity": row["severity"],
        "type": row["type"],
        "category": row["category"],
        "month": row["month"],
        "title": row["title"],
        "message": row["message"],
        "spent": round(float(row["spent"]), 2),
        "limit_amount": round(float(row["limit_amount"]), 2),
        "percentage": round(float(row["percentage"]), 1),
        "is_read": bool(row["is_read"]),
        "created_at": row["created_at"],
    }


def serialize_preferences(row: sqlite3.Row) -> dict[str, Any]:
    """Serializa una fila de la tabla preferences al contrato JSON base del servicio."""
    return {
        "user_id": row["user_id"],
        "warning_enabled": bool(row["warning_enabled"]),
        "exceeded_enabled": bool(row["exceeded_enabled"]),
        "digest_enabled": bool(row["digest_enabled"]),
    }


class NotificationsRepository:
    """Acceso a datos de alertas y preferencias en SQLite."""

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

    def init_db(self) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    severity TEXT NOT NULL,
                    type TEXT NOT NULL,
                    category TEXT NOT NULL,
                    month TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    spent REAL NOT NULL DEFAULT 0,
                    limit_amount REAL NOT NULL DEFAULT 0,
                    percentage REAL NOT NULL DEFAULT 0,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    user_id INTEGER PRIMARY KEY,
                    warning_enabled INTEGER NOT NULL DEFAULT 1,
                    exceeded_enabled INTEGER NOT NULL DEFAULT 1,
                    digest_enabled INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_alerts_user_month_read "
                "ON alerts(user_id, month, is_read)"
            )

    def _get_or_create_preferences_row(
        self, conn: sqlite3.Connection, user_id: int
    ) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM preferences WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            conn.execute(
                """
                INSERT INTO preferences (user_id, warning_enabled, exceeded_enabled, digest_enabled)
                VALUES (?, 1, 1, 1)
                """,
                (user_id,),
            )
            row = conn.execute(
                "SELECT * FROM preferences WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return row

    def get_or_create_preferences(self, user_id: int) -> dict[str, Any]:
        with self.connection() as conn:
            row = self._get_or_create_preferences_row(conn, user_id)
        return serialize_preferences(row)

    def update_preferences(
        self,
        *,
        user_id: int,
        warning_enabled: bool | None = None,
        exceeded_enabled: bool | None = None,
        digest_enabled: bool | None = None,
    ) -> dict[str, Any]:
        with self.connection() as conn:
            current = serialize_preferences(self._get_or_create_preferences_row(conn, user_id))
            next_warning = (
                int(current["warning_enabled"])
                if warning_enabled is None
                else int(bool(warning_enabled))
            )
            next_exceeded = (
                int(current["exceeded_enabled"])
                if exceeded_enabled is None
                else int(bool(exceeded_enabled))
            )
            next_digest = (
                int(current["digest_enabled"])
                if digest_enabled is None
                else int(bool(digest_enabled))
            )
            conn.execute(
                """
                UPDATE preferences
                SET warning_enabled = ?, exceeded_enabled = ?, digest_enabled = ?
                WHERE user_id = ?
                """,
                (next_warning, next_exceeded, next_digest, user_id),
            )
            row = conn.execute(
                "SELECT * FROM preferences WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return serialize_preferences(row)

    def list_alerts(
        self,
        *,
        user_id: int,
        unread_only: bool = False,
        month: str | None = None,
        severity: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if unread_only:
            clauses.append("is_read = 0")
        if month:
            clauses.append("month = ?")
            params.append(month.strip())
        if severity:
            clauses.append("severity = ?")
            params.append(severity.strip().lower())

        where_sql = " AND ".join(clauses)
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM alerts WHERE {where_sql} ORDER BY is_read ASC, created_at DESC, id DESC",
                params,
            ).fetchall()
            unread_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM alerts WHERE user_id = ? AND is_read = 0",
                (user_id,),
            ).fetchone()["cnt"]

        return [serialize_alert(row) for row in rows], int(unread_count)

    def upsert_alert(
        self,
        *,
        user_id: int,
        severity: str,
        alert_type: str,
        category: str,
        month: str,
        title: str,
        message: str,
        spent: float,
        limit_amount: float,
        percentage: float,
        now: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Inserta o deduplica una alerta no leída; escala warning -> exceeded si aplica."""
        timestamp = now or utc_now_iso()
        with self.connection() as conn:
            existing = conn.execute(
                """
                SELECT * FROM alerts
                WHERE user_id = ? AND month = ? AND category = ? AND severity = ? AND is_read = 0
                ORDER BY id DESC LIMIT 1
                """,
                (user_id, month, category, severity),
            ).fetchone()

            if existing:
                conn.execute(
                    """
                    UPDATE alerts
                    SET title = ?, message = ?, spent = ?, limit_amount = ?, percentage = ?, created_at = ?
                    WHERE id = ?
                    """,
                    (
                        title,
                        message,
                        round(spent, 2),
                        round(limit_amount, 2),
                        round(percentage, 1),
                        timestamp,
                        existing["id"],
                    ),
                )
                row = conn.execute("SELECT * FROM alerts WHERE id = ?", (existing["id"],)).fetchone()
                return serialize_alert(row), True

            if severity == "exceeded":
                conn.execute(
                    """
                    UPDATE alerts SET is_read = 1
                    WHERE user_id = ? AND month = ? AND category = ? AND severity = 'warning' AND is_read = 0
                    """,
                    (user_id, month, category),
                )

            cur = conn.execute(
                """
                INSERT INTO alerts
                    (user_id, severity, type, category, month, title, message, spent, limit_amount, percentage, is_read, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    user_id,
                    severity,
                    alert_type,
                    category,
                    month,
                    title,
                    message,
                    round(spent, 2),
                    round(limit_amount, 2),
                    round(percentage, 1),
                    timestamp,
                ),
            )
            row = conn.execute("SELECT * FROM alerts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return serialize_alert(row), False

    def mark_alert_read(self, *, alert_id: int, user_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            cur = conn.execute(
                "UPDATE alerts SET is_read = 1 WHERE id = ? AND user_id = ?",
                (alert_id, user_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        return serialize_alert(row) if row else None

    def mark_all_read(self, *, user_id: int) -> int:
        with self.connection() as conn:
            cur = conn.execute(
                "UPDATE alerts SET is_read = 1 WHERE user_id = ? AND is_read = 0",
                (user_id,),
            )
        return int(cur.rowcount)

    def delete_alert(self, *, alert_id: int, user_id: int) -> bool:
        with self.connection() as conn:
            cur = conn.execute(
                "DELETE FROM alerts WHERE id = ? AND user_id = ?",
                (alert_id, user_id),
            )
        return cur.rowcount > 0
