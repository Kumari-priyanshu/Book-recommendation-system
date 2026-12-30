"""Persistent SQLite cache for external book metadata enrichment.

Stores validated records fetched from Open Library (primary) and Google Books
(optional fallback) so the backend never hits external APIs on every page load,
never overwrites valid metadata with null/empty values, and persists cleanly
across restarts (separate from user profiles and interaction storage).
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


def _is_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return len(value) > 0
    return True


def _merge_preserve_existing(existing: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
    """Never overwrite valid cached metadata fields with null or empty values."""
    merged = dict(existing)
    for key, value in incoming.items():
        if _is_present(value):
            merged[key] = value
    return merged


class MetadataCache:
    """Thread-safe SQLite metadata cache with per-status retry policies and resume state."""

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

                CREATE TABLE IF NOT EXISTS enrichment_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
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

    def get_state(self, key: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM enrichment_state WHERE key = ?",
                (key,),
            ).fetchone()
            return None if row is None else str(row["value"])

    def set_state(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO enrichment_state (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, str(value), _iso(_utc_now())),
            )
            self._conn.commit()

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

        with self._lock:
            existing_row = self._conn.execute(
                "SELECT status, source, metadata_json, attempts FROM book_metadata_cache WHERE book_id = ?",
                (int(book_id),),
            ).fetchone()

            existing_meta: Dict[str, Any] = {}
            if existing_row and existing_row["metadata_json"]:
                try:
                    parsed = json.loads(existing_row["metadata_json"])
                    if isinstance(parsed, dict):
                        existing_meta = parsed
                except json.JSONDecodeError:
                    existing_meta = {}

            # Never overwrite valid existing metadata with null or empty values.
            has_incoming_values = any(_is_present(v) for v in (metadata or {}).values())
            merged_meta = _merge_preserve_existing(existing_meta, metadata or {})
            final_status = status
            final_source = source

            if existing_meta and not has_incoming_values and status in {"missing", "failed"}:
                final_status = existing_row["status"]
                final_source = existing_row["source"]
            elif existing_row and existing_row["source"] and not source and merged_meta:
                final_source = existing_row["source"]

            retry_after = self._compute_retry_after(final_status, now)
            payload = json.dumps(merged_meta) if merged_meta else None
            attempts = (int(existing_row["attempts"]) + 1) if existing_row else 1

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
                    final_status,
                    final_source,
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
        counts: Dict[str, Any] = {
            "enriched": 0,
            "partial": 0,
            "missing": 0,
            "failed": 0,
        }
        by_source: Dict[str, int] = {}
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM book_metadata_cache GROUP BY status"
            ).fetchall()
            for row in rows:
                counts[row["status"]] = int(row["cnt"])
            src_rows = self._conn.execute(
                "SELECT COALESCE(source, 'none') AS src, COUNT(*) AS cnt FROM book_metadata_cache GROUP BY src"
            ).fetchall()
            for row in src_rows:
                by_source[str(row["src"])] = int(row["cnt"])
        counts["total"] = sum(v for k, v in counts.items() if k in {"enriched", "partial", "missing", "failed"})
        counts["bySource"] = by_source
        return counts

    def close(self) -> None:
        with self._lock:
            self._conn.close()
