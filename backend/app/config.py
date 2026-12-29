"""Environment-backed configuration for the Shelfwise FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    app_name: str = "Shelfwise API"
    version: str = "0.7.0"

    # Optional MongoDB connection. When blank or unreachable, SQLite fallback is used.
    mongodb_uri: str = field(default_factory=lambda: os.getenv("MONGODB_URI", "").strip())
    mongodb_db_name: str = field(
        default_factory=lambda: os.getenv("MONGODB_DB_NAME", "shelfwise").strip()
    )
    mongodb_timeout_ms: int = field(
        default_factory=lambda: int(os.getenv("MONGODB_TIMEOUT_MS", "2000"))
    )

    # Durable local SQLite fallback path (inside git-ignored data/cache/).
    sqlite_path: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "SHELFWISE_SQLITE_PATH",
                str(PROJECT_ROOT / "data" / "cache" / "shelfwise_profiles.db"),
            )
        )
    )

    # Persistent external book metadata cache (inside git-ignored data/cache/).
    metadata_db_path: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "SHELFWISE_METADATA_DB_PATH",
                str(PROJECT_ROOT / "data" / "cache" / "shelfwise_metadata.db"),
            )
        )
    )
    metadata_batch_size: int = field(
        default_factory=lambda: int(os.getenv("METADATA_BATCH_SIZE", "20"))
    )
    metadata_timeout_sec: float = field(
        default_factory=lambda: float(os.getenv("METADATA_TIMEOUT_SEC", "8.0"))
    )
    metadata_request_interval_sec: float = field(
        default_factory=lambda: float(os.getenv("METADATA_REQUEST_INTERVAL_SEC", "0.35"))
    )
    metadata_missing_retry_days: int = field(
        default_factory=lambda: int(os.getenv("METADATA_MISSING_RETRY_DAYS", "7"))
    )
    metadata_partial_retry_days: int = field(
        default_factory=lambda: int(os.getenv("METADATA_PARTIAL_RETRY_DAYS", "3"))
    )
    metadata_failed_retry_hours: int = field(
        default_factory=lambda: int(os.getenv("METADATA_FAILED_RETRY_HOURS", "6"))
    )
    google_books_api_key: str = field(
        default_factory=lambda: os.getenv("GOOGLE_BOOKS_API_KEY", "").strip()
    )

    cors_origins: List[str] = field(
        default_factory=lambda: [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173",
            ).split(",")
            if origin.strip()
        ]
    )


def get_settings() -> Settings:
    return Settings()
