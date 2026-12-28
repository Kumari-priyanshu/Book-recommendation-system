"""Personalized recommendation endpoint."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from backend.app.schemas import RecommendationRequest
from backend.app.services.recommendation import build_personalized_recommendations

router = APIRouter(prefix="/api", tags=["recommendations"])


@router.post("/recommendations")
def recommend(request: Request, payload: RecommendationRequest):
    recommender = request.app.state.recommender
    store = request.app.state.profile_store

    if payload.seed_book_ids:
        missing = [bid for bid in payload.seed_book_ids if not recommender.has_book(bid)]
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"Seed book ID(s) not found in catalog: {missing}",
            )

    return build_personalized_recommendations(payload, recommender, store)
