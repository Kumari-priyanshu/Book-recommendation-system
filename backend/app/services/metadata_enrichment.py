"""External book metadata enrichment via Open Library (primary) and Google Books (fallback).

Design rules:
- Never fabricate missing metadata; unavailable fields remain None.
- Preserve existing valid Goodbooks-10k fields (title, authors, ratings, tags, year, ISBN).
- Normalize ISBN-10 carefully (Goodbooks-10k strips leading zeros from numeric ISBNs
  and float-rounds ISBN-13 check digits, so ISBN-10 is validated first).
- Cache every lookup result in MetadataCache with retry policies per status.
- Rate-limit requests and support incremental batch enrichment via CLI or API.

CLI usage (from repo root):
    python -m backend.app.services.metadata_enrichment --stats
    python -m backend.app.services.metadata_enrichment --batch-size 20
    python -m backend.app.services.metadata_enrichment --book-ids 1,4,7
"""

from __future__ import annotations

import argparse
import html
import logging
import re
import time
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import httpx

from backend.app.config import get_settings
from backend.app.db.metadata_cache import MetadataCache

logger = logging.getLogger(__name__)

OPEN_LIBRARY_BASE = "https://openlibrary.org"
GOOGLE_BOOKS_BASE = "https://www.googleapis.com/books/v1/volumes"
USER_AGENT = "Shelfwise-Book-Recommender/0.7 (metadata-enrichment)"

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_YEAR_RE = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")
_NON_WORD_RE = re.compile(r"[^a-z0-9]+")

ENRICHABLE_FIELDS: Tuple[str, ...] = (
    "description",
    "pageCount",
    "subjects",
    "publishedDate",
    "publicationYear",
    "publisher",
    "isbn",
    "externalCoverUrl",
)


def normalize_isbn10(raw: Any) -> Optional[str]:
    """Normalize Goodbooks-10k ISBN-10 strings, restoring stripped leading zeros."""
    if raw is None:
        return None
    text = str(raw).strip().upper()
    if not text or text == "NAN":
        return None
    if text.endswith(".0"):
        text = text[:-2]
    text = text.replace("-", "").replace(" ", "")
    if not re.match(r"^[0-9]{1,9}[0-9X]$", text) and not re.match(r"^[0-9]{1,10}$", text):
        return None
    if len(text) < 10:
        # Only zero-pad purely numeric ISBNs or ones ending in X.
        text = text.zfill(10)
    if len(text) != 10 or not re.match(r"^[0-9]{9}[0-9X]$", text):
        return None
    # Verify ISBN-10 check digit.
    total = sum((10 - i) * (10 if ch == "X" else int(ch)) for i, ch in enumerate(text))
    if total % 11 != 0:
        return None
    return text


def normalize_isbn13(raw: Any) -> Optional[str]:
    """Validate ISBN-13 strictly (rejects float-rounded values with bad check digits)."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.upper() == "NAN":
        return None
    if text.endswith(".0"):
        text = text[:-2]
    text = text.replace("-", "").replace(" ", "")
    if not re.match(r"^[0-9]{13}$", text):
        return None
    total = sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(text))
    if total % 10 != 0:
        return None
    return text


def _clean_text(value: Any, *, max_len: int = 2000) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("value")
    if not isinstance(value, str):
        return None
    cleaned = html.unescape(_HTML_TAG_RE.sub(" ", value))
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def _clean_page_count(value: Any) -> Optional[int]:
    try:
        num = int(value)
    except (TypeError, ValueError):
        return None
    if 1 <= num <= 20000:
        return num
    return None


def _extract_year(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int):
        current_year = datetime.now(timezone.utc).year + 2
        return value if 1000 <= value <= current_year else None
    match = _YEAR_RE.search(str(value))
    if not match:
        return None
    year = int(match.group(1))
    current_year = datetime.now(timezone.utc).year + 2
    return year if 1000 <= year <= current_year else None


def _clean_subjects(raw_subjects: Any, *, limit: int = 12) -> Optional[List[str]]:
    if not isinstance(raw_subjects, list):
        return None
    seen = set()
    cleaned: List[str] = []
    for item in raw_subjects:
        if not isinstance(item, str):
            continue
        text = _WHITESPACE_RE.sub(" ", item).strip()
        if not text or len(text) > 60:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) >= limit:
            break
    return cleaned or None


def _clean_cover_url(url: Any) -> Optional[str]:
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if cleaned.startswith("http://"):
        cleaned = "https://" + cleaned[len("http://") :]
    if not cleaned.startswith("https://"):
        return None
    return cleaned


def _title_tokens(title: str) -> set[str]:
    # Strip Goodbooks series suffix like "(The Hunger Games, #1)".
    base = re.sub(r"\([^)]*\)", " ", str(title or "")).lower()
    base = _NON_WORD_RE.sub(" ", base)
    stop = {"the", "a", "an", "of", "and", "to", "in", "for"}
    return {tok for tok in base.split() if tok and tok not in stop}


def _titles_match(expected_title: str, candidate_title: str) -> bool:
    exp = _title_tokens(expected_title)
    cand = _title_tokens(candidate_title)
    if not exp or not cand:
        return False
    overlap = len(exp.intersection(cand))
    return overlap / len(exp) >= 0.6


def sanitize_metadata(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and normalize metadata dictionary, keeping unavailable fields None."""
    isbn10 = normalize_isbn10(raw.get("isbn"))
    isbn13 = normalize_isbn13(raw.get("isbn"))
    pub_date = _clean_text(raw.get("publishedDate"), max_len=40)
    pub_year = _extract_year(raw.get("publicationYear")) or _extract_year(pub_date)
    return {
        "description": _clean_text(raw.get("description"), max_len=2400),
        "pageCount": _clean_page_count(raw.get("pageCount")),
        "subjects": _clean_subjects(raw.get("subjects")),
        "publishedDate": pub_date,
        "publicationYear": pub_year,
        "publisher": _clean_text(raw.get("publisher"), max_len=140),
        "isbn": isbn10 or isbn13,
        "externalCoverUrl": _clean_cover_url(raw.get("externalCoverUrl")),
    }


