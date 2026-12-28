"""Book catalog, search, filter options, and item-similarity endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter(prefix="/api", tags=["books"])


@router.get("/meta/filters")
def get_filters(request: Request):
    recommender = request.app.state.recommender
    return recommender.get_filter_options()


@router.get("/books/search")
def search_books(
    request: Request,
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=12, ge=1, le=50),
):
    recommender = request.app.state.recommender
    results = recommender.search_books(q, limit=limit)
    return {"books": results, "count": len(results), "query": q}


@router.get("/books/{book_id}")
def get_book_detail(request: Request, book_id: int):
    recommender = request.app.state.recommender
    book = recommender.get_book(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail=f"Book {book_id} not found.")
    return book


@router.get("/books/{book_id}/similar")
def get_similar_books(
    request: Request,
    book_id: int,
    limit: int = Query(default=6, ge=1, le=20),
):
    recommender = request.app.state.recommender
    if not recommender.has_book(book_id):
        raise HTTPException(status_code=404, detail=f"Book {book_id} not found.")
    similar = recommender.recommend_similar(book_id, top_n=limit)
    return {"bookId": book_id, "books": similar, "count": len(similar)}
