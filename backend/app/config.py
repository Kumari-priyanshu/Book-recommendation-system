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
    version: str = "0.4.0"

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
