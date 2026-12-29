"""Comprehensive tests for Shelfwise Phase 4-6 (profiles, interactions, personalization).

Uses the real cleaned Goodbooks-10k dataset loaded once per module, and isolated
temporary SQLite database files per test so real user data is never polluted.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.db import profile_store
from backend.app.main import create_app
from engine.content_based.recommender_service import ShelfwiseRecommender


@pytest.fixture(scope="module")
def recommender() -> ShelfwiseRecommender:
    rec = ShelfwiseRecommender()
    rec.ensure_loaded()
    return rec


def _make_client(tmp_path: Path, recommender: ShelfwiseRecommender, *, mongodb_uri: str = "", db_name: str = "profiles.db") -> TestClient:
    settings = Settings(
        mongodb_uri=mongodb_uri,
        sqlite_path=tmp_path / db_name,
        mongodb_timeout_ms=500,
    )
    app = create_app(settings=settings, recommender=recommender)
    return TestClient(app)


def _find_book_id(recommender: ShelfwiseRecommender, title_fragment: str) -> int:
    hits = recommender.search_books(title_fragment, limit=5)
    assert hits, f"Expected to find '{title_fragment}' in Goodbooks-10k"
    return hits[0]["bookId"]


def test_health_and_new_anonymous_profile_creation(tmp_path: Path, recommender: ShelfwiseRecommender):
    with _make_client(tmp_path, recommender) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["datasetLoaded"] is True
        assert health["bookCount"] == 10000
        assert health["storageBackend"] == "sqlite"
        assert health["fallbackReason"] is None
        # Default SQLite mode must never import PyMongo or its C extension.
        assert "pymongo" not in sys.modules
        assert "bson" not in sys.modules

        pid = "anon-user-profile-0001"
        res = client.post(f"/api/profiles/{pid}")
        assert res.status_code == 200
        data = res.json()
        assert data["profileId"] == pid
        assert data["interactions"] == {"liked": [], "disliked": [], "shortlisted": [], "read": []}
        assert data["preferences"]["discoveryScore"] == 50

        # Invalid profile ID is rejected cleanly.
        bad = client.post("/api/profiles/x!")
        assert bad.status_code == 422


def test_profile_and_preferences_persist_across_refresh(tmp_path: Path, recommender: ShelfwiseRecommender):
    pid = "anon-persist-refresh-01"
    seed_id = _find_book_id(recommender, "The Hobbit")

    with _make_client(tmp_path, recommender) as client:
        put_res = client.put(
            f"/api/profiles/{pid}/preferences",
            json={
                "genres": ["Fantasy", "Science Fiction"],
                "tags": ["magic"],
                "seedBookIds": [seed_id],
                "discoveryMode": "hidden-gems",
                "discoveryScore": 75,
                "qualityFilter": True,
            },
        )
        assert put_res.status_code == 200

        # Simulate browser refresh fetching GET /api/profiles/{pid}.
        get_res = client.get(f"/api/profiles/{pid}")
        assert get_res.status_code == 200
        prefs = get_res.json()["preferences"]
        assert prefs["genres"] == ["Fantasy", "Science Fiction"]
        assert prefs["tags"] == ["magic"]
        assert prefs["seedBookIds"] == [seed_id]
        assert prefs["discoveryScore"] == 75


def test_all_interactions_undo_and_duplicate_prevention(tmp_path: Path, recommender: ShelfwiseRecommender):
    pid = "anon-interactions-0001"
    book_a = _find_book_id(recommender, "The Hunger Games")
    book_b = _find_book_id(recommender, "The Great Gatsby")

    with _make_client(tmp_path, recommender) as client:
        # Like -> duplicate like prevented (idempotent).
        r1 = client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": book_a, "interactionType": "like"},
        )
        assert r1.status_code == 200
        assert r1.json()["action"] == "added"

        r2 = client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": book_a, "interactionType": "like"},
        )
        assert r2.status_code == 200
        assert r2.json()["action"] == "already_exists"
        assert r2.json()["interactions"]["liked"] == [book_a]

        # Dislike same book removes prior like automatically.
        r_dis = client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": book_a, "interactionType": "dislike"},
        )
        assert r_dis.json()["action"] == "added"
        assert book_a in r_dis.json()["interactions"]["disliked"]
        assert book_a not in r_dis.json()["interactions"]["liked"]

        # Shortlist & mark read on book_b.
        assert client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": book_b, "interactionType": "shortlist"},
        ).json()["action"] == "added"
        assert client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": book_b, "interactionType": "read"},
        ).json()["action"] == "added"

        # Undo every single interaction cleanly.
        assert client.delete(f"/api/profiles/{pid}/interactions/dislike/{book_a}").json()["action"] == "removed"
        assert client.delete(f"/api/profiles/{pid}/interactions/dislike/{book_a}").json()["action"] == "not_found"
        assert client.delete(f"/api/profiles/{pid}/interactions/shortlist/{book_b}").json()["action"] == "removed"
        assert client.delete(f"/api/profiles/{pid}/interactions/read/{book_b}").json()["action"] == "removed"

        final_profile = client.get(f"/api/profiles/{pid}").json()
        assert final_profile["interactions"] == {"liked": [], "disliked": [], "shortlisted": [], "read": []}


def test_unreachable_mongodb_falls_back_to_sqlite_without_data_loss(
    tmp_path: Path,
    recommender: ShelfwiseRecommender,
    monkeypatch: pytest.MonkeyPatch,
):
    pid = "anon-fallback-test-0001"
    book_id = _find_book_id(recommender, "The Hobbit")

    class _FakeAdmin:
        def command(self, _name: str) -> None:
            raise ConnectionError("Server selection timed out (simulated)")

    class _FakeMongoClient:
        def __init__(self, _uri: str, serverSelectionTimeoutMS: int = 2000) -> None:
            self.admin = _FakeAdmin()

    class _FakePyMongo:
        @staticmethod
        def has_c() -> bool:
            return False

    monkeypatch.setattr(
        profile_store,
        "_import_pymongo",
        lambda: (_FakePyMongo, 1, _FakeMongoClient, RuntimeError),
    )

    with _make_client(
        tmp_path,
        recommender,
        mongodb_uri="mongodb://127.0.0.1:27019",
        db_name="fallback.db",
    ) as client:
        health = client.get("/api/health").json()
        assert health["storageBackend"] == "sqlite_fallback"
        assert "MongoDB unavailable" in (health["fallbackReason"] or "")

        add = client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": book_id, "interactionType": "shortlist"},
        )
        assert add.status_code == 200
        assert add.json()["storageBackend"] == "sqlite_fallback"

        shelf = client.get(f"/api/profiles/{pid}/shelf").json()
        assert book_id in shelf["interactions"]["shortlisted"]


def test_blocked_pymongo_extension_falls_back_to_sqlite(
    tmp_path: Path,
    recommender: ShelfwiseRecommender,
    monkeypatch: pytest.MonkeyPatch,
):
    pid = "anon-blocked-ext-0001"
    book_id = _find_book_id(recommender, "Dune")

    def _blocked_import():
        raise ImportError("DLL load failed while importing _cbson: policy blocked")

    monkeypatch.setattr(profile_store, "_import_pymongo", _blocked_import)

    with _make_client(
        tmp_path,
        recommender,
        mongodb_uri="mongodb://127.0.0.1:27017",
        db_name="blocked_ext.db",
    ) as client:
        health = client.get("/api/health").json()
        assert health["storageBackend"] == "sqlite_fallback"
        assert "unavailable or blocked" in (health["fallbackReason"] or "")

        res = client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": book_id, "interactionType": "like"},
        )
        assert res.status_code == 200
        assert book_id in res.json()["interactions"]["liked"]


def test_recommendations_shift_after_like_and_dislike_and_exclusions(
    tmp_path: Path, recommender: ShelfwiseRecommender
):
    pid = "anon-personalize-0001"
    hobbit = _find_book_id(recommender, "The Hobbit")
    pride = _find_book_id(recommender, "Pride and Prejudice")
    gatsby = _find_book_id(recommender, "The Great Gatsby")

    with _make_client(tmp_path, recommender) as client:
        baseline = client.post(
            "/api/recommendations",
            json={"profileId": pid, "discoveryScore": 50, "topN": 6},
        ).json()
        baseline_ids = [b["bookId"] for b in baseline["recommendations"]]

        # Like The Hobbit (fantasy) -> recommendations change & explain overlap.
        client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": hobbit, "interactionType": "like"},
        )
        after_like = client.post(
            "/api/recommendations",
            json={"profileId": pid, "discoveryScore": 50, "topN": 6},
        ).json()
        after_like_ids = [b["bookId"] for b in after_like["recommendations"]]
        assert after_like["personalized"] is True
        assert after_like_ids != baseline_ids
        assert hobbit not in after_like_ids
        assert any("liked" in b["explanation"].lower() for b in after_like["recommendations"])

        # Dislike a top recommended book & mark another read -> both excluded.
        disliked_target = after_like_ids[0]
        read_target = after_like_ids[1]
        client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": disliked_target, "interactionType": "dislike"},
        )
        client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": read_target, "interactionType": "read"},
        )
        # Also dislike Pride and Prejudice to confirm negative shift works.
        client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": pride, "interactionType": "dislike"},
        )
        client.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": gatsby, "interactionType": "read"},
        )

        after_neg = client.post(
            "/api/recommendations",
            json={"profileId": pid, "discoveryScore": 50, "topN": 8},
        ).json()
        after_neg_ids = [b["bookId"] for b in after_neg["recommendations"]]
        assert disliked_target not in after_neg_ids
        assert read_target not in after_neg_ids
        assert pride not in after_neg_ids
        assert gatsby not in after_neg_ids

        # Author diversity: no duplicate primary author in small result set.
        authors = [b["authors"].split(",")[0].strip().lower() for b in after_neg["recommendations"]]
        assert len(authors) == len(set(authors))


def test_discovery_slider_shifts_popularity(tmp_path: Path, recommender: ShelfwiseRecommender):
    pid = "anon-discovery-0001"
    with _make_client(tmp_path, recommender) as client:
        familiar = client.post(
            "/api/recommendations",
            json={
                "profileId": pid,
                "genres": ["Fantasy"],
                "discoveryScore": 10,
                "qualityFilter": False,
                "topN": 8,
            },
        ).json()["recommendations"]

        gems = client.post(
            "/api/recommendations",
            json={
                "profileId": pid,
                "genres": ["Fantasy"],
                "discoveryScore": 95,
                "qualityFilter": False,
                "topN": 8,
            },
        ).json()["recommendations"]

        avg_pop_familiar = sum(b["scores"]["popularityPercentile"] for b in familiar) / len(familiar)
        avg_pop_gems = sum(b["scores"]["popularityPercentile"] for b in gems) / len(gems)
        assert avg_pop_gems < avg_pop_familiar


def test_shelf_survives_backend_restart(tmp_path: Path, recommender: ShelfwiseRecommender):
    pid = "anon-restart-test-0001"
    hobbit = _find_book_id(recommender, "The Hobbit")
    dune = _find_book_id(recommender, "Dune")

    # Session 1: write shelf data and close app completely.
    with _make_client(tmp_path, recommender, db_name="restart.db") as client_one:
        client_one.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": hobbit, "interactionType": "like"},
        )
        client_one.post(
            f"/api/profiles/{pid}/interactions",
            json={"bookId": dune, "interactionType": "shortlist"},
        )

    # Session 2: brand new FastAPI app instance pointing to same SQLite file.
    with _make_client(tmp_path, recommender, db_name="restart.db") as client_two:
        shelf = client_two.get(f"/api/profiles/{pid}/shelf").json()
        assert shelf["interactions"]["liked"] == [hobbit]
        assert shelf["interactions"]["shortlisted"] == [dune]
        assert any(b["bookId"] == hobbit for b in shelf["books"]["liked"])
        assert any(b["bookId"] == dune for b in shelf["books"]["shortlisted"])


def test_multiple_anonymous_profiles_are_isolated(tmp_path: Path, recommender: ShelfwiseRecommender):
    user_a = "anon-user-alpha-0001"
    user_b = "anon-user-bravo-0002"
    hobbit = _find_book_id(recommender, "The Hobbit")
    pride = _find_book_id(recommender, "Pride and Prejudice")

    with _make_client(tmp_path, recommender) as client:
        client.post(
            f"/api/profiles/{user_a}/interactions",
            json={"bookId": hobbit, "interactionType": "like"},
        )
        client.post(
            f"/api/profiles/{user_b}/interactions",
            json={"bookId": pride, "interactionType": "like"},
        )

        shelf_a = client.get(f"/api/profiles/{user_a}/shelf").json()
        shelf_b = client.get(f"/api/profiles/{user_b}/shelf").json()

        assert shelf_a["interactions"]["liked"] == [hobbit]
        assert shelf_b["interactions"]["liked"] == [pride]

        recs_a = client.post(
            "/api/recommendations",
            json={"profileId": user_a, "discoveryScore": 50, "topN": 6},
        ).json()["recommendations"]
        recs_b = client.post(
            "/api/recommendations",
            json={"profileId": user_b, "discoveryScore": 50, "topN": 6},
        ).json()["recommendations"]

        assert [r["bookId"] for r in recs_a] != [r["bookId"] for r in recs_b]
        assert all(pride not in [r["bookId"] for r in recs_a] for _ in [1])
