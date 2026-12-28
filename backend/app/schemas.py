"""Pydantic schemas and strict validation for Shelfwise API requests/responses."""

from __future__ import annotations

import re
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

PROFILE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

InteractionType = Literal["like", "dislike", "shortlist", "read"]
DiscoveryMode = Literal["familiar", "balanced", "hidden-gems", "surprise", "custom"]


def validate_profile_id(profile_id: str) -> str:
    cleaned = profile_id.strip()
    if not PROFILE_ID_PATTERN.match(cleaned):
        raise ValueError(
            "Invalid profile_id. Use 8-64 characters containing only letters, digits, '-' or '_'."
        )
    return cleaned


class PreferencesPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    genres: List[str] = Field(default_factory=list, max_length=20)
    tags: List[str] = Field(default_factory=list, max_length=30)
    seed_book_ids: List[int] = Field(default_factory=list, alias="seedBookIds", max_length=15)
    discovery_mode: DiscoveryMode = Field(default="balanced", alias="discoveryMode")
    discovery_score: int = Field(default=50, ge=0, le=100, alias="discoveryScore")
    quality_filter: bool = Field(default=True, alias="qualityFilter")

    @field_validator("genres", "tags")
    @classmethod
    def clean_string_lists(cls, items: List[str]) -> List[str]:
        seen = set()
        cleaned: List[str] = []
        for raw in items:
            text = str(raw).strip()
            if not text or len(text) > 50:
                continue
            key = text.lower()
            if key not in seen:
                seen.add(key)
                cleaned.append(text)
        return cleaned

    @field_validator("seed_book_ids")
    @classmethod
    def dedupe_ids(cls, items: List[int]) -> List[int]:
        seen = set()
        cleaned: List[int] = []
        for bid in items:
            if bid <= 0:
                raise ValueError("Book IDs must be positive integers.")
            if bid not in seen:
                seen.add(bid)
                cleaned.append(bid)
        return cleaned


class InteractionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    book_id: int = Field(..., gt=0, alias="bookId")
    interaction_type: InteractionType = Field(..., alias="interactionType")


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    profile_id: Optional[str] = Field(default=None, alias="profileId")
    genres: Optional[List[str]] = None
    tags: Optional[List[str]] = None
    seed_book_ids: Optional[List[int]] = Field(default=None, alias="seedBookIds")
    discovery_score: Optional[int] = Field(default=None, ge=0, le=100, alias="discoveryScore")
    quality_filter: Optional[bool] = Field(default=None, alias="qualityFilter")
    exclude_read: bool = Field(default=True, alias="excludeRead")
    exclude_disliked: bool = Field(default=True, alias="excludeDisliked")
    top_n: int = Field(default=9, ge=1, le=30, alias="topN")

    @field_validator("profile_id")
    @classmethod
    def check_profile_id(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return validate_profile_id(value)


class InteractionsSummary(BaseModel):
    liked: List[int] = Field(default_factory=list)
    disliked: List[int] = Field(default_factory=list)
    shortlisted: List[int] = Field(default_factory=list)
    read: List[int] = Field(default_factory=list)


class ProfileResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    profile_id: str = Field(alias="profileId")
    preferences: PreferencesPayload
    interactions: InteractionsSummary
    created_at: str = Field(alias="createdAt")
    updated_at: str = Field(alias="updatedAt")
    storage_backend: str = Field(alias="storageBackend")
    fallback_reason: Optional[str] = Field(default=None, alias="fallbackReason")


class InteractionMutationResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    profile_id: str = Field(alias="profileId")
    book_id: int = Field(alias="bookId")
    interaction_type: InteractionType = Field(alias="interactionType")
    action: Literal["added", "already_exists", "removed", "not_found"]
    interactions: InteractionsSummary
    storage_backend: str = Field(alias="storageBackend")


class ShelfResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    profile_id: str = Field(alias="profileId")
    interactions: InteractionsSummary
    books: Dict[str, List[dict]]
    storage_backend: str = Field(alias="storageBackend")
    fallback_reason: Optional[str] = Field(default=None, alias="fallbackReason")
