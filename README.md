# Shelfwise — Book Recommendations Without the Slop

**Explainable, popularity-debiased book recommendations built on Goodbooks-10k, FastAPI, and React.**

Tell Shelfwise what genres, cleaned reader tags, and seed books you enjoy — then dial the discovery slider between familiar matches and lower-profile picks. Every recommendation explains *why* it appeared using real tags, authors, and ratings, and adapts as you like, shortlist, dislike, or mark books read. No login required.

> See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full system design, data flow, and persistence architecture. (Original planning notes remain in [readme.in](readme.in).)

---

## Current Status

- **Phases 0–1 (Setup & Frontend):** Complete — Linux-safe PascalCase React + Vite UI, responsive editorial design, live 10k-book search, tabbed `My Shelf`.
- **Dataset Recovery:** Complete — Goodbooks-10k validated & cleaned (`10,000` books, `5,976,479` ratings; git-ignored).
- **Phases 2–6 (API, Profiles, Interactions & Personalization):** Complete — FastAPI endpoints, anonymous `localStorage` profiles, SQLite default store + optional lazy-loaded MongoDB fallback, interaction-based TF-IDF personalization, honest explanations.
- **Phase 7 (Open Library Metadata Enrichment):** Core service + persistent cache + 50-book verified test batch complete (`46` enriched, `2` partial, `2` transient failures, `0` incorrect matches; scaling beyond 50 books is gated behind manual batch runs).
- **Automated Tests:** `21/21` `pytest` tests passing (mocked external APIs), `vite build` passing.
- **Not yet started:** Collaborative filtering on `ratings_clean.csv`, quantitative anti-slop evaluation report, deployment configs (`Dockerfile`, cloud hosting).

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite 6, modern CSS (`Playfair Display` + `DM Sans`) |
| Backend | Python, FastAPI, Pydantic v2, Uvicorn |
| Recommender | Pandas, NumPy, SciPy, Scikit-learn (with `numpy`/`scipy.sparse` TF-IDF fallback) |
| Storage | SQLite (WAL mode, default) + optional lazy-loaded MongoDB (`pymongo`) |
| Metadata | Open Library API (primary) + Google Books API (optional fallback), cached in SQLite |
| Dataset | [Goodbooks-10k](https://github.com/zygmuntz/goodbooks-10k) (excluded from Git) |
| Testing | `pytest` + FastAPI `TestClient` (httpx mock transports) |

---

## Quick Start (Local Development)

### 1. Python environment & dataset

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# Verify, download, and clean Goodbooks-10k into data/raw/ and data/processed/
python -m engine.preprocessing.fetch_dataset --download --preprocess
```

> If automatic download fails, manually place `books.csv`, `ratings.csv`, `tags.csv`, `book_tags.csv`, and `to_read.csv` in `data/raw/` and run `python -m engine.preprocessing.fetch_dataset --preprocess`. Large CSVs and SQLite caches are ignored by `.gitignore`.

### 2. Start FastAPI backend

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --port 8000
```

SQLite is used automatically at `data/cache/shelfwise_profiles.db`. To enable optional MongoDB instead, install `pymongo` and set `MONGODB_URI` (see below). If MongoDB is unreachable or blocked, Shelfwise warns clearly and falls back to SQLite without losing data.

### 3. Start Vite frontend

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173/** — Vite proxies `/api/*` directly to FastAPI on `http://127.0.0.1:8000`.

---

## Optional Metadata Enrichment CLI

Enrichment runs incrementally and never fetches all 10,000 books on server startup:

```powershell
# View cache statistics and resume offset
.\.venv\Scripts\python.exe -m backend.app.services.metadata_enrichment --stats

# Enrich next batch with an explicit cap
.\.venv\Scripts\python.exe -m backend.app.services.metadata_enrichment --limit 50 --batch-size 50 --resume

# Retry specific book IDs
.\.venv\Scripts\python.exe -m backend.app.services.metadata_enrichment --book-ids 6,56
```

---

## API Overview

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Dataset status, active storage backend, metadata cache counts |
| `GET` | `/api/meta/filters` | Genres + top cleaned Goodbooks-10k tags |
| `GET` | `/api/books/search?q=&limit=` | Fast catalog search (bulk cache-only metadata merge) |
| `GET` | `/api/books/{book_id}?enrich=true` | Book details merged with cached/on-demand Open Library metadata |
| `GET` | `/api/books/{book_id}/similar?limit=` | Hybrid tag + author similar books |
| `GET` | `/api/metadata/status` | Metadata cache breakdown & provider info |
| `POST` | `/api/metadata/enrich` | Trigger bounded incremental enrichment batch (`batchSize <= 50`) |
| `POST` / `GET` | `/api/profiles/{profile_id}` | Get or create anonymous profile |
| `PUT` | `/api/profiles/{profile_id}/preferences` | Save genres, tags, seed books, discovery score, quality filter |
| `GET` | `/api/profiles/{profile_id}/shelf` | Retrieve shelf hydrated with real book metadata |
| `POST` | `/api/profiles/{profile_id}/interactions` | Idempotently add `like`, `dislike`, `shortlist`, or `read` |
| `DELETE` | `/api/profiles/{profile_id}/interactions/{type}/{book_id}` | Undo an interaction |
| `POST` | `/api/recommendations` | Profile-scoped personalized recommendations with explanations |

---

## Environment Variables (All Optional)

| Variable | Default | Purpose |
|---|---|---|
| `MONGODB_URI` | *(unset)* | Enable optional MongoDB profile store (lazy-loaded) |
| `MONGODB_DB_NAME` | `shelfwise` | MongoDB database name |
| `MONGODB_TIMEOUT_MS` | `2000` | Fast-fail ping timeout before SQLite fallback |
| `SHELFWISE_SQLITE_PATH` | `data/cache/shelfwise_profiles.db` | Local profile/interaction SQLite path |
| `SHELFWISE_METADATA_DB_PATH` | `data/cache/shelfwise_metadata.db` | Local metadata cache SQLite path |
| `GOOGLE_BOOKS_API_KEY` | *(unset)* | Optional key to reduce `HTTP 429` limits on fallback |
| `METADATA_REQUEST_INTERVAL_SEC` | `0.35` | Minimum delay between external metadata requests |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |

> **Windows note:** If Windows Smart App Control warns about PyMongo's unsigned `_cbson.cp314-win_amd64.pyd` wheel, leave `MONGODB_URI` unset (SQLite default never imports PyMongo) or install PyMongo from source with `python setup.py --no_ext install`.

---

## Running Tests & Production Build

```powershell
# Backend tests (21 mocked/isolated tests — no live API calls required)
.\.venv\Scripts\python.exe -m pytest backend/tests -v

# Frontend production build
cd frontend
npm run build
```

---

## Repository Layout

```text
├── backend/
│   ├── app/
│   │   ├── config.py
│   │   ├── main.py
│   │   ├── schemas.py
│   │   ├── db/                 # profile_store.py, metadata_cache.py
│   │   ├── routes/             # health, books, profiles, recommendations
│   │   └── services/           # recommendation.py, metadata_enrichment.py
│   └── tests/                  # test_shelfwise.py, test_metadata_enrichment.py
├── docs/
│   └── ARCHITECTURE.md
├── engine/
│   ├── preprocessing/          # load_data.py, clean_data.py, fetch_dataset.py
│   └── content_based/          # tag_cleaner.py, hybrid_recommender.py, recommender_service.py
├── frontend/
│   └── src/                    # App.jsx, App.css, api/, components/, data/, utils/
├── data/                       # raw/, processed/, cache/ (git-ignored)
├── README.md
└── requirements.txt
```

---

*Built for people who'd rather read than scroll.*
