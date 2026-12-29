"""Tests for Phase 7: External book metadata enrichment & persistent caching."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.services.metadata_enrichment import normalize_isbn10, normalize_isbn13
from engine.content_based.recommender_service import ShelfwiseRecommender


@pytest.fixture(scope="module")
def recommender() -> ShelfwiseRecommender:
    rec = ShelfwiseRecommender()
    rec.ensure_loaded()
    return rec


def _make_client(
    tmp_path: Path,
    recommender: ShelfwiseRecommender,
    http_client: httpx.Client,
    *,
    meta_db: str = "metadata.db",
) -> TestClient:
    settings = Settings(
        mongodb_uri="",
        sqlite_path=tmp_path / "profiles.db",
        metadata_db_path=tmp_path / meta_db,
        metadata_request_interval_sec=0.0,
    )
    app = create_app(
        settings=settings,
        recommender=recommender,
        metadata_http_client=http_client,
    )
    return TestClient(app)


def test_isbn_normalization_restores_leading_zeros_and_validates_check_digits():
    # Goodbooks-10k strips leading zeros from numeric ISBN-10s.
    assert normalize_isbn10("439023483") == "0439023483"
    assert normalize_isbn10("61120081") == "0061120081"
    assert normalize_isbn10("0-439-02348-3") == "0439023483"
    assert normalize_isbn10("invalid") is None
    assert normalize_isbn10(None) is None

    # Goodbooks-10k float-rounded ISBN-13 has a corrupted check digit -> rejected.
    assert normalize_isbn13("9780439023480.0") is None
    # Valid ISBN-13 passes.
    assert normalize_isbn13("9780439023481") == "9780439023481"


def test_valid_open_library_response_and_cache_hit(tmp_path: Path, recommender: ShelfwiseRecommender):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/isbn/0439023483.json":
            return httpx.Response(
                200,
                json={
                    "number_of_pages": 374,
                    "publishers": ["Scholastic Press"],
                    "publish_date": "September 14, 2008",
                    "isbn_10": ["0439023483"],
                    "covers": [123456],
                    "works": [{"key": "/works/OL5735363W"}],
                },
            )
        if request.url.path == "/works/OL5735363W.json":
            return httpx.Response(
                200,
                json={
                    "description": {"value": "<p>In the ruins of North America, Panem hosts the Hunger Games.</p>"},
                    "subjects": ["Dystopian", "Young Adult", "Survival"],
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        with _make_client(tmp_path, recommender, http_client) as client:
            res = client.get("/api/books/1")
            assert res.status_code == 200
            book = res.json()
            assert book["metadataStatus"] == "enriched"
            assert book["metadataSource"] == "open_library"
            assert book["pageCount"] == 374
            assert book["publisher"] == "Scholastic Press"
            assert book["description"] == "In the ruins of North America, Panem hosts the Hunger Games."
            assert "Dystopian" in book["subjects"]
            assert book["externalCoverUrl"] == "https://covers.openlibrary.org/b/id/123456-L.jpg"
            # Goodbooks-10k valid fields are preserved.
            assert book["title"] == "The Hunger Games (The Hunger Games, #1)"
            assert book["averageRating"] == 4.34

            first_call_count = len(calls)
            assert first_call_count == 2  # edition + linked work

            # Cache hit -> zero extra external API calls.
            res2 = client.get("/api/books/1")
            assert res2.status_code == 200
            assert len(calls) == first_call_count
            assert res2.json()["pageCount"] == 374


def test_missing_open_library_metadata_remains_null(tmp_path: Path, recommender: ShelfwiseRecommender):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "googleapis.com" in str(request.url):
            return httpx.Response(200, json={"totalItems": 0})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        with _make_client(tmp_path, recommender, http_client) as client:
            book = client.get("/api/books/4").json()
            assert book["metadataStatus"] == "missing"
            assert book["metadataSource"] is None
            assert book["description"] is None
            assert book["pageCount"] is None
            assert book["publisher"] is None
            assert book["subjects"] is None
            # Goodbooks-10k ISBN-10 normalized with leading zeros intact.
            assert book["isbn"] == "0061120081"

            # Subsequent request uses cached missing record (no retry flood).
            calls_after_first = len(calls)
            client.get("/api/books/4")
            assert len(calls) == calls_after_first


def test_google_books_fallback_fills_only_missing_fields(tmp_path: Path, recommender: ShelfwiseRecommender):
    def handler(request: httpx.Request) -> httpx.Response:
        if "openlibrary.org/isbn/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "number_of_pages": 320,
                    "publishers": ["OL Publisher"],
                    "works": [{"key": "/works/OL999999W"}],
                },
            )
        if "openlibrary.org/works/" in str(request.url):
            return httpx.Response(200, json={})  # Missing description & subjects.
        if "googleapis.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "volumeInfo": {
                                "title": "The Hobbit",
                                "description": "Bilbo Baggins embarks on an unexpected journey.",
                                "pageCount": 999,  # Should NOT overwrite OL's 320.
                                "categories": ["Fantasy", "Classics"],
                                "publisher": "GB Publisher",  # Should NOT overwrite OL's publisher.
                                "publishedDate": "1937-09-21",
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        with _make_client(tmp_path, recommender, http_client) as client:
            book = client.get("/api/books/7").json()
            assert book["metadataStatus"] == "enriched"
            assert book["metadataSource"] == "open_library+google_books"
            assert book["pageCount"] == 320
            assert book["publisher"] == "OL Publisher"
            assert book["description"] == "Bilbo Baggins embarks on an unexpected journey."
            assert book["subjects"] == ["Fantasy", "Classics"]


def test_both_providers_unavailable_never_crashes(tmp_path: Path, recommender: ShelfwiseRecommender):
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("simulated timeout")

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        with _make_client(tmp_path, recommender, http_client) as client:
            res = client.get("/api/books/5")
            assert res.status_code == 200
            book = res.json()
            assert book["metadataStatus"] == "failed"
            assert book["description"] is None
            assert book["pageCount"] is None
            assert book["title"] == "The Great Gatsby"


def test_cache_persists_across_backend_restart(tmp_path: Path, recommender: ShelfwiseRecommender):
    calls_session_two = []

    def handler_one(request: httpx.Request) -> httpx.Response:
        if "openlibrary.org/isbn/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "number_of_pages": 218,
                    "publishers": ["Scribner"],
                    "description": "A story of Jay Gatsby in 1920s Long Island.",
                    "subjects": ["American literature"],
                },
            )
        return httpx.Response(404)

    def handler_two(request: httpx.Request) -> httpx.Response:
        calls_session_two.append(str(request.url))
        return httpx.Response(500)

    with httpx.Client(transport=httpx.MockTransport(handler_one)) as client_one_http:
        with _make_client(tmp_path, recommender, client_one_http, meta_db="persist.db") as client_one:
            first = client_one.get("/api/books/5").json()
            assert first["pageCount"] == 218

    with httpx.Client(transport=httpx.MockTransport(handler_two)) as client_two_http:
        with _make_client(tmp_path, recommender, client_two_http, meta_db="persist.db") as client_two:
            second = client_two.get("/api/books/5").json()
            assert second["pageCount"] == 218
            assert second["publisher"] == "Scribner"
            assert len(calls_session_two) == 0


def test_incremental_batch_processing_and_search_hydration(tmp_path: Path, recommender: ShelfwiseRecommender):
    def handler(request: httpx.Request) -> httpx.Response:
        if "openlibrary.org/isbn/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "number_of_pages": 300,
                    "publishers": ["Test House"],
                    "description": "Sample valid description for testing.",
                    "subjects": ["Fiction"],
                },
            )
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        with _make_client(tmp_path, recommender, http_client) as client:
            batch1 = client.post(
                "/api/metadata/enrich",
                json={"bookIds": [1, 2, 3], "batchSize": 2},
            ).json()
            assert batch1["processed"] == 2
            assert batch1["enriched"] == 2
            assert batch1["skipped"] == 0

            # Second run skips already-cached books 1 & 2 and enriches book 3.
            batch2 = client.post(
                "/api/metadata/enrich",
                json={"bookIds": [1, 2, 3], "batchSize": 2},
            ).json()
            assert batch2["skipped"] == 2
            assert batch2["processed"] == 1
            assert batch2["enriched"] == 1
            assert batch2["cacheStats"]["enriched"] == 3

            # Search endpoint merges cached metadata without extra API calls.
            search = client.get("/api/books/search?q=The%20Hunger%20Games&limit=1").json()
            assert search["books"][0]["pageCount"] == 300
            assert search["books"][0]["publisher"] == "Test House"
