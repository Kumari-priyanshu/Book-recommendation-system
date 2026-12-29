"""FastAPI application entrypoint for Shelfwise."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.config import Settings, get_settings
from backend.app.db.metadata_cache import MetadataCache
from backend.app.db.profile_store import ResilientProfileStore
from backend.app.routes import books, health, profiles, recommendations
from backend.app.services.metadata_enrichment import MetadataEnrichmentService
from engine.content_based.recommender_service import ShelfwiseRecommender, get_recommender

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Optional[Settings] = None,
    recommender: Optional[ShelfwiseRecommender] = None,
    metadata_http_client: Optional[httpx.Client] = None,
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
        metadata_cache = MetadataCache(
            cfg.metadata_db_path,
            missing_retry_days=cfg.metadata_missing_retry_days,
            partial_retry_days=cfg.metadata_partial_retry_days,
            failed_retry_hours=cfg.metadata_failed_retry_hours,
        )
        metadata_service = MetadataEnrichmentService(
            metadata_cache,
            timeout_sec=cfg.metadata_timeout_sec,
            request_interval_sec=cfg.metadata_request_interval_sec,
            google_books_api_key=cfg.google_books_api_key,
            http_client=metadata_http_client,
        )
        app.state.recommender = rec
        app.state.profile_store = store
        app.state.metadata_cache = metadata_cache
        app.state.metadata_service = metadata_service
        logger.info(
            "Shelfwise API ready — %d books loaded, profile store=%s, metadata cache=%s",
            rec.book_count,
            store.backend_name,
            metadata_cache.stats(),
        )
        try:
            yield
        finally:
            store.close()
            metadata_cache.close()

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
