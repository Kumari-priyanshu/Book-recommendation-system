"""Persistent SQLite cache for external book metadata enrichment.

Stores validated records fetched from Open Library (primary) and Google Books
(optional fallback) so the backend never hits external APIs on every page load
and never loses cached entries across restarts.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional, Sequence


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return None if dt is None else dt.isoformat()


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


class MetadataCache:
    """Thread-safe SQLite metadata cache with per-status retry policies."""

    def __init__(
        self,
        db_path: Path,
        *,
        missing_retry_days: int = 7,
        partial_retry_days: int = 3,
        failed_retry_hours: int = 6,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.missing_retry_days = missing_retry_days
        self.partial_retry_days = partial_retry_days
        self.failed_retry_hours = failed_retry_hours

        self._lock = Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS book_metadata_cache (
                    book_id INTEGER PRIMARY KEY,
                    status TEXT NOT NULL,
                    source TEXT,
                    metadata_json TEXT,
                    last_error TEXT,
                    attempts INTEGER NOT NULL DEFAULT 1,
                    fetched_at TEXT NOT NULL,
                    retry_after TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_metadata_status
                    ON book_metadata_cache(status);
                """
            )
            self._conn.commit()

    def _row_to_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        meta: Dict[str, Any] = {}
        if row["metadata_json"]:
            try:
                parsed = json.loads(row["metadata_json"])
                if isinstance(parsed, dict):
                    meta = parsed
            except json.JSONDecodeError:
                meta = {}
        return {
            "book_id": int(row["book_id"]),
            "status": row["status"],
            "source": row["source"],
            "metadata": meta,
            "last_error": row["last_error"],
            "attempts": int(row["attempts"]),
            "fetched_at": row["fetched_at"],
            "retry_after": row["retry_after"],
        }

    def get(self, book_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM book_metadata_cache WHERE book_id = ?",
                (int(book_id),),
            ).fetchone()
            return None if row is None else self._row_to_dict(row)

    def get_many(self, book_ids: Sequence[int]) -> Dict[int, Dict[str, Any]]:
        clean_ids = sorted({int(bid) for bid in book_ids if bid is not None})
        if not clean_ids:
            return {}
        placeholders = ",".join("?" for _ in clean_ids)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM book_metadata_cache WHERE book_id IN ({placeholders})",
                clean_ids,
            ).fetchall()
            return {int(row["book_id"]): self._row_to_dict(row) for row in rows}

    def is_fresh(self, entry: Optional[Dict[str, Any]], *, now: Optional[datetime] = None) -> bool:
        """Return True if cached entry does not yet need re-fetching."""
        if entry is None:
            return False
        if entry["status"] == "enriched":
            return True
        retry_dt = _parse_iso(entry.get("retry_after"))
        if retry_dt is None:
            return False
        return (now or _utc_now()) < retry_dt

    def _compute_retry_after(self, status: str, now: datetime) -> Optional[str]:
        if status == "enriched":
            return None
        if status == "partial":
            return _iso(now + timedelta(days=self.partial_retry_days))
        if status == "missing":
            return _iso(now + timedelta(days=self.missing_retry_days))
        # failed (network/API outage)
        return _iso(now + timedelta(hours=self.failed_retry_hours))

    def upsert(
        self,
        book_id: int,
        *,
        status: str,
        source: Optional[str],
        metadata: Optional[Dict[str, Any]] = None,
        last_error: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = _utc_now()
        retry_after = self._compute_retry_after(status, now)
        payload = json.dumps(metadata) if metadata else None

        with self._lock:
            existing = self._conn.execute(
                "SELECT attempts FROM book_metadata_cache WHERE book_id = ?",
                (int(book_id),),
            ).fetchone()
            attempts = (int(existing["attempts"]) + 1) if existing else 1

            self._conn.execute(
                """
                INSERT INTO book_metadata_cache (
                    book_id, status, source, metadata_json, last_error,
                    attempts, fetched_at, retry_after
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(book_id) DO UPDATE SET
                    status = excluded.status,
                    source = excluded.source,
                    metadata_json = excluded.metadata_json,
                    last_error = excluded.last_error,
                    attempts = excluded.attempts,
                    fetched_at = excluded.fetched_at,
                    retry_after = excluded.retry_after
                """,
                (
                    int(book_id),
                    status,
                    source,
                    payload,
                    last_error,
                    attempts,
                    _iso(now),
                    retry_after,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM book_metadata_cache WHERE book_id = ?",
                (int(book_id),),
            ).fetchone()
            return self._row_to_dict(row)

    def stats(self) -> Dict[str, Any]:
        counts: Dict[str, int] = {
            "enriched": 0,
            "partial": 0,
            "missing": 0,
            "failed": 0,
        }
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM book_metadata_cache GROUP BY status"
            ).fetchall()
            for row in rows:
                counts[row["status"]] = int(row["cnt"])
        counts["total"] = sum(counts.values())
        return counts

    def close(self) -> None:
        with self._lock:
            self._conn.close()
