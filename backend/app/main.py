"""FastAPI application entrypoint for Shelfwise."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.config import Settings, get_settings
from backend.app.db.profile_store import ResilientProfileStore
from backend.app.routes import books, health, profiles, recommendations
from engine.content_based.recommender_service import ShelfwiseRecommender, get_recommender

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Optional[Settings] = None,
    recommender: Optional[ShelfwiseRecommender] = None,
) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        rec = recommender or get_recommender()
        rec.ensure_loaded()
        store = ResilientProfileStore(
            sqlite_path=cfg.sqlite_path,
            mongodb_uri=cfg.mongodb_uri,
            mongodb_db_name=cfg.mongodb_db_name,
            mongodb_timeout_ms=cfg.mongodb_timeout_ms,
        )
        app.state.recommender = rec
        app.state.profile_store = store
        logger.info(
            "Shelfwise API ready — %d books loaded, profile store=%s",
            rec.book_count,
            store.backend_name,
        )
        try:
            yield
        finally:
            store.close()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(FileNotFoundError)
    async def handle_missing_dataset(_request: Request, exc: FileNotFoundError):
        return JSONResponse(
            status_code=503,
            content={"detail": f"Dataset unavailable: {exc}"},
        )

    app.include_router(health.router)
    app.include_router(books.router)
    app.include_router(profiles.router)
    app.include_router(recommendations.router)

    return app


app = create_app()
