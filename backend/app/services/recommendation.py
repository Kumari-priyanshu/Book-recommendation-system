"""Service layer connecting FastAPI routes, ProfileStore, and the recommender."""

from __future__ import annotations

from typing import Any, Dict, List

from backend.app.db.profile_store import ResilientProfileStore
from backend.app.schemas import RecommendationRequest
from engine.content_based.recommender_service import ShelfwiseRecommender


def build_personalized_recommendations(
    req: RecommendationRequest,
    recommender: ShelfwiseRecommender,
    store: ResilientProfileStore,
) -> Dict[str, Any]:
    """Generate personalized, explainable recommendations strictly scoped to one profile."""
    liked_ids: List[int] = []
    shortlisted_ids: List[int] = []
    disliked_ids: List[int] = []
    read_ids: List[int] = []
    profile_prefs: Dict[str, Any] = {}

    if req.profile_id:
        profile = store.get_or_create_profile(req.profile_id)
        profile_prefs = profile["preferences"]
        interactions = profile["interactions"]
        liked_ids = list(interactions["liked"])
        shortlisted_ids = list(interactions["shortlisted"])
        disliked_ids = list(interactions["disliked"])
        read_ids = list(interactions["read"])

    genres = req.genres if req.genres is not None else profile_prefs.get("genres", [])
    tags = req.tags if req.tags is not None else profile_prefs.get("tags", [])
    seed_book_ids = (
        req.seed_book_ids
        if req.seed_book_ids is not None
        else profile_prefs.get("seed_book_ids", [])
    )
    discovery_score = (
        req.discovery_score
        if req.discovery_score is not None
        else int(profile_prefs.get("discovery_score", 50))
    )
    quality_filter = (
        req.quality_filter
        if req.quality_filter is not None
        else bool(profile_prefs.get("quality_filter", True))
    )

    items = recommender.recommend_personalized(
        genres=genres,
        tags=tags,
        seed_book_ids=seed_book_ids,
        liked_book_ids=liked_ids,
        shortlisted_book_ids=shortlisted_ids,
        disliked_book_ids=disliked_ids,
        read_book_ids=read_ids,
        discovery_score=discovery_score,
        quality_filter=quality_filter,
        exclude_read=req.exclude_read,
        exclude_disliked=req.exclude_disliked,
        top_n=req.top_n,
    )

    return {
        "recommendations": items,
        "count": len(items),
        "personalized": bool(liked_ids or shortlisted_ids or disliked_ids or read_ids),
        "signalsUsed": {
            "genres": list(genres),
            "tags": list(tags),
            "seedCount": len(seed_book_ids),
            "likedCount": len(liked_ids),
            "shortlistedCount": len(shortlisted_ids),
            "dislikedCount": len(disliked_ids),
            "readCount": len(read_ids),
            "discoveryScore": discovery_score,
            "qualityFilter": quality_filter,
        },
        "storageBackend": store.backend_name,
    }