def _has_any_metadata(meta: Dict[str, Any]) -> bool:
    return any(meta.get(field) is not None for field in ENRICHABLE_FIELDS)


def _is_complete_enough(meta: Dict[str, Any]) -> bool:
    return bool(meta.get("description") and meta.get("pageCount") and meta.get("subjects"))


def _classify_status(meta: Dict[str, Any]) -> str:
    if not _has_any_metadata(meta):
        return "missing"
    if meta.get("description") and (meta.get("pageCount") or meta.get("subjects")):
        return "enriched"
    return "partial"


def merge_book_with_metadata(book: Dict[str, Any], cached_entry: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge cached external metadata onto a Goodbooks-10k book without overwriting valid data."""
    merged = dict(book)
    meta = (cached_entry or {}).get("metadata") or {}

    merged["description"] = meta.get("description") or book.get("description")
    merged["pageCount"] = meta.get("pageCount") or book.get("pageCount")
    merged["publisher"] = meta.get("publisher") or None
    merged["publishedDate"] = meta.get("publishedDate") or None
    merged["subjects"] = meta.get("subjects") or None
    merged["externalCoverUrl"] = meta.get("externalCoverUrl") or None
    merged["metadataSource"] = (cached_entry or {}).get("source")
    merged["metadataStatus"] = (cached_entry or {}).get("status")

    # Preserve existing Goodbooks-10k identifiers/year; fill only if missing.
    if not merged.get("publicationYear") and meta.get("publicationYear"):
        merged["publicationYear"] = meta["publicationYear"]

    normalized_existing_isbn = normalize_isbn10(merged.get("isbn")) or normalize_isbn13(
        merged.get("isbn13")
    )
    if normalized_existing_isbn:
        merged["isbn"] = normalized_existing_isbn
    elif meta.get("isbn"):
        merged["isbn"] = meta["isbn"]

    return merged


class MetadataEnrichmentService:
    """Fetches, validates, caches, and merges external book metadata safely."""

    def __init__(
        self,
        cache: MetadataCache,
        *,
        timeout_sec: float = 8.0,
        request_interval_sec: float = 0.35,
        google_books_api_key: str = "",
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.request_interval_sec = request_interval_sec
        self.google_books_api_key = google_books_api_key.strip()
        self._external_client = http_client
        self._rate_lock = Lock()
        self._last_request_ts = 0.0

    def _get_json(self, url: str, *, params: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str], int]:
        """Perform rate-limited GET returning (json_dict, error_message, status_code)."""
        with self._rate_lock:
            if self.request_interval_sec > 0:
                elapsed = time.monotonic() - self._last_request_ts
                if elapsed < self.request_interval_sec:
                    time.sleep(self.request_interval_sec - elapsed)
            self._last_request_ts = time.monotonic()

        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        try:
            if self._external_client is not None:
                response = self._external_client.get(url, params=params, headers=headers, timeout=self.timeout_sec)
            else:
                with httpx.Client(timeout=self.timeout_sec, follow_redirects=True) as client:
                    response = client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            return None, f"{type(exc).__name__}: {exc}", 0

        if response.status_code == 404:
            return None, None, 404
        if response.status_code >= 400:
            return None, f"HTTP {response.status_code}", response.status_code

        try:
            data = response.json()
        except ValueError as exc:
            return None, f"Invalid JSON ({exc})", response.status_code

        if not isinstance(data, dict):
            return None, "Unexpected non-object JSON payload", response.status_code
        return data, None, response.status_code

    def _fetch_open_library(self, book: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        """Return (sanitized_metadata, had_transport_error) from Open Library."""
        raw: Dict[str, Any] = {}
        had_error = False
        work_key: Optional[str] = None

        isbn10 = normalize_isbn10(book.get("isbn"))
        isbn13 = normalize_isbn13(book.get("isbn13"))
        isbn_candidates = [c for c in (isbn10, isbn13) if c]

        # 1. Try edition lookup by validated ISBN.
        for isbn in isbn_candidates:
            edition, err, status = self._get_json(f"{OPEN_LIBRARY_BASE}/isbn/{isbn}.json")
            if err:
                had_error = True
                logger.debug("Open Library ISBN lookup failed for %s: %s", isbn, err)
                continue
            if status == 404 or not edition:
                continue

            raw["pageCount"] = edition.get("number_of_pages")
            raw["publishedDate"] = edition.get("publish_date")
            publishers = edition.get("publishers")
            if isinstance(publishers, list) and publishers:
                raw["publisher"] = publishers[0]
            raw["subjects"] = edition.get("subjects")
            raw["description"] = edition.get("description")
            raw["isbn"] = (
                (edition.get("isbn_10") or [None])[0]
                if isinstance(edition.get("isbn_10"), list)
                else isbn
            ) or isbn
            covers = edition.get("covers")
            if isinstance(covers, list) and covers and isinstance(covers[0], int) and covers[0] > 0:
                raw["externalCoverUrl"] = f"https://covers.openlibrary.org/b/id/{covers[0]}-L.jpg"

            works = edition.get("works")
            if isinstance(works, list) and works and isinstance(works[0], dict):
                wk = works[0].get("key")
                if isinstance(wk, str) and wk.startswith("/works/"):
                    work_key = wk
            break

        # 2. If no ISBN match yet, try Open Library search by base title + primary author.
        if not work_key and not _has_any_metadata(sanitize_metadata(raw)):
            clean_title = re.sub(r"\([^)]*\)", "", str(book.get("title") or "")).strip()
            primary_author = str(book.get("authors") or "").split(",")[0].strip()
            if clean_title:
                search_data, err, _ = self._get_json(
                    f"{OPEN_LIBRARY_BASE}/search.json",
                    params={
                        "title": clean_title,
                        "author": primary_author,
                        "limit": 3,
                        "fields": "key,title,author_name,first_publish_year,number_of_pages_median,publisher,subject,cover_i,isbn",
                    },
                )
                if err:
                    had_error = True
                    logger.debug("Open Library search failed for '%s': %s", clean_title, err)
                elif search_data and isinstance(search_data.get("docs"), list):
                    for doc in search_data["docs"]:
                        if not isinstance(doc, dict):
                            continue
                        if not _titles_match(book.get("title", ""), str(doc.get("title", ""))):
                            continue
                        wk = doc.get("key")
                        if isinstance(wk, str) and wk.startswith("/works/"):
                            work_key = wk
                        raw.setdefault("publicationYear", doc.get("first_publish_year"))
                        if not raw.get("pageCount"):
                            raw["pageCount"] = doc.get("number_of_pages_median")
                        if not raw.get("publisher") and isinstance(doc.get("publisher"), list) and doc["publisher"]:
                            raw["publisher"] = doc["publisher"][0]
                        if not raw.get("subjects") and isinstance(doc.get("subject"), list):
                            raw["subjects"] = doc["subject"]
                        if not raw.get("externalCoverUrl") and isinstance(doc.get("cover_i"), int):
                            raw["externalCoverUrl"] = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg"
                        if not raw.get("isbn") and isinstance(doc.get("isbn"), list):
                            for cand in doc["isbn"]:
                                norm = normalize_isbn10(cand)
                                if norm:
                                    raw["isbn"] = norm
                                    break
                        break

        # 3. Follow linked work record for authoritative description & subjects.
        if work_key and (not raw.get("description") or not raw.get("subjects")):
            work, err, _ = self._get_json(f"{OPEN_LIBRARY_BASE}{work_key}.json")
            if err:
                had_error = True
                logger.debug("Open Library work lookup failed for %s: %s", work_key, err)
            elif work:
                if not raw.get("description"):
                    raw["description"] = work.get("description")
                if not raw.get("subjects"):
                    raw["subjects"] = work.get("subjects")
                if not raw.get("externalCoverUrl"):
                    covers = work.get("covers")
                    if isinstance(covers, list) and covers and isinstance(covers[0], int) and covers[0] > 0:
                        raw["externalCoverUrl"] = f"https://covers.openlibrary.org/b/id/{covers[0]}-L.jpg"

        return sanitize_metadata(raw), had_error

    def _fetch_google_books(self, book: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        """Optional fallback provider filling only missing fields."""
        isbn10 = normalize_isbn10(book.get("isbn"))
        clean_title = re.sub(r"\([^)]*\)", "", str(book.get("title") or "")).strip()
        primary_author = str(book.get("authors") or "").split(",")[0].strip()

        if isbn10:
            query = f"isbn:{isbn10}"
        elif clean_title:
            query = f"intitle:{clean_title}"
            if primary_author:
                query += f"+inauthor:{primary_author}"
        else:
            return sanitize_metadata({}), False

        params: Dict[str, Any] = {"q": query, "maxResults": 3}
        if self.google_books_api_key:
            params["key"] = self.google_books_api_key

        data, err, _ = self._get_json(GOOGLE_BOOKS_BASE, params=params)
        if err:
            logger.debug("Google Books fallback failed for book %s: %s", book.get("bookId"), err)
            return sanitize_metadata({}), True

        items = (data or {}).get("items")
        if not isinstance(items, list):
            return sanitize_metadata({}), False

        for item in items:
            if not isinstance(item, dict):
                continue
            info = item.get("volumeInfo")
            if not isinstance(info, dict):
                continue
            if not isbn10 and not _titles_match(book.get("title", ""), str(info.get("title", ""))):
                continue

            image_links = info.get("imageLinks") or {}
            cover_url = image_links.get("thumbnail") or image_links.get("smallThumbnail")
            raw_isbn = None
            identifiers = info.get("industryIdentifiers")
            if isinstance(identifiers, list):
                for ident in identifiers:
                    if isinstance(ident, dict) and ident.get("type") == "ISBN_10":
                        raw_isbn = ident.get("identifier")
                        break

            return (
                sanitize_metadata(
                    {
                        "description": info.get("description"),
                        "pageCount": info.get("pageCount"),
                        "subjects": info.get("categories"),
                        "publishedDate": info.get("publishedDate"),
                        "publisher": info.get("publisher"),
                        "isbn": raw_isbn,
                        "externalCoverUrl": cover_url,
                    }
                ),
                False,
            )

        return sanitize_metadata({}), False

    def enrich_book(self, book: Dict[str, Any], *, force: bool = False) -> Tuple[Dict[str, Any], bool]:
        """Return (merged_book_payload, did_fetch_from_network)."""
        book_id = int(book["bookId"])
        cached = self.cache.get(book_id)
        if not force and self.cache.is_fresh(cached):
            return merge_book_with_metadata(book, cached), False

        ol_meta, ol_error = self._fetch_open_library(book)
        sources: List[str] = []
        if _has_any_metadata(ol_meta):
            sources.append("open_library")

        combined = dict(ol_meta)
        gb_error = False

        if not _is_complete_enough(combined):
            gb_meta, gb_error = self._fetch_google_books(book)
            filled_from_gb = False
            for field in ENRICHABLE_FIELDS:
                if combined.get(field) is None and gb_meta.get(field) is not None:
                    combined[field] = gb_meta[field]
                    filled_from_gb = True
            if filled_from_gb:
                sources.append("google_books")

        if _has_any_metadata(combined):
            status = _classify_status(combined)
            source = "+".join(sources) if sources else None
            last_error = None
        elif ol_error or gb_error:
            status = "failed"
            source = None
            parts = []
            if ol_error:
                parts.append("open_library unavailable")
            if gb_error:
                parts.append("google_books unavailable")
            last_error = "; ".join(parts)
        else:
            status = "missing"
            source = None
            last_error = None

        entry = self.cache.upsert(
            book_id,
            status=status,
            source=source,
            metadata=combined if _has_any_metadata(combined) else None,
            last_error=last_error,
        )
        return merge_book_with_metadata(book, entry), True

    def apply_cached(self, books: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Attach already-cached metadata without making any external HTTP calls."""
        if not books:
            return []
        cache_map = self.cache.get_many([int(b["bookId"]) for b in books])
        return [merge_book_with_metadata(b, cache_map.get(int(b["bookId"]))) for b in books]

    def enrich_batch(
        self,
        books: Sequence[Dict[str, Any]],
        *,
        batch_size: int = 20,
        force: bool = False,
        progress_cb: Optional[Callable[[Dict[str, Any], str], None]] = None,
    ) -> Dict[str, Any]:
        """Incrementally enrich up to `batch_size` books and return run counts."""
        processed = 0
        enriched = 0
        partial = 0
        missing = 0
        skipped = 0
        failed = 0
        errors: List[Dict[str, Any]] = []

        target_books = list(books)
        for book in target_books:
            if processed >= batch_size:
                break
            book_id = int(book["bookId"])
            existing = self.cache.get(book_id)
            if not force and self.cache.is_fresh(existing):
                skipped += 1
                if progress_cb:
                    progress_cb(book, "skipped")
                continue

            processed += 1
            merged, _ = self.enrich_book(book, force=force)
            status = merged.get("metadataStatus") or "missing"
            if status == "enriched":
                enriched += 1
            elif status == "partial":
                partial += 1
            elif status == "failed":
                failed += 1
                latest = self.cache.get(book_id)
                errors.append({"bookId": book_id, "title": book.get("title"), "error": (latest or {}).get("last_error")})
            else:
                missing += 1

            logger.info(
                "[enrich] book_id=%d title=%r status=%s source=%s",
                book_id,
                book.get("title"),
                status,
                merged.get("metadataSource"),
            )
            if progress_cb:
                progress_cb(merged, status)

        summary = {
            "processed": processed,
            "enriched": enriched,
            "partial": partial,
            "missing": missing,
            "skipped": skipped,
            "failed": failed,
            "errors": errors,
            "cacheStats": self.cache.stats(),
        }
        logger.info(
            "Batch enrichment finished — processed=%d enriched=%d partial=%d missing=%d skipped=%d failed=%d",
            processed,
            enriched,
            partial,
            missing,
            skipped,
            failed,
        )
        return summary


def _cli() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(description="Incrementally enrich Goodbooks-10k metadata.")
    parser.add_argument("--batch-size", type=int, default=15, help="Max uncached books to fetch.")
    parser.add_argument("--offset", type=int, default=0, help="Starting index into catalog.")
    parser.add_argument("--book-ids", type=str, default="", help="Comma-separated book IDs.")
    parser.add_argument("--force", action="store_true", help="Re-fetch even if fresh in cache.")
    parser.add_argument("--stats", action="store_true", help="Print cache stats only.")
    args = parser.parse_args()

    settings = get_settings()
    cache = MetadataCache(
        settings.metadata_db_path,
        missing_retry_days=settings.metadata_missing_retry_days,
        partial_retry_days=settings.metadata_partial_retry_days,
        failed_retry_hours=settings.metadata_failed_retry_hours,
    )
    try:
        if args.stats:
            print("Metadata cache stats:", cache.stats())
            return

        from engine.content_based.recommender_service import get_recommender

        rec = get_recommender()
        rec.ensure_loaded()
        if args.book_ids.strip():
            ids = [int(x.strip()) for x in args.book_ids.split(",") if x.strip()]
            books = rec.get_books_by_ids(ids)
        else:
            # Default order: highest ratings_count first (most frequently viewed books).
            indices = rec.books["ratings_count"].fillna(0).argsort()[::-1]
            window = indices[args.offset :]
            books = [rec.serialize_book(int(i), include_tags=8) for i in window[: args.batch_size * 5]]

        service = MetadataEnrichmentService(
            cache,
            timeout_sec=settings.metadata_timeout_sec,
            request_interval_sec=settings.metadata_request_interval_sec,
            google_books_api_key=settings.google_books_api_key,
        )
        summary = service.enrich_batch(books, batch_size=args.batch_size, force=args.force)
        print(summary)
    finally:
        cache.close()


if __name__ == "__main__":
    _cli()
