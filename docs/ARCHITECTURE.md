# Shelfwise Architecture

**Shelfwise – Book Recommendations Without the Slop** is a full-stack book discovery and personalization system built on the **Goodbooks-10k** dataset (`10,000` books, `5,976,479` ratings).

## High-Level System Diagram

```mermaid
flowchart LR
    U[Browser / Reader] --> FE[React + Vite Frontend]
    FE -->|/api proxy or VITE_API_BASE_URL| API[FastAPI Backend]

    subgraph Core["Backend Services"]
        API --> REC_SVC[Recommendation Service]
        API --> PROF[Resilient Profile Store]
        API --> META[Metadata Enrichment Service]
    end

    REC_SVC --> ENG[ShelfwiseRecommender\nDual TF-IDF Tag + Author]
    ENG --> DATA[(Goodbooks-10k CSVs\nlocal, git-ignored)]

    PROF -->|Default| SQLITE[(SQLite WAL\nshelfwise_profiles.db)]
    PROF -.->|Optional when MONGODB_URI set| MONGO[(MongoDB)]

    META --> MCACHE[(SQLite WAL\nshelfwise_metadata.db)]
    META -.->|Cache miss / CLI batch| OL[Open Library API]
    META -.->|Optional fallback| GB[Google Books API]
```

## Layers & Responsibilities

### 1. Frontend (`frontend/src/`)
- **Stack:** React 19, Vite 6, modern CSS (warm editorial palette — `#f7f5ef`, `#344b3d`, `#a56d48`, `Playfair Display` + `DM Sans`).
- **Anonymous identity:** Generates and persists a random UUID (`shelfwise.anonymous_profile_id`) in browser `localStorage`. No login, passwords, or PII.
- **Key modules:**
  - `api/client.js` — fetch wrapper for catalog, profiles, preferences, shelf, interactions, recommendations, and metadata status.
  - `components/PreferencePanel.jsx` — genres, real cleaned Goodbooks-10k tags, debounced 10k-book seed search, 4 discovery modes + `0–100` slider, and quality filter.
  - `components/BookCard.jsx` — real cover image with typographic fallback, rating stats, compact page count (when cached), honest explanation, relevance/popularity pills, and backend-synced interaction actions.
  - `components/BookDetailModal.jsx` — fetches enriched details on open (`GET /api/books/{id}?enrich=true`), omits empty stat tiles when unavailable, shows source badge (`Open Library` / `Google Books`), subjects, and cleaned tags.
  - `components/ShelfView.jsx` — tabbed personal shelf (`Liked`, `Shortlisted`, `Already read`, `Disliked`) backed by real API data, showing active storage backend.

### 2. Backend API (`backend/app/`)
- **Stack:** Python + FastAPI + Pydantic v2 + Uvicorn.
- **Routes:**
  - `routes/health.py` — `GET /api/health` (dataset status, active profile store, metadata cache counts).
  - `routes/books.py` — `GET /api/meta/filters`, `GET /api/books/search`, `GET /api/books/{book_id}`, `GET /api/books/{book_id}/similar`, `GET /api/metadata/status`, `POST /api/metadata/enrich`.
  - `routes/profiles.py` — `GET/POST /api/profiles/{id}`, `PUT /api/profiles/{id}/preferences`, `GET /api/profiles/{id}/shelf`, `POST /api/profiles/{id}/interactions`, `DELETE /api/profiles/{id}/interactions/{type}/{book_id}`.
  - `routes/recommendations.py` — `POST /api/recommendations`.
- **Service boundary:** Routes stay thin and delegate ranking to `backend/app/services/recommendation.py`, persistence to `backend/app/db/profile_store.py`, and enrichment to `backend/app/services/metadata_enrichment.py`.

### 3. Recommendation Engine (`engine/`)
- Existing standalone scripts (`clean_data.py`, `tag_cleaner.py`, `tfidf_recommender.py`, `hybrid_recommender.py`, etc.) are preserved untouched.
- `engine/content_based/recommender_service.py` wraps `clean_tag_list` and the dual TF-IDF model (`0.80` tag + `0.20` author cosine similarity) in a thread-safe, lazy-loaded `ShelfwiseRecommender`:
  - Uses `scikit-learn`'s `TfidfVectorizer` when available, with an exact `numpy` + `scipy.sparse` fallback (smooth IDF + L2 norm) when platform policy blocks compiled sklearn extensions.
  - Combines **seed similarity**, **genre/tag query vector**, **positive interaction centroids** (`like` weight `1.0`, `shortlist` weight `0.55`), and **negative repulsion** (`dislike` weight `-0.85`).
  - Excludes `seed`, `liked`, `read`, and `disliked` books by default.
  - Separates **personal relevance** from **popularity percentile** (log-scaled `ratings_count`) so the discovery slider (`0–100`) genuinely shifts between familiar titles and lower-profile relevant picks.
  - Applies two-pass **primary author diversity** (`max_per_author=1`).
  - Produces factual **explanations** citing shared cleaned tags, matching authors, and actual rating counts — never fabricated mood/pace claims.

### 4. Persistence (`backend/app/db/`)
Two separate SQLite WAL databases keep user data and external cache cleanly isolated (both git-ignored under `data/cache/`):
- **Profiles (`profile_store.py` → `shelfwise_profiles.db`):**
  - **SQLite is the default** (`storageBackend: "sqlite"`). PyMongo is **never imported** unless `MONGODB_URI` is explicitly set.
  - If `MONGODB_URI` is set but unavailable, blocked (e.g., Windows Smart App Control warning on unsigned `_cbson.pyd`), or fails at runtime, `ResilientProfileStore` logs a warning and falls back to durable SQLite (`storageBackend: "sqlite_fallback"`).
  - Atomic mutual exclusion between `like` and `dislike`; composite primary key `(profile_id, book_id, interaction_type)` prevents duplicates.
- **Metadata Cache (`metadata_cache.py` → `shelfwise_metadata.db`):**
  - Tables: `book_metadata_cache` and `enrichment_state` (`last_offset` resume marker).
  - Per-status retry policies: `enriched` (permanent), `partial` (3 days), `missing` (7 days), `failed` (6 hours).
  - Merge-preserving upserts never overwrite valid cached fields with `null`/empty values or downgrade enriched records on transient failures.

### 5. External Metadata Enrichment (`backend/app/services/metadata_enrichment.py`)
- **Primary provider:** Open Library (no API key required).
- **Optional fallback:** Google Books (fills only missing fields; optional `GOOGLE_BOOKS_API_KEY`).
- **Strict matching priority:**
  1. Validated ISBN-13 (rejects Goodbooks-10k float-rounded check-digit errors)
  2. Validated ISBN-10 (restores Goodbooks-10k stripped leading zeros)
  3. Cached verified Open Library `workKey`
  4. Validated **title + author** search fallback (never title-only)
- **Fast read paths:** Search, recommendations, similar books, and shelf endpoints perform bulk cache-only `get_many()` lookups with zero external HTTP calls.
- **Rate limiting & resilience:** Request spacing (`0.35s` default), bounded exponential backoff on `429`/`502`/`503`/`504`, `Retry-After` guard, and incremental resumable CLI batching (`--limit`, `--batch-size`, `--resume`).

## Security & Git Hygiene
- No passwords, accounts, or PII stored.
- `.gitignore` excludes `data/raw/*.csv`, `data/processed/*.csv`, `data/cache/`, `*.db`, `.venv/`, `frontend/node_modules/`, `frontend/dist/`, and `.env`.
- Original `readme.in` planning document is preserved alongside `README.md`.
