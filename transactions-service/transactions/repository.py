"""Persistencia aislada en SQLite para transactions-service (transactions-service/data/transactions.db)."""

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


def current_date_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def serialize_tx(row: sqlite3.Row) -> dict[str, Any]:
    """Serializa una fila de la tabla transactions al contrato JSON del servicio."""
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "type": row["type"],
        "amount": round(float(row["amount"]), 2),
        "description": row["description"],
        "category": row["category"],
        "auto_categorized": bool(row["auto_categorized"]),
        "date": row["date"],
        "notes": row["notes"],
        "created_at": row["created_at"],
    }


class TransactionsRepository:
    """Acceso a datos de transacciones en SQLite."""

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
                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    type TEXT NOT NULL CHECK(type IN ('expense', 'income')),
                    amount REAL NOT NULL CHECK(amount > 0),
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    auto_categorized INTEGER NOT NULL DEFAULT 0,
                    date TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions(user_id, date)"
            )

    def create_transaction(
        self,
        *,
        user_id: int,
        tx_type: str,
        amount: float,
        description: str,
        category: str,
        auto_categorized: bool,
        date: str,
        notes: str = "",
        created_at: str | None = None,
    ) -> dict[str, Any]:
        timestamp = created_at or utc_now_iso()
        with self.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO transactions
                    (user_id, type, amount, description, category, auto_categorized, date, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    tx_type,
                    round(amount, 2),
                    description,
                    category,
                    1 if auto_categorized else 0,
                    date,
                    notes,
                    timestamp,
                ),
            )
            row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return serialize_tx(row)

    def get_transaction(self, *, tx_id: int, user_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM transactions WHERE id = ? AND user_id = ?",
                (tx_id, user_id),
            ).fetchone()
        return serialize_tx(row) if row else None

    def list_transactions(
        self,
        *,
        user_id: int,
        month: str | None = None,
        date: str | None = None,
        category: str | None = None,
        tx_type: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]

        if month:
            clauses.append("substr(date, 1, 7) = ?")
            params.append(month.strip())
        if date:
            clauses.append("date = ?")
            params.append(date.strip())
        if category and category != "ALL":
            clauses.append("category = ?")
            params.append(category.strip())
        if tx_type in ("expense", "income"):
            clauses.append("type = ?")
            params.append(tx_type)
        if search:
            clauses.append(
                "(LOWER(description) LIKE ? OR LOWER(notes) LIKE ? OR LOWER(category) LIKE ?)"
            )
            pattern = f"%{search.strip().lower()}%"
            params.extend([pattern, pattern, pattern])

        where_sql = " AND ".join(clauses)
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM transactions WHERE {where_sql} ORDER BY date DESC, id DESC",
                params,
            ).fetchall()
        return [serialize_tx(row) for row in rows]

    def list_transactions_for_month(self, *, user_id: int, month: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM transactions
                WHERE user_id = ? AND substr(date, 1, 7) = ?
                ORDER BY date ASC, id ASC
                """,
                (user_id, month),
            ).fetchall()
        return [serialize_tx(row) for row in rows]

    def update_transaction(
        self,
        *,
        tx_id: int,
        user_id: int,
        tx_type: str,
        amount: float,
        description: str,
        category: str,
        auto_categorized: bool,
        date: str,
        notes: str,
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            cur = conn.execute(
                """
                UPDATE transactions
                SET type = ?, amount = ?, description = ?, category = ?,
                    auto_categorized = ?, date = ?, notes = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    tx_type,
                    round(amount, 2),
                    description,
                    category,
                    1 if auto_categorized else 0,
                    date,
                    notes,
                    tx_id,
                    user_id,
                ),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM transactions WHERE id = ? AND user_id = ?",
                (tx_id, user_id),
            ).fetchone()
        return serialize_tx(row) if row else None

    def delete_transaction(self, *, tx_id: int, user_id: int) -> bool:
        with self.connection() as conn:
            cur = conn.execute(
                "DELETE FROM transactions WHERE id = ? AND user_id = ?",
                (tx_id, user_id),
            )
        return cur.rowcount > 0
