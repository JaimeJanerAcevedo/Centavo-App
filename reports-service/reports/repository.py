"""Persistencia aislada en SQLite y almacenamiento en disco para reports-service."""

from __future__ import annotations

import calendar
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SAFE_MONTH_CHARS = re.compile(r"[^0-9A-Za-z_-]+")

CONTENT_TYPE_BY_FORMAT: dict[str, str] = {
    "json": "application/json; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def current_month_str() -> str:
    return datetime.now().strftime("%Y-%m")


def previous_month_str(month: str) -> str:
    try:
        year, mon = map(int, month.split("-"))
        if mon == 1:
            return f"{year - 1:04d}-12"
        return f"{year:04d}-{mon - 1:02d}"
    except ValueError:
        return month


def days_in_month(month: str) -> int:
    try:
        year, mon = map(int, month.split("-"))
        now = datetime.now()
        if year == now.year and mon == now.month:
            return max(1, now.day)
        return calendar.monthrange(year, mon)[1]
    except ValueError:
        return 30


def content_type_for_format(file_format: str) -> str:
    return CONTENT_TYPE_BY_FORMAT.get(file_format, "application/octet-stream")


class ReportsRepository:
    """Acceso a datos de snapshots de reportes en SQLite y archivos persistidos en disco."""

    def __init__(self, data_dir: Path, db_path: Path, files_dir: Path | None = None) -> None:
        self.data_dir = data_dir
        self.db_path = db_path
        self.files_dir = files_dir or (data_dir / "files")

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
        self.files_dir.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    month TEXT NOT NULL,
                    generated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    file_name TEXT,
                    file_format TEXT NOT NULL DEFAULT 'json',
                    file_size INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(reports)").fetchall()
            }
            if "file_name" not in existing_cols:
                conn.execute("ALTER TABLE reports ADD COLUMN file_name TEXT")
            if "file_format" not in existing_cols:
                conn.execute(
                    "ALTER TABLE reports ADD COLUMN file_format TEXT NOT NULL DEFAULT 'json'"
                )
            if "file_size" not in existing_cols:
                conn.execute("ALTER TABLE reports ADD COLUMN file_size INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_reports_user_id ON reports(user_id, id DESC)"
            )

    def _resolve_safe_file_path(self, file_name: str) -> Path | None:
        if not file_name or "/" in file_name or "\\" in file_name or ".." in file_name:
            return None
        base_dir = self.files_dir.resolve()
        candidate = (base_dir / file_name).resolve()
        if candidate.parent != base_dir:
            return None
        return candidate

    def save_report_snapshot(
        self,
        *,
        user_id: int,
        report: dict[str, Any],
        file_format: str = "json",
        file_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        """Guarda el snapshot en SQLite y escribe el archivo descargable en files_dir."""
        self.files_dir.mkdir(parents=True, exist_ok=True)
        payload_json = json.dumps(report, ensure_ascii=False)
        raw_bytes = (
            file_bytes
            if file_bytes is not None
            else json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
        )
        safe_month = _SAFE_MONTH_CHARS.sub("-", str(report["month"]))

        with self.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO reports (user_id, month, generated_at, payload_json, file_format, file_size)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    report["month"],
                    report["generated_at"],
                    payload_json,
                    file_format,
                    len(raw_bytes),
                ),
            )
            snapshot_id = int(cur.lastrowid)
            file_name = f"centavo-reporte-{safe_month}-u{user_id}-{snapshot_id}.{file_format}"
            target_path = self._resolve_safe_file_path(file_name)
            if target_path is None:
                raise ValueError("Nombre de archivo inválido para el reporte")
            target_path.write_bytes(raw_bytes)

            conn.execute(
                "UPDATE reports SET file_name = ?, file_size = ? WHERE id = ?",
                (file_name, len(raw_bytes), snapshot_id),
            )

        return {
            "snapshot_id": snapshot_id,
            "filename": file_name,
            "format": file_format,
            "content_type": content_type_for_format(file_format),
            "size_bytes": len(raw_bytes),
            "download_url": f"/reports/files/{snapshot_id}",
        }

    def list_history(self, *, user_id: int, limit: int = 24) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, month, generated_at, payload_json, file_name, file_format, file_size
                FROM reports
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()

        history: list[dict[str, Any]] = []
        for row in rows:
            payload = json.loads(row["payload_json"])
            entry: dict[str, Any] = {
                "id": row["id"],
                "month": row["month"],
                "generated_at": row["generated_at"],
                "kpis": payload.get("kpis", {}),
                "insights_count": len(payload.get("insights", [])),
            }
            if row["file_name"]:
                entry["file"] = {
                    "filename": row["file_name"],
                    "format": row["file_format"],
                    "content_type": content_type_for_format(row["file_format"]),
                    "size_bytes": int(row["file_size"]),
                    "download_url": f"/reports/files/{row['id']}",
                }
            history.append(entry)
        return history

    def list_files(self, *, user_id: int, limit: int = 24) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, month, generated_at, file_name, file_format, file_size
                FROM reports
                WHERE user_id = ? AND file_name IS NOT NULL
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()

        files: list[dict[str, Any]] = []
        for row in rows:
            target = self._resolve_safe_file_path(row["file_name"])
            exists = bool(target and target.is_file())
            files.append(
                {
                    "id": row["id"],
                    "month": row["month"],
                    "generated_at": row["generated_at"],
                    "filename": row["file_name"],
                    "format": row["file_format"],
                    "content_type": content_type_for_format(row["file_format"]),
                    "size_bytes": int(row["file_size"]),
                    "available": exists,
                    "download_url": f"/reports/files/{row['id']}",
                }
            )
        return files

    def get_report_file(self, *, user_id: int, report_id: int) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT id, month, generated_at, file_name, file_format
                FROM reports
                WHERE id = ? AND user_id = ?
                """,
                (report_id, user_id),
            ).fetchone()

        if not row or not row["file_name"]:
            return None

        target = self._resolve_safe_file_path(row["file_name"])
        if target is None or not target.is_file():
            return None

        return {
            "id": row["id"],
            "month": row["month"],
            "generated_at": row["generated_at"],
            "filename": row["file_name"],
            "format": row["file_format"],
            "content_type": content_type_for_format(row["file_format"]),
            "content": target.read_bytes(),
        }
