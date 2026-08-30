"""SQLite persistence helpers shared by the API and GIS modules."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

DB_PATH = os.getenv("TERRA_LENS_DB", os.path.join(os.path.dirname(__file__), "terra_lens.db"))


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
    finally:
        connection.close()


def init_db() -> None:
    """Create the record and audit tables when the application starts."""
    with get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS land_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL DEFAULT '',
                village TEXT NOT NULL DEFAULT '',
                tehsil TEXT NOT NULL DEFAULT '',
                district TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                verified_by TEXT,
                notes TEXT,
                latitude REAL,
                longitude REAL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id INTEGER,
                action TEXT NOT NULL,
                details TEXT,
                performed_by TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        connection.commit()


def _record_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def get_all_records(limit: int = 1000) -> list[dict[str, Any]]:
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM land_records ORDER BY id DESC LIMIT ?", (max(1, min(limit, 5000)),)
        ).fetchall()
    return [dict(row) for row in rows]


def get_record(record_id: int) -> dict[str, Any] | None:
    with get_connection() as connection:
        row = connection.execute("SELECT * FROM land_records WHERE id = ?", (record_id,)).fetchone()
    return _record_dict(row)


def get_records(status: str | None = None, district: str | None = None) -> list[dict[str, Any]]:
    clauses: list[str] = []
    values: list[str] = []
    if status:
        clauses.append("status = ?")
        values.append(status)
    if district:
        clauses.append("district = ?")
        values.append(district)
    query = "SELECT * FROM land_records"
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id DESC"
    with get_connection() as connection:
        rows = connection.execute(query, values).fetchall()
    return [dict(row) for row in rows]


def update_record_status(record_id: int, status: str, verified_by: str | None, notes: str | None) -> dict[str, Any] | None:
    timestamp = datetime.now(timezone.utc).isoformat()
    with get_connection() as connection:
        cursor = connection.execute(
            """UPDATE land_records
               SET status = ?, verified_by = ?, notes = ?, updated_at = ?
               WHERE id = ?""",
            (status, verified_by, notes, timestamp, record_id),
        )
        if cursor.rowcount == 0:
            return None
        connection.commit()
        row = connection.execute("SELECT * FROM land_records WHERE id = ?", (record_id,)).fetchone()
    return _record_dict(row)


def save_coordinates(record_id: int, latitude: float, longitude: float) -> bool:
    with get_connection() as connection:
        cursor = connection.execute(
            "UPDATE land_records SET latitude = ?, longitude = ?, updated_at = ? WHERE id = ?",
            (latitude, longitude, datetime.now(timezone.utc).isoformat(), record_id),
        )
        connection.commit()
    return cursor.rowcount > 0


def get_dashboard_stats() -> dict[str, int]:
    with get_connection() as connection:
        total = connection.execute("SELECT COUNT(*) FROM land_records").fetchone()[0]
        verified = connection.execute("SELECT COUNT(*) FROM land_records WHERE status = 'verified'").fetchone()[0]
        pending = connection.execute("SELECT COUNT(*) FROM land_records WHERE status = 'pending'").fetchone()[0]
        rejected = connection.execute("SELECT COUNT(*) FROM land_records WHERE status = 'rejected'").fetchone()[0]
    return {"total": total, "verified": verified, "pending": pending, "rejected": rejected}


def log_audit(record_id: int | None, action: str, details: str = "", performed_by: str | None = None) -> None:
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO audit_log (record_id, action, details, performed_by) VALUES (?, ?, ?, ?)",
            (record_id, action, details, performed_by),
        )
        connection.commit()


def get_audit_log(limit: int = 200) -> list[dict[str, Any]]:
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (max(1, min(limit, 1000)),)
        ).fetchall()
    return [dict(row) for row in rows]
