"""Anonymous profile, preferences, shelf, and interaction endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from backend.app.schemas import (
    InteractionMutationResponse,
    InteractionRequest,
    InteractionType,
    InteractionsSummary,
    PreferencesPayload,
    ProfileResponse,
    ShelfResponse,
    validate_profile_id,
)

router = APIRouter(prefix="/api/profiles", tags=["profiles"])


def _safe_profile_id(raw_id: str) -> str:
    try:
        return validate_profile_id(raw_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _to_profile_response(profile: dict, store) -> ProfileResponse:
    return ProfileResponse(
        profileId=profile["profile_id"],
        preferences=PreferencesPayload(**profile["preferences"]),
        interactions=InteractionsSummary(**profile["interactions"]),
        createdAt=profile["created_at"],
        updatedAt=profile["updated_at"],
        storageBackend=store.backend_name,
        fallbackReason=store.fallback_reason,
    )


@router.post("/{profile_id}", response_model=ProfileResponse)
@router.get("/{profile_id}", response_model=ProfileResponse)
def get_or_create_profile(request: Request, profile_id: str):
    pid = _safe_profile_id(profile_id)
    store = request.app.state.profile_store
    profile = store.get_or_create_profile(pid)
    return _to_profile_response(profile, store)


@router.put("/{profile_id}/preferences", response_model=ProfileResponse)
def update_preferences(request: Request, profile_id: str, payload: PreferencesPayload):
    pid = _safe_profile_id(profile_id)
    store = request.app.state.profile_store
    recommender = request.app.state.recommender

    # Validate seed book IDs against the real catalog when loaded.
    invalid_seeds = [bid for bid in payload.seed_book_ids if not recommender.has_book(bid)]
    if invalid_seeds:
        raise HTTPException(
            status_code=404,
            detail=f"Seed book ID(s) not found in catalog: {invalid_seeds}",
        )

    prefs_dict = {
        "genres": payload.genres,
        "tags": payload.tags,
        "seed_book_ids": payload.seed_book_ids,
        "discovery_mode": payload.discovery_mode,
        "discovery_score": payload.discovery_score,
        "quality_filter": payload.quality_filter,
    }
    updated = store.update_preferences(pid, prefs_dict)
    return _to_profile_response(updated, store)


@router.get("/{profile_id}/shelf", response_model=ShelfResponse)
def get_shelf(request: Request, profile_id: str):
    pid = _safe_profile_id(profile_id)
    store = request.app.state.profile_store
    recommender = request.app.state.recommender
    metadata_service = request.app.state.metadata_service
    profile = store.get_or_create_profile(pid)
    interactions = profile["interactions"]

    books = {
        bucket: metadata_service.apply_cached(recommender.get_books_by_ids(book_ids))
        for bucket, book_ids in interactions.items()
    }
    return ShelfResponse(
        profileId=pid,
        interactions=InteractionsSummary(**interactions),
        books=books,
        storageBackend=store.backend_name,
        fallbackReason=store.fallback_reason,
    )


@router.post("/{profile_id}/interactions", response_model=InteractionMutationResponse)
def add_interaction(request: Request, profile_id: str, payload: InteractionRequest):
    pid = _safe_profile_id(profile_id)
    store = request.app.state.profile_store
    recommender = request.app.state.recommender

    if not recommender.has_book(payload.book_id):
        raise HTTPException(
            status_code=404,
            detail=f"Book {payload.book_id} not found in catalog.",
        )

    action, interactions = store.add_interaction(
        pid, payload.book_id, payload.interaction_type
    )
    return InteractionMutationResponse(
        profileId=pid,
        bookId=payload.book_id,
        interactionType=payload.interaction_type,
        action=action,
        interactions=InteractionsSummary(**interactions),
        storageBackend=store.backend_name,
    )


@router.delete(
    "/{profile_id}/interactions/{interaction_type}/{book_id}",
    response_model=InteractionMutationResponse,
)
def remove_interaction(
    request: Request,
    profile_id: str,
    interaction_type: InteractionType,
    book_id: int,
):
    pid = _safe_profile_id(profile_id)
    if book_id <= 0:
        raise HTTPException(status_code=422, detail="book_id must be a positive integer.")

    store = request.app.state.profile_store
    action, interactions = store.remove_interaction(pid, book_id, interaction_type)
    return InteractionMutationResponse(
        profileId=pid,
        bookId=book_id,
        interactionType=interaction_type,
        action=action,
        interactions=InteractionsSummary(**interactions),
        storageBackend=store.backend_name,
    )
