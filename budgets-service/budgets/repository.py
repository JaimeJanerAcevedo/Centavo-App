"""Persistencia aislada en SQLite para budgets-service (budgets-service/data/budgets.db)."""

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


def serialize_budget(row: sqlite3.Row) -> dict[str, Any]:
    """Serializa una fila de la tabla budgets al contrato JSON base del servicio."""
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "category": row["category"],
        "month": row["month"],
        "period": row["period"],
        "limit_amount": round(float(row["limit_amount"]), 2),
        "alert_threshold": float(row["alert_threshold"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class BudgetsRepository:
    """Acceso a datos de presupuestos en SQLite."""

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
                CREATE TABLE IF NOT EXISTS budgets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    month TEXT NOT NULL,
                    period TEXT NOT NULL DEFAULT 'monthly',
                    limit_amount REAL NOT NULL CHECK(limit_amount > 0),
                    alert_threshold REAL NOT NULL DEFAULT 0.8,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, category, month)
                )
                """
            )
            columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(budgets)").fetchall()
            }
            if "period" not in columns:
                conn.execute(
                    "ALTER TABLE budgets ADD COLUMN period TEXT NOT NULL DEFAULT 'monthly'"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_budgets_user_month ON budgets(user_id, month)"
            )

    def upsert_budget(
        self,
        *,
        user_id: int,
        category: str,
        month: str,
        period: str,
        limit_amount: float,
        alert_threshold: float,
        now: str | None = None,
    ) -> dict[str, Any]:
        timestamp = now or utc_now_iso()
        rounded_limit = round(limit_amount, 2)
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT id FROM budgets WHERE user_id = ? AND category = ? AND month = ?",
                (user_id, category, month),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE budgets
                    SET period = ?, limit_amount = ?, alert_threshold = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (period, rounded_limit, alert_threshold, timestamp, existing["id"]),
                )
                budget_id = existing["id"]
            else:
                cur = conn.execute(
                    """
                    INSERT INTO budgets
                        (user_id, category, month, period, limit_amount, alert_threshold, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        category,
                        month,
                        period,
                        rounded_limit,
                        alert_threshold,
                        timestamp,
                        timestamp,
                    ),
                )
                budget_id = cur.lastrowid
            row = conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()
        return serialize_budget(row)

    def get_budget(self, *, budget_id: int, user_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM budgets WHERE id = ? AND user_id = ?",
                (budget_id, user_id),
            ).fetchone()
        return serialize_budget(row) if row else None

    def list_budgets(
        self,
        *,
        user_id: int,
        month: str | None = None,
        category: str | None = None,
        period: str | None = None,
        include_total_for_category: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]

        if month:
            clauses.append("month = ?")
            params.append(month.strip())
        if category and category != "ALL":
            if include_total_for_category:
                clauses.append("(category = ? OR category = 'TOTAL')")
            else:
                clauses.append("category = ?")
            params.append(category.strip())
        if period:
            clauses.append("period = ?")
            params.append(period.strip().lower())

        where_sql = " AND ".join(clauses)
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM budgets
                WHERE {where_sql}
                ORDER BY CASE WHEN category = 'TOTAL' THEN 0 ELSE 1 END, category ASC
                """,
                params,
            ).fetchall()
        return [serialize_budget(row) for row in rows]

    def update_budget(
        self,
        *,
        budget_id: int,
        user_id: int,
        limit_amount: float,
        alert_threshold: float,
        period: str,
        updated_at: str | None = None,
    ) -> dict[str, Any] | None:
        timestamp = updated_at or utc_now_iso()
        with self.connection() as conn:
            cur = conn.execute(
                """
                UPDATE budgets
                SET limit_amount = ?, alert_threshold = ?, period = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (round(limit_amount, 2), alert_threshold, period, timestamp, budget_id, user_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM budgets WHERE id = ? AND user_id = ?",
                (budget_id, user_id),
            ).fetchone()
        return serialize_budget(row) if row else None

    def delete_budget(self, *, budget_id: int, user_id: int) -> bool:
        with self.connection() as conn:
            cur = conn.execute(
                "DELETE FROM budgets WHERE id = ? AND user_id = ?",
                (budget_id, user_id),
            )
        return cur.rowcount > 0
