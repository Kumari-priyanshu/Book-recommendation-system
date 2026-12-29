"""Book catalog, search, filter options, similarity, and metadata enrichment endpoints."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/api", tags=["books"])


class EnrichBatchRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    book_ids: Optional[List[int]] = Field(default=None, alias="bookIds", max_length=100)
    batch_size: int = Field(default=15, ge=1, le=50, alias="batchSize")
    force: bool = False


@router.get("/meta/filters")
def get_filters(request: Request):
    recommender = request.app.state.recommender
    return recommender.get_filter_options()


@router.get("/metadata/status")
def get_metadata_status(request: Request):
    cache = request.app.state.metadata_cache
    return {
        "cacheStats": cache.stats(),
        "primaryProvider": "open_library",
        "fallbackProvider": "google_books",
    }


@router.post("/metadata/enrich")
def enrich_metadata_batch(request: Request, payload: EnrichBatchRequest):
    recommender = request.app.state.recommender
    service = request.app.state.metadata_service

    if payload.book_ids:
        target_books = recommender.get_books_by_ids(payload.book_ids)
        if not target_books:
            raise HTTPException(
                status_code=404,
                detail="None of the requested bookIds were found in the catalog.",
            )
    else:
        # Incrementally pick the most-rated uncached books first.
        indices = recommender.books["ratings_count"].fillna(0).argsort()[::-1]
        window_size = min(len(indices), max(payload.batch_size * 5, 100))
        target_books = [
            recommender.serialize_book(int(i), include_tags=10)
            for i in indices[:window_size]
        ]

    return service.enrich_batch(
        target_books,
        batch_size=payload.batch_size,
        force=payload.force,
    )


@router.get("/books/search")
def search_books(
    request: Request,
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=12, ge=1, le=50),
):
    recommender = request.app.state.recommender
    metadata_service = request.app.state.metadata_service
    results = recommender.search_books(q, limit=limit)
    # Fast cache-only merge: never make external HTTP calls during search.
    hydrated = metadata_service.apply_cached(results)
    return {"books": hydrated, "count": len(hydrated), "query": q}


@router.get("/books/{book_id}")
def get_book_detail(
    request: Request,
    book_id: int,
    enrich: bool = Query(default=True),
):
    recommender = request.app.state.recommender
    metadata_service = request.app.state.metadata_service
    book = recommender.get_book(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail=f"Book {book_id} not found.")

    if enrich:
        book, _ = metadata_service.enrich_book(book)
    else:
        book = metadata_service.apply_cached([book])[0]
    return book


@router.get("/books/{book_id}/similar")
def get_similar_books(
    request: Request,
    book_id: int,
    limit: int = Query(default=6, ge=1, le=20),
):
    recommender = request.app.state.recommender
    metadata_service = request.app.state.metadata_service
    if not recommender.has_book(book_id):
        raise HTTPException(status_code=404, detail=f"Book {book_id} not found.")
    similar = recommender.recommend_similar(book_id, top_n=limit)
    hydrated = metadata_service.apply_cached(similar)
    return {"bookId": book_id, "books": hydrated, "count": len(hydrated)}
