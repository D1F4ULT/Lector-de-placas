from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from .config import DB_PATH


class DatabaseManager:
    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._create_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _create_schema(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS vehicle_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plate TEXT NOT NULL,
                    normalized_plate TEXT NOT NULL,
                    vehicle_kind TEXT NOT NULL,
                    service_type TEXT NOT NULL,
                    detection_source TEXT NOT NULL,
                    confidence REAL DEFAULT 0,
                    captured_at TEXT NOT NULL,
                    notes TEXT DEFAULT '',
                    image_path TEXT DEFAULT '',
                    raw_text TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_vehicle_entries_captured_at
                ON vehicle_entries (captured_at DESC)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_vehicle_entries_normalized_plate
                ON vehicle_entries (normalized_plate)
                """
            )

    def add_entry(self, payload: dict[str, Any]) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO vehicle_entries (
                    plate,
                    normalized_plate,
                    vehicle_kind,
                    service_type,
                    detection_source,
                    confidence,
                    captured_at,
                    notes,
                    image_path,
                    raw_text
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["plate"],
                    payload["normalized_plate"],
                    payload["vehicle_kind"],
                    payload["service_type"],
                    payload["detection_source"],
                    payload.get("confidence", 0),
                    payload["captured_at"],
                    payload.get("notes", ""),
                    payload.get("image_path", ""),
                    payload.get("raw_text", ""),
                ),
            )
            return int(cursor.lastrowid)

    def get_recent_entries(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM vehicle_entries
                ORDER BY captured_at DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_entries_between(
        self,
        start_at: str,
        end_at: str,
        plate_query: str = "",
    ) -> list[dict[str, Any]]:
        normalized = plate_query.strip().upper()
        sql = """
            SELECT *
            FROM vehicle_entries
            WHERE captured_at BETWEEN ? AND ?
        """
        params: list[Any] = [start_at, end_at]

        if normalized:
            sql += " AND normalized_plate LIKE ?"
            params.append(f"%{normalized}%")

        sql += " ORDER BY captured_at DESC, id DESC"

        with self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
