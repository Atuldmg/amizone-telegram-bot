"""Local SQLite database storage for AmizoneAuditor.

Tracks tab state, content SHA-256 hashes, cleaned visible text,
and timestamps to support reliable change detection across runs.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_DB_PATH = "amizone_tabs.db"


class Database:
    """SQLite wrapper for managing Amizone tab snapshot history."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path).resolve()
        self.init_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Create a connection with sqlite3.Row factory enabled and WAL mode."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        return conn

    def init_db(self) -> None:
        """Initialize database schema if it doesn't already exist."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS tabs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tab_name TEXT UNIQUE NOT NULL,
                    url TEXT,
                    content_hash TEXT NOT NULL,
                    clean_text TEXT NOT NULL,
                    last_checked TIMESTAMP NOT NULL
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_tabs_name ON tabs(tab_name)"
            )

            # Table for tracking seen alerts across runs to prevent repetitive alerts
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS seen_alerts (
                    alert_hash TEXT PRIMARY KEY,
                    tab_name TEXT NOT NULL,
                    alert_text TEXT NOT NULL,
                    first_seen TIMESTAMP NOT NULL,
                    last_seen TIMESTAMP NOT NULL
                )
                """
            )

            # Table for tracking structured course attendance and internal marks
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS courses (
                    course_code TEXT PRIMARY KEY,
                    course_name TEXT NOT NULL,
                    attended INTEGER DEFAULT 0,
                    total INTEGER DEFAULT 0,
                    percentage REAL DEFAULT 0.0,
                    internal_marks REAL,
                    internal_max REAL,
                    last_updated TIMESTAMP NOT NULL
                )
                """
            )

            # Table for tracking bot runtime state (such as pinned dashboard message IDs)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_state (
                    state_key TEXT PRIMARY KEY,
                    state_val TEXT NOT NULL,
                    updated_at TIMESTAMP NOT NULL
                )
                """
            )
            conn.commit()

    def get_state(self, key: str) -> Optional[str]:
        """Retrieve a stored state string value."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT state_val FROM bot_state WHERE state_key = ?", (key,))
            row = cursor.fetchone()
            return row["state_val"] if row else None

    def set_state(self, key: str, val: str) -> None:
        """Store or update a state string value with automatic retry on database lock."""
        import time
        now = datetime.now(timezone.utc).isoformat()
        for attempt in range(5):
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        INSERT INTO bot_state (state_key, state_val, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(state_key) DO UPDATE SET
                            state_val = excluded.state_val,
                            updated_at = excluded.updated_at
                        """,
                        (key, str(val), now),
                    )
                    conn.commit()
                return
            except sqlite3.OperationalError as e:
                if ("locked" in str(e).lower() or "busy" in str(e).lower()) and attempt < 4:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise

    def is_alert_seen(self, alert_text: str) -> bool:
        """Check if an identical alert has been reported previously."""
        import hashlib
        alert_hash = hashlib.sha256(alert_text.strip().encode("utf-8")).hexdigest()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT 1 FROM seen_alerts WHERE alert_hash = ?", (alert_hash,)
            )
            return cursor.fetchone() is not None

    def mark_alert_seen(self, tab_name: str, alert_text: str) -> None:
        """Record an alert as seen."""
        import hashlib
        alert_hash = hashlib.sha256(alert_text.strip().encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO seen_alerts (alert_hash, tab_name, alert_text, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(alert_hash) DO UPDATE SET last_seen = excluded.last_seen
                """,
                (alert_hash, tab_name, alert_text.strip(), now, now),
            )
            conn.commit()

    def get_course(self, course_code: str) -> Optional[Dict[str, Any]]:
        """Retrieve stored snapshot for a specific course."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT course_code, course_name, attended, total, percentage, internal_marks, internal_max FROM courses WHERE course_code = ?",
                (course_code,),
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_all_courses(self) -> List[Dict[str, Any]]:
        """Retrieve all currently tracked course records."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT course_code, course_name, attended, total, percentage, internal_marks, internal_max FROM courses ORDER BY course_code ASC"
            )
            return [dict(row) for row in cursor.fetchall()]

    def upsert_course(
        self,
        course_code: str,
        course_name: str,
        attended: int,
        total: int,
        percentage: float,
        internal_marks: Optional[float] = None,
        internal_max: Optional[float] = None,
    ) -> None:
        """Save or update structured course data with automatic retry on database lock."""
        import time
        now = datetime.now(timezone.utc).isoformat()
        for attempt in range(5):
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        INSERT INTO courses (course_code, course_name, attended, total, percentage, internal_marks, internal_max, last_updated)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(course_code) DO UPDATE SET
                            course_name = excluded.course_name,
                            attended = excluded.attended,
                            total = excluded.total,
                            percentage = excluded.percentage,
                            internal_marks = excluded.internal_marks,
                            internal_max = excluded.internal_max,
                            last_updated = excluded.last_updated
                        """,
                        (course_code, course_name, attended, total, percentage, internal_marks, internal_max, now),
                    )
                    conn.commit()
                return
            except sqlite3.OperationalError as e:
                if ("locked" in str(e).lower() or "busy" in str(e).lower()) and attempt < 4:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise

    def get_tab(self, tab_name: str) -> Optional[Dict[str, Any]]:
        """Retrieve the existing snapshot for a specific tab.

        Returns:
            Dict containing tab data or None if tab is not found.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT tab_name, url, content_hash, clean_text, last_checked FROM tabs WHERE tab_name = ?",
                (tab_name,),
            )
            row = cursor.fetchone()
            if row:
                return dict(row)
            return None

    def upsert_tab(
        self,
        tab_name: str,
        url: str,
        content_hash: str,
        clean_text: str,
        checked_at: Optional[datetime] = None,
    ) -> None:
        """Insert or update a tab record with the latest content hash and clean text."""
        import time
        timestamp = (checked_at or datetime.now(timezone.utc)).isoformat()
        for attempt in range(5):
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        INSERT INTO tabs (tab_name, url, content_hash, clean_text, last_checked)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(tab_name) DO UPDATE SET
                            url = excluded.url,
                            content_hash = excluded.content_hash,
                            clean_text = excluded.clean_text,
                            last_checked = excluded.last_checked
                        """,
                        (tab_name, url, content_hash, clean_text, timestamp),
                    )
                    conn.commit()
                return
            except sqlite3.OperationalError as e:
                if ("locked" in str(e).lower() or "busy" in str(e).lower()) and attempt < 4:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise

    def get_all_tabs(self) -> List[Dict[str, Any]]:
        """Retrieve all currently tracked tab records."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT tab_name, url, content_hash, clean_text, last_checked FROM tabs ORDER BY tab_name ASC"
            )
            return [dict(row) for row in cursor.fetchall()]

    def clear_all(self) -> None:
        """Clear all stored tab snapshots (useful for resetting baseline)."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM tabs")
            conn.commit()
