"""Anonymous user profile persistence with MongoDB and durable SQLite fallback.

Stores NO passwords or personal information — only anonymous profile IDs,
reading preferences, and book interaction events (like, dislike, shortlist, read).

If MongoDB is unconfigured or fails to connect (at startup or runtime),
ResilientProfileStore automatically persists to a local SQLite database
(WAL mode with UNIQUE constraints) and exposes the active backend clearly.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional, Protocol, Tuple

logger = logging.getLogger(__name__)

INTERACTION_KEY_MAP: Dict[str, str] = {
    "like": "liked",
    "dislike": "disliked",
    "shortlist": "shortlisted",
    "read": "read",
}

DEFAULT_PREFERENCES: Dict[str, Any] = {
    "genres": [],
    "tags": [],
    "seed_book_ids": [],
    "discovery_mode": "balanced",
    "discovery_score": 50,
    "quality_filter": True,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_interactions() -> Dict[str, List[int]]:
    return {"liked": [], "disliked": [], "shortlisted": [], "read": []}


class ProfileStore(Protocol):
    backend_name: str

    def get_or_create_profile(self, profile_id: str) -> Dict[str, Any]: ...
    def get_profile(self, profile_id: str) -> Optional[Dict[str, Any]]: ...
    def update_preferences(self, profile_id: str, preferences: Dict[str, Any]) -> Dict[str, Any]: ...
    def add_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]: ...
    def remove_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]: ...
    def close(self) -> None: ...


class SQLiteProfileStore:
    """Thread-safe local SQLite store used directly or as durable MongoDB fallback."""

    def __init__(self, db_path: Path, backend_name: str = "sqlite") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backend_name = backend_name
        self._lock = Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    profile_id TEXT PRIMARY KEY,
                    preferences_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS interactions (
                    profile_id TEXT NOT NULL,
                    book_id INTEGER NOT NULL,
                    interaction_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (profile_id, book_id, interaction_type),
                    FOREIGN KEY (profile_id) REFERENCES profiles(profile_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_interactions_profile
                    ON interactions(profile_id);
                """
            )
            self._conn.commit()

    def _fetch_interactions_unlocked(self, profile_id: str) -> Dict[str, List[int]]:
        summary = _empty_interactions()
        rows = self._conn.execute(
            """
            SELECT book_id, interaction_type
            FROM interactions
            WHERE profile_id = ?
            ORDER BY created_at DESC, book_id ASC
            """,
            (profile_id,),
        ).fetchall()
        for row in rows:
            bucket = INTERACTION_KEY_MAP.get(row["interaction_type"])
            if bucket:
                summary[bucket].append(int(row["book_id"]))
        return summary

    def _ensure_profile_unlocked(self, profile_id: str) -> sqlite3.Row:
        row = self._conn.execute(
            "SELECT profile_id, preferences_json, created_at, updated_at FROM profiles WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
        if row is not None:
            return row
        now = _utc_now()
        self._conn.execute(
            "INSERT INTO profiles (profile_id, preferences_json, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (profile_id, json.dumps(DEFAULT_PREFERENCES), now, now),
        )
        self._conn.commit()
        return self._conn.execute(
            "SELECT profile_id, preferences_json, created_at, updated_at FROM profiles WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()

    def _row_to_profile(self, row: sqlite3.Row) -> Dict[str, Any]:
        raw_prefs = json.loads(row["preferences_json"])
        prefs = {**DEFAULT_PREFERENCES, **raw_prefs}
        return {
            "profile_id": row["profile_id"],
            "preferences": prefs,
            "interactions": self._fetch_interactions_unlocked(row["profile_id"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_or_create_profile(self, profile_id: str) -> Dict[str, Any]:
        with self._lock:
            row = self._ensure_profile_unlocked(profile_id)
            return self._row_to_profile(row)

    def get_profile(self, profile_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT profile_id, preferences_json, created_at, updated_at FROM profiles WHERE profile_id = ?",
                (profile_id,),
            ).fetchone()
            if row is None:
                return None
            return self._row_to_profile(row)

    def update_preferences(self, profile_id: str, preferences: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._ensure_profile_unlocked(profile_id)
            now = _utc_now()
            merged = {**DEFAULT_PREFERENCES, **preferences}
            self._conn.execute(
                "UPDATE profiles SET preferences_json = ?, updated_at = ? WHERE profile_id = ?",
                (json.dumps(merged), now, profile_id),
            )
            self._conn.commit()
            row = self._ensure_profile_unlocked(profile_id)
            return self._row_to_profile(row)

    def add_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]:
        with self._lock:
            self._ensure_profile_unlocked(profile_id)
            now = _utc_now()

            existing = self._conn.execute(
                """
                SELECT 1 FROM interactions
                WHERE profile_id = ? AND book_id = ? AND interaction_type = ?
                """,
                (profile_id, int(book_id), interaction_type),
            ).fetchone()

            if existing is not None:
                return "already_exists", self._fetch_interactions_unlocked(profile_id)

            # Enforce mutual exclusion between like and dislike atomically.
            if interaction_type == "like":
                self._conn.execute(
                    "DELETE FROM interactions WHERE profile_id = ? AND book_id = ? AND interaction_type = 'dislike'",
                    (profile_id, int(book_id)),
                )
            elif interaction_type == "dislike":
                self._conn.execute(
                    "DELETE FROM interactions WHERE profile_id = ? AND book_id = ? AND interaction_type = 'like'",
                    (profile_id, int(book_id)),
                )

            self._conn.execute(
                """
                INSERT INTO interactions (profile_id, book_id, interaction_type, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (profile_id, int(book_id), interaction_type, now),
            )
            self._conn.execute(
                "UPDATE profiles SET updated_at = ? WHERE profile_id = ?",
                (now, profile_id),
            )
            self._conn.commit()
            return "added", self._fetch_interactions_unlocked(profile_id)

    def remove_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]:
        with self._lock:
            self._ensure_profile_unlocked(profile_id)
            cur = self._conn.execute(
                """
                DELETE FROM interactions
                WHERE profile_id = ? AND book_id = ? AND interaction_type = ?
                """,
                (profile_id, int(book_id), interaction_type),
            )
            if cur.rowcount > 0:
                self._conn.execute(
                    "UPDATE profiles SET updated_at = ? WHERE profile_id = ?",
                    (_utc_now(), profile_id),
                )
                self._conn.commit()
                action = "removed"
            else:
                action = "not_found"
            return action, self._fetch_interactions_unlocked(profile_id)

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _import_pymongo():
    """Lazy-import PyMongo only when MongoDB is explicitly configured."""
    import pymongo
    from pymongo import ASCENDING, MongoClient
    from pymongo.errors import DuplicateKeyError

    return pymongo, ASCENDING, MongoClient, DuplicateKeyError


class MongoProfileStore:
    """Optional MongoDB store (used only when MONGODB_URI is configured and reachable)."""

    backend_name = "mongodb"

    def __init__(self, uri: str, db_name: str, timeout_ms: int = 2000) -> None:
        pymongo_mod, ASCENDING, MongoClient, DuplicateKeyError = _import_pymongo()
        self._duplicate_key_error = DuplicateKeyError
        self.uses_c_ext = bool(getattr(pymongo_mod, "has_c", lambda: False)())

        self._client = MongoClient(uri, serverSelectionTimeoutMS=timeout_ms)
        # Fail fast if unreachable so ResilientProfileStore can fall back immediately.
        self._client.admin.command("ping")
        self._db = self._client[db_name]
        self._profiles = self._db["profiles"]
        self._interactions = self._db["interactions"]
        self._profiles.create_index([("profile_id", ASCENDING)], unique=True)
        self._interactions.create_index(
            [
                ("profile_id", ASCENDING),
                ("book_id", ASCENDING),
                ("interaction_type", ASCENDING),
            ],
            unique=True,
        )

    def _fetch_interactions(self, profile_id: str) -> Dict[str, List[int]]:
        summary = _empty_interactions()
        cursor = self._interactions.find({"profile_id": profile_id}).sort("created_at", -1)
        for doc in cursor:
            bucket = INTERACTION_KEY_MAP.get(doc["interaction_type"])
            if bucket:
                summary[bucket].append(int(doc["book_id"]))
        return summary

    def _ensure_profile_doc(self, profile_id: str) -> Dict[str, Any]:
        doc = self._profiles.find_one({"profile_id": profile_id})
        if doc is not None:
            return doc
        now = _utc_now()
        new_doc = {
            "profile_id": profile_id,
            "preferences": dict(DEFAULT_PREFERENCES),
            "created_at": now,
            "updated_at": now,
        }
        self._profiles.update_one(
            {"profile_id": profile_id},
            {"$setOnInsert": new_doc},
            upsert=True,
        )
        return self._profiles.find_one({"profile_id": profile_id})

    def _doc_to_profile(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "profile_id": doc["profile_id"],
            "preferences": {**DEFAULT_PREFERENCES, **(doc.get("preferences") or {})},
            "interactions": self._fetch_interactions(doc["profile_id"]),
            "created_at": doc["created_at"],
            "updated_at": doc["updated_at"],
        }

    def get_or_create_profile(self, profile_id: str) -> Dict[str, Any]:
        doc = self._ensure_profile_doc(profile_id)
        return self._doc_to_profile(doc)

    def get_profile(self, profile_id: str) -> Optional[Dict[str, Any]]:
        doc = self._profiles.find_one({"profile_id": profile_id})
        if doc is None:
            return None
        return self._doc_to_profile(doc)

    def update_preferences(self, profile_id: str, preferences: Dict[str, Any]) -> Dict[str, Any]:
        self._ensure_profile_doc(profile_id)
        merged = {**DEFAULT_PREFERENCES, **preferences}
        now = _utc_now()
        self._profiles.update_one(
            {"profile_id": profile_id},
            {"$set": {"preferences": merged, "updated_at": now}},
        )
        return self._doc_to_profile(self._ensure_profile_doc(profile_id))

    def add_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]:
        self._ensure_profile_doc(profile_id)
        now = _utc_now()

        if interaction_type == "like":
            self._interactions.delete_one(
                {"profile_id": profile_id, "book_id": int(book_id), "interaction_type": "dislike"}
            )
        elif interaction_type == "dislike":
            self._interactions.delete_one(
                {"profile_id": profile_id, "book_id": int(book_id), "interaction_type": "like"}
            )

        try:
            self._interactions.insert_one(
                {
                    "profile_id": profile_id,
                    "book_id": int(book_id),
                    "interaction_type": interaction_type,
                    "created_at": now,
                }
            )
            self._profiles.update_one(
                {"profile_id": profile_id},
                {"$set": {"updated_at": now}},
            )
            action = "added"
        except self._duplicate_key_error:
            action = "already_exists"

        return action, self._fetch_interactions(profile_id)

    def remove_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]:
        self._ensure_profile_doc(profile_id)
        result = self._interactions.delete_one(
            {
                "profile_id": profile_id,
                "book_id": int(book_id),
                "interaction_type": interaction_type,
            }
        )
        if result.deleted_count > 0:
            self._profiles.update_one(
                {"profile_id": profile_id},
                {"$set": {"updated_at": _utc_now()}},
            )
            action = "removed"
        else:
            action = "not_found"
        return action, self._fetch_interactions(profile_id)

    def close(self) -> None:
        self._client.close()


class ResilientProfileStore:
    """Uses durable SQLite by default; lazily enables MongoDB when MONGODB_URI is set."""

    def __init__(
        self,
        *,
        sqlite_path: Path,
        mongodb_uri: str = "",
        mongodb_db_name: str = "shelfwise",
        mongodb_timeout_ms: int = 2000,
    ) -> None:
        default_name = "sqlite_fallback" if mongodb_uri else "sqlite"
        self._fallback = SQLiteProfileStore(sqlite_path, backend_name=default_name)
        self._active: ProfileStore = self._fallback
        self.fallback_reason: Optional[str] = None

        if mongodb_uri:
            try:
                self._active = MongoProfileStore(
                    mongodb_uri, mongodb_db_name, timeout_ms=mongodb_timeout_ms
                )
                logger.info(
                    "Connected to MongoDB profile store (%s, c_ext=%s).",
                    mongodb_db_name,
                    getattr(self._active, "uses_c_ext", False),
                )
            except ImportError as exc:
                self.fallback_reason = (
                    f"Optional MongoDB driver unavailable or blocked ({type(exc).__name__}): {exc}. "
                    "Using durable SQLite storage."
                )
                logger.warning(
                    "Falling back to SQLite profile store at %s — %s",
                    sqlite_path,
                    self.fallback_reason,
                )
            except Exception as exc:  # noqa: BLE001 - intentional fallback on DB unavailability
                self.fallback_reason = f"MongoDB unavailable ({type(exc).__name__}): {exc}"
                logger.warning(
                    "Falling back to SQLite profile store at %s — %s",
                    sqlite_path,
                    self.fallback_reason,
                )
        else:
            self.fallback_reason = None

    @property
    def backend_name(self) -> str:
        return self._active.backend_name

    def _run_with_fallback(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(self._active, method_name)(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - never discard user writes on DB failure
            if self._active is self._fallback:
                raise
            self._fallback.backend_name = "sqlite_fallback"
            self.fallback_reason = (
                f"MongoDB operation '{method_name}' failed ({type(exc).__name__}); "
                "switched to durable SQLite fallback."
            )
            logger.error("%s", self.fallback_reason)
            self._active = self._fallback
            return getattr(self._fallback, method_name)(*args, **kwargs)

    def get_or_create_profile(self, profile_id: str) -> Dict[str, Any]:
        return self._run_with_fallback("get_or_create_profile", profile_id)

    def get_profile(self, profile_id: str) -> Optional[Dict[str, Any]]:
        return self._run_with_fallback("get_profile", profile_id)

    def update_preferences(self, profile_id: str, preferences: Dict[str, Any]) -> Dict[str, Any]:
        return self._run_with_fallback("update_preferences", profile_id, preferences)

    def add_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]:
        return self._run_with_fallback("add_interaction", profile_id, book_id, interaction_type)

    def remove_interaction(
        self, profile_id: str, book_id: int, interaction_type: str
    ) -> Tuple[str, Dict[str, List[int]]]:
        return self._run_with_fallback("remove_interaction", profile_id, book_id, interaction_type)

    def close(self) -> None:
        if self._active is not self._fallback:
            try:
                self._active.close()
            except Exception:  # noqa: BLE001
                pass
        self._fallback.close()
