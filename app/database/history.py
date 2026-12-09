"""SQLite persistence for processing history, dashboard metrics, and app settings."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import sqlite3
import threading
from typing import Any, Optional
import uuid

from app.constants import DEFAULT_MAX_FILE_SIZE_MB, DEFAULT_MAX_IMAGE_PIXELS, get_app_data_dir
from app.utils.logger import get_logger

logger = get_logger("database")


@dataclass(slots=True)
class HistoryRecord:
    """Represents a single row in the processing_history table."""

    id: int
    filename: str
    original_path: str
    output_path: str
    processed_at: str
    operation_type: str
    detected_metadata_count: int
    removed_metadata_count: int
    remaining_metadata_count: int
    status: str
    job_id: str = ""
    notes: str = ""


@dataclass(slots=True)
class DashboardStats:
    """Aggregated SQLite metrics for the Dashboard."""

    total_images_processed: int
    total_metadata_fields_detected: int
    total_metadata_fields_removed: int
    total_processing_jobs: int
    verified_count: int
    failed_count: int


DEFAULT_SETTINGS: dict[str, str] = {
    "auto_backup": "true",
    "backup_dir": "",
    "default_output_dir": "",
    "preserve_color_profile": "true",
    "exiftool_path": "",
    "c2patool_path": "",
    "max_image_pixels": str(DEFAULT_MAX_IMAGE_PIXELS),
    "max_file_size_mb": str(DEFAULT_MAX_FILE_SIZE_MB),
    "batch_recursive": "true",
}


class HistoryDatabase:
    """Thread-safe SQLite manager for processing history and application settings."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path or (get_app_data_dir() / "metaclean_history.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS processing_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    original_path TEXT NOT NULL,
                    output_path TEXT NOT NULL,
                    processed_at TEXT NOT NULL,
                    operation_type TEXT NOT NULL,
                    detected_metadata_count INTEGER NOT NULL DEFAULT 0,
                    removed_metadata_count INTEGER NOT NULL DEFAULT 0,
                    remaining_metadata_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    job_id TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_history_processed_at
                ON processing_history(processed_at DESC)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
                    (key, value),
                )
            conn.commit()

    def add_record(
        self,
        filename: str,
        original_path: str,
        output_path: str,
        operation_type: str,
        detected_metadata_count: int,
        removed_metadata_count: int,
        remaining_metadata_count: int,
        status: str,
        job_id: Optional[str] = None,
        notes: str = "",
        processed_at: Optional[str] = None,
    ) -> int:
        """Insert a processing record and return its row ID."""
        timestamp = processed_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        effective_job_id = job_id or str(uuid.uuid4())
        with self._lock, self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO processing_history (
                    filename, original_path, output_path, processed_at,
                    operation_type, detected_metadata_count,
                    removed_metadata_count, remaining_metadata_count,
                    status, job_id, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    original_path,
                    output_path,
                    timestamp,
                    operation_type,
                    max(0, int(detected_metadata_count)),
                    max(0, int(removed_metadata_count)),
                    max(0, int(remaining_metadata_count)),
                    status,
                    effective_job_id,
                    notes,
                ),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)

    def list_records(
        self,
        limit: Optional[int] = None,
        search_query: str = "",
        status_filter: str = "All",
    ) -> list[HistoryRecord]:
        """Return history records ordered newest first."""
        clauses: list[str] = []
        params: list[Any] = []
        if search_query.strip():
            like = f"%{search_query.strip()}%"
            clauses.append(
                "(filename LIKE ? OR original_path LIKE ? OR output_path LIKE ? OR operation_type LIKE ?)"
            )
            params.extend([like, like, like, like])
        if status_filter and status_filter != "All":
            clauses.append("status = ?")
            params.append(status_filter)

        sql = "SELECT * FROM processing_history"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC"
        if limit is not None and limit > 0:
            sql += " LIMIT ?"
            params.append(limit)

        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            HistoryRecord(
                id=row["id"],
                filename=row["filename"],
                original_path=row["original_path"],
                output_path=row["output_path"],
                processed_at=row["processed_at"],
                operation_type=row["operation_type"],
                detected_metadata_count=row["detected_metadata_count"],
                removed_metadata_count=row["removed_metadata_count"],
                remaining_metadata_count=row["remaining_metadata_count"],
                status=row["status"],
                job_id=row["job_id"],
                notes=row["notes"],
            )
            for row in rows
        ]

    def delete_records(self, record_ids: list[int]) -> int:
        """Delete specific history records by ID."""
        if not record_ids:
            return 0
        placeholders = ",".join("?" for _ in record_ids)
        with self._lock, self._connect() as conn:
            cursor = conn.execute(
                f"DELETE FROM processing_history WHERE id IN ({placeholders})",
                record_ids,
            )
            conn.commit()
            return int(cursor.rowcount)

    def clear_history(self) -> int:
        """Delete all processing history rows."""
        with self._lock, self._connect() as conn:
            cursor = conn.execute("DELETE FROM processing_history")
            conn.commit()
            return int(cursor.rowcount)

    def get_dashboard_stats(self) -> DashboardStats:
        """Compute aggregate statistics directly from SQLite."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_images,
                    COALESCE(SUM(detected_metadata_count), 0) AS total_detected,
                    COALESCE(SUM(removed_metadata_count), 0) AS total_removed,
                    COUNT(DISTINCT NULLIF(job_id, '')) AS total_jobs,
                    COALESCE(SUM(CASE WHEN status LIKE 'Verified%' THEN 1 ELSE 0 END), 0) AS verified_cnt,
                    COALESCE(SUM(CASE WHEN status = 'Failed' THEN 1 ELSE 0 END), 0) AS failed_cnt
                FROM processing_history
                """
            ).fetchone()
        return DashboardStats(
            total_images_processed=int(row["total_images"]),
            total_metadata_fields_detected=int(row["total_detected"]),
            total_metadata_fields_removed=int(row["total_removed"]),
            total_processing_jobs=int(row["total_jobs"]),
            verified_count=int(row["verified_cnt"]),
            failed_count=int(row["failed_cnt"]),
        )

    def get_setting(self, key: str, default: str = "") -> str:
        """Retrieve a persisted application setting."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?", (key,)
            ).fetchone()
        if row is not None:
            return str(row["value"])
        return DEFAULT_SETTINGS.get(key, default)

    def get_bool_setting(self, key: str, default: bool = False) -> bool:
        """Retrieve a boolean setting."""
        raw = self.get_setting(key, "true" if default else "false").strip().lower()
        return raw in ("1", "true", "yes", "on")

    def get_int_setting(self, key: str, default: int = 0) -> int:
        """Retrieve an integer setting safely."""
        try:
            return int(self.get_setting(key, str(default)))
        except (TypeError, ValueError):
            return default

    def set_setting(self, key: str, value: Any) -> None:
        """Persist an application setting."""
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            conn.commit()

    def get_all_settings(self) -> dict[str, str]:
        """Return all stored settings merged with defaults."""
        merged = dict(DEFAULT_SETTINGS)
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
        for row in rows:
            merged[str(row["key"])] = str(row["value"])
        return merged
