"""Health and runtime status endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check(request: Request):
    recommender = request.app.state.recommender
    store = request.app.state.profile_store
    metadata_cache = request.app.state.metadata_cache
    return {
        "status": "ok",
        "datasetLoaded": recommender.is_loaded,
        "bookCount": recommender.book_count,
        "storageBackend": store.backend_name,
        "fallbackReason": store.fallback_reason,
        "metadataCache": metadata_cache.stats(),
    }
