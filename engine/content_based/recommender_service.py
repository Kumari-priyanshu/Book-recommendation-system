"""Reusable, lazy-loaded personalized recommendation service.

Wraps the existing Shelfwise content-based architecture (`tag_cleaner.clean_tag_list`
and dual TF-IDF tag + author matrices with 0.80 / 0.20 weights from
`engine/content_based/hybrid_recommender.py`) without modifying any standalone scripts.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
import pandas as pd
from scipy import sparse

from engine.content_based.tag_cleaner import clean_tag_list

# Prefer scikit-learn's TfidfVectorizer when available; fall back to an exact
# numpy/scipy implementation if a platform policy blocks sklearn C extensions.
try:
    from sklearn.feature_extraction.text import TfidfVectorizer as _SklearnTfidfVectorizer
except ImportError:
    _SklearnTfidfVectorizer = None

_TOKEN_RE = re.compile(r"(?u)\b\w\w+\b")
_MINIMAL_ENGLISH_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
        "had", "has", "have", "he", "her", "his", "in", "into", "is", "it",
        "its", "of", "on", "or", "our", "she", "so", "that", "the", "their",
        "them", "there", "these", "they", "this", "to", "was", "we", "were",
        "which", "with", "you", "your",
    }
)


class _SparseTfidfVectorizer:
    """Mathematically equivalent sparse TF-IDF fallback (smooth IDF + L2 norm)."""

    def __init__(self, stop_words: Optional[str] = "english", max_features: Optional[int] = None) -> None:
        self.stop_words = _MINIMAL_ENGLISH_STOP_WORDS if stop_words == "english" else frozenset()
        self.max_features = max_features
        self.vocabulary_: Dict[str, int] = {}
        self.idf_: Optional[np.ndarray] = None

    def _tokenize(self, text: str) -> List[str]:
        tokens = [tok.lower() for tok in _TOKEN_RE.findall(str(text or ""))]
        if self.stop_words:
            return [tok for tok in tokens if tok not in self.stop_words]
        return tokens

    def fit_transform(self, documents: Sequence[str]) -> sparse.csr_matrix:
        doc_tokens = [self._tokenize(doc) for doc in documents]
        n_docs = len(doc_tokens)

        term_counts: Counter[str] = Counter()
        df_counts: Counter[str] = Counter()
        for tokens in doc_tokens:
            term_counts.update(tokens)
            for unique_tok in set(tokens):
                df_counts[unique_tok] += 1

        if self.max_features is not None and len(term_counts) > self.max_features:
            kept = [term for term, _ in term_counts.most_common(self.max_features)]
        else:
            kept = list(term_counts.keys())
        kept.sort()

        self.vocabulary_ = {term: idx for idx, term in enumerate(kept)}
        vocab_size = len(self.vocabulary_)
        df = np.array([df_counts[term] for term in kept], dtype=np.float64)
        self.idf_ = np.log((1.0 + n_docs) / (1.0 + df)) + 1.0

        return self._build_matrix(doc_tokens, vocab_size)

    def transform(self, documents: Sequence[str]) -> sparse.csr_matrix:
        if self.idf_ is None:
            raise RuntimeError("Vectorizer must be fitted before transform().")
        doc_tokens = [self._tokenize(doc) for doc in documents]
        return self._build_matrix(doc_tokens, len(self.vocabulary_))

    def _build_matrix(self, doc_tokens: List[List[str]], vocab_size: int) -> sparse.csr_matrix:
        rows: List[int] = []
        cols: List[int] = []
        vals: List[float] = []

        for row_idx, tokens in enumerate(doc_tokens):
            counts: Counter[int] = Counter()
            for tok in tokens:
                col_idx = self.vocabulary_.get(tok)
                if col_idx is not None:
                    counts[col_idx] += 1
            if not counts:
                continue
            for col_idx, tf in counts.items():
                rows.append(row_idx)
                cols.append(col_idx)
                vals.append(float(tf) * float(self.idf_[col_idx]))

        mat = sparse.csr_matrix((vals, (rows, cols)), shape=(len(doc_tokens), vocab_size), dtype=np.float64)
        # L2 row normalization.
        row_norms = np.sqrt(np.asarray(mat.multiply(mat).sum(axis=1)).ravel())
        inv_norms = np.zeros_like(row_norms)
        np.divide(1.0, row_norms, out=inv_norms, where=row_norms > 1e-12)
        return sparse.diags(inv_norms).dot(mat).tocsr()


def _make_tfidf_vectorizer(*, max_features: Optional[int] = None):
    if _SklearnTfidfVectorizer is not None:
        return _SklearnTfidfVectorizer(stop_words="english", max_features=max_features)
    return _SparseTfidfVectorizer(stop_words="english", max_features=max_features)


def _linear_sim(row_vec: sparse.csr_matrix, matrix: sparse.csr_matrix) -> np.ndarray:
    """Cosine similarity for L2-normalized sparse row vs full matrix."""
    return np.asarray(row_vec.dot(matrix.T).toarray()).ravel().astype(np.float64)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Human-friendly genre labels mapped transparently to cleaned Goodbooks-10k tags.
GENRE_TAG_MAP: Dict[str, str] = {
    "Fantasy": "fantasy",
    "Romance": "romance",
    "Mystery": "mystery",
    "Thriller": "thriller",
    "Science Fiction": "science-fiction",
    "Historical Fiction": "historical-fiction",
    "Literary Fiction": "literary-fiction",
    "Young Adult": "young-adult",
    "Non-fiction": "non-fiction",
    "Horror": "horror",
    "Biography": "biography",
    "Contemporary": "contemporary",
}

EXPLANATION_NOISE_TAGS: Set[str] = {
    "default",
    "books-i-own",
    "library",
    "owned-books",
    "my-library",
    "my-books",
    "kindle",
    "ebook",
    "ebooks",
    "e-book",
    "e-books",
    "audiobook",
    "audiobooks",
    "audio",
    "to-buy",
    "wish-list",
    "shelfari-favorites",
    "i-own",
    "have",
    "finished",
    "abandoned",
    "borrowed",
    "calibre",
    "paperback",
    "hardcover",
    "favourites",
    "re-read",
    "reread",
    "series",
    "novel",
    "novels",
    "english",
    "literature",
    "general-fiction",
    "adult",
    "adult-fiction",
    "book-club",
}

COVER_THEMES: Tuple[str, ...] = (
    "cover-one",
    "cover-two",
    "cover-three",
    "cover-four",
    "cover-five",
    "cover-six",
)


def _safe_int(value: Any) -> Optional[int]:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any, decimals: int = 2) -> Optional[float]:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    try:
        return round(float(value), decimals)
    except (TypeError, ValueError):
        return None


def _safe_str(value: Any) -> Optional[str]:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    return text or None


def _primary_author(authors: str) -> str:
    return str(authors or "").split(",")[0].strip().lower()


def _clean_cover_url(url: Any) -> Optional[str]:
    text = _safe_str(url)
    if not text:
        return None
    if "nophoto" in text.lower():
        return None
    return text


def _normalize_scores(values: np.ndarray) -> np.ndarray:
    """Scale non-negative array into [0, 1] without blowing up flat vectors."""
    if values.size == 0:
        return values
    max_val = float(np.max(values))
    if max_val <= 1e-12:
        return np.zeros_like(values, dtype=np.float64)
    return values / max_val


def _mean_normalized_row(matrix, indices: Sequence[int]) -> Optional[np.ndarray]:
    """Return L2-normalized centroid row vector for given indices."""
    valid = [i for i in indices if 0 <= i < matrix.shape[0]]
    if not valid:
        return None
    centroid = np.asarray(matrix[valid].mean(axis=0)).ravel().astype(np.float64)
    norm = float(np.linalg.norm(centroid))
    if norm <= 1e-12:
        return None
    return centroid / norm


class ShelfwiseRecommender:
    """Thread-safe, lazy-loaded wrapper over Goodbooks-10k + dual TF-IDF model."""

    def __init__(
        self,
        books_path: Optional[Path] = None,
        book_tags_path: Optional[Path] = None,
        tags_path: Optional[Path] = None,
        tag_weight: float = 0.80,
        author_weight: float = 0.20,
        top_tags_per_book: int = 30,
    ) -> None:
        self.books_path = books_path or (PROJECT_ROOT / "data" / "processed" / "books_clean.csv")
        self.book_tags_path = book_tags_path or (PROJECT_ROOT / "data" / "raw" / "book_tags.csv")
        self.tags_path = tags_path or (PROJECT_ROOT / "data" / "raw" / "tags.csv")
        self.tag_weight = tag_weight
        self.author_weight = author_weight
        self.top_tags_per_book = top_tags_per_book

        self._lock = Lock()
        self._loaded = False

        self.books: Optional[pd.DataFrame] = None
        self.book_id_to_idx: Dict[int, int] = {}
        self.tag_vectorizer = None
        self.author_vectorizer = None
        self.tag_matrix = None
        self.author_matrix = None
        self.popularity_percentile: Optional[np.ndarray] = None
        self.quality_score: Optional[np.ndarray] = None
        self.tag_sets: List[Set[str]] = []
        self.top_theme_tags: List[str] = []

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    @property
    def book_count(self) -> int:
        return 0 if self.books is None else len(self.books)

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if not self._loaded:
                self._load()

    def _load(self) -> None:
        for path in (self.books_path, self.book_tags_path, self.tags_path):
            if not path.exists():
                raise FileNotFoundError(f"Required dataset file not found: {path}")

        books = pd.read_csv(self.books_path)
        book_tags = pd.read_csv(self.book_tags_path)
        tags = pd.read_csv(self.tags_path)

        # Mirror hybrid_recommender.py tag merging & cleaning pipeline.
        merged_tags = book_tags.merge(tags, on="tag_id")
        merged_tags = merged_tags.sort_values("count", ascending=False)

        top_tags = (
            merged_tags.groupby("goodreads_book_id", sort=False)
            .head(self.top_tags_per_book)
            .groupby("goodreads_book_id")["tag_name"]
            .apply(list)
            .reset_index()
        )

        books = books.merge(top_tags, on="goodreads_book_id", how="left")
        books["tag_name"] = books["tag_name"].apply(
            lambda x: clean_tag_list(x) if isinstance(x, list) else []
        )
        books["authors"] = books["authors"].fillna("")
        books["title"] = books["title"].fillna("")
        books["clean_tags"] = books["tag_name"].apply(lambda x: " ".join(x))
        books["author_features"] = books["authors"].str.lower()

        # TF-IDF matrices (exact same config as hybrid_recommender.py).
        tag_vectorizer = _make_tfidf_vectorizer(max_features=20000)
        author_vectorizer = _make_tfidf_vectorizer()
        tag_matrix = tag_vectorizer.fit_transform(books["clean_tags"])
        author_matrix = author_vectorizer.fit_transform(books["author_features"])

        # Real popularity percentile (separate from personal relevance).
        ratings_count = pd.to_numeric(books["ratings_count"], errors="coerce").fillna(0).to_numpy()
        log_pop = np.log1p(np.maximum(ratings_count, 0.0))
        pop_ranks = pd.Series(log_pop).rank(pct=True).to_numpy(dtype=np.float64)

        # Bayesian-smoothed rating score (quality gate signal only).
        avg_ratings = pd.to_numeric(books["average_rating"], errors="coerce").fillna(0).to_numpy()
        global_mean = float(np.mean(avg_ratings[avg_ratings > 0])) if np.any(avg_ratings > 0) else 3.9
        m = 2500.0
        bayes = (ratings_count / (ratings_count + m)) * avg_ratings + (m / (ratings_count + m)) * global_mean
        bayes_min = float(np.min(bayes))
        bayes_max = float(np.max(bayes))
        if bayes_max > bayes_min:
            quality = (bayes - bayes_min) / (bayes_max - bayes_min)
        else:
            quality = np.zeros_like(bayes, dtype=np.float64)

        # Discover most common real cleaned tags (excluding genre names already shown).
        tag_counts: Dict[str, int] = {}
        tag_sets: List[Set[str]] = []
        for tlist in books["tag_name"]:
            tset = set(tlist)
            tag_sets.append(tset)
            for tag in tset:
                if len(tag) >= 3 and not tag.isdigit():
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1

        genre_tag_values = set(GENRE_TAG_MAP.values())
        exclude_meta_tags = EXPLANATION_NOISE_TAGS
        sorted_tags = [
            tag
            for tag, _ in sorted(tag_counts.items(), key=lambda kv: kv[1], reverse=True)
            if tag not in genre_tag_values and tag not in exclude_meta_tags
        ]

        books = books.reset_index(drop=True)
        self.books = books
        self.book_id_to_idx = {int(bid): idx for idx, bid in enumerate(books["book_id"])}
        self.tag_vectorizer = tag_vectorizer
        self.author_vectorizer = author_vectorizer
        self.tag_matrix = tag_matrix
        self.author_matrix = author_matrix
        self.popularity_percentile = pop_ranks
        self.quality_score = quality
        self.tag_sets = tag_sets
        self.top_theme_tags = sorted_tags[:24]
        self._loaded = True

    def _popularity_tier(self, idx: int) -> str:
        pop = float(self.popularity_percentile[idx])
        avg = float(self.books.iloc[idx]["average_rating"] or 0.0)
        count = _safe_int(self.books.iloc[idx]["ratings_count"]) or 0
        if pop <= 0.55 and avg >= 3.85 and count >= 1000:
            return "hidden-gem"
        if pop >= 0.80:
            return "well-known"
        return "balanced"

    def _derive_genres(self, tag_list: Sequence[str]) -> List[str]:
        tag_set = set(tag_list)
        matched = [label for label, tag in GENRE_TAG_MAP.items() if tag in tag_set]
        if matched:
            return matched[:3]
        return []

    def serialize_book(self, idx: int, *, include_tags: int = 10) -> Dict[str, Any]:
        row = self.books.iloc[idx]
        book_id = int(row["book_id"])
        tags_list = list(row["tag_name"])
        return {
            "bookId": book_id,
            "goodreadsBookId": _safe_int(row.get("goodreads_book_id")),
            "title": str(row["title"]),
            "originalTitle": _safe_str(row.get("original_title")),
            "authors": str(row["authors"]),
            "publicationYear": _safe_int(row.get("original_publication_year")),
            "languageCode": _safe_str(row.get("language_code")),
            "averageRating": _safe_float(row.get("average_rating"), 2) or 0.0,
            "ratingsCount": _safe_int(row.get("ratings_count")) or 0,
            "isbn": _safe_str(row.get("isbn")),
            "isbn13": _safe_str(row.get("isbn13")),
            "coverUrl": _clean_cover_url(row.get("image_url")),
            "coverTheme": COVER_THEMES[book_id % len(COVER_THEMES)],
            "genres": self._derive_genres(tags_list),
            "tags": tags_list[:include_tags],
            "popularityTier": self._popularity_tier(idx),
            "popularityPercentile": round(float(self.popularity_percentile[idx]), 3),
            # Metadata not present in Goodbooks-10k is explicitly left null.
            "description": None,
            "pageCount": None,
        }

    def get_book(self, book_id: int) -> Optional[Dict[str, Any]]:
        self.ensure_loaded()
        idx = self.book_id_to_idx.get(int(book_id))
        if idx is None:
            return None
        return self.serialize_book(idx, include_tags=18)

    def get_books_by_ids(self, book_ids: Sequence[int]) -> List[Dict[str, Any]]:
        self.ensure_loaded()
        items: List[Dict[str, Any]] = []
        for bid in book_ids:
            idx = self.book_id_to_idx.get(int(bid))
            if idx is not None:
                items.append(self.serialize_book(idx, include_tags=8))
        return items

    def has_book(self, book_id: int) -> bool:
        self.ensure_loaded()
        return int(book_id) in self.book_id_to_idx

    def get_filter_options(self) -> Dict[str, Any]:
        self.ensure_loaded()
        return {
            "genres": list(GENRE_TAG_MAP.keys()),
            "tags": list(self.top_theme_tags),
            "totalBooks": self.book_count,
        }

    def search_books(self, query: str, limit: int = 12) -> List[Dict[str, Any]]:
        self.ensure_loaded()
        q = query.strip().lower()
        if not q:
            # Return well-known starting titles when query is blank.
            top_indices = np.argsort(-self.books["ratings_count"].fillna(0).to_numpy())[:limit]
            return [self.serialize_book(int(i), include_tags=6) for i in top_indices]

        titles = self.books["title"].str.lower()
        authors = self.books["authors"].str.lower()
        exact_mask = titles == q
        starts_mask = titles.str.startswith(q, na=False)
        contains_mask = titles.str.contains(q, regex=False, na=False) | authors.str.contains(
            q, regex=False, na=False
        )

        # Rank: exact > prefix > substring, tie-broken by ratings_count.
        scores = (
            exact_mask.to_numpy(dtype=np.float64) * 3.0
            + starts_mask.to_numpy(dtype=np.float64) * 2.0
            + contains_mask.to_numpy(dtype=np.float64) * 1.0
        )
        matched_indices = np.where(scores > 0)[0]
        if matched_indices.size == 0:
            return []

        pop = self.books["ratings_count"].fillna(0).to_numpy(dtype=np.float64)
        order = sorted(
            matched_indices.tolist(),
            key=lambda i: (scores[i], pop[i]),
            reverse=True,
        )[:limit]
        return [self.serialize_book(i, include_tags=6) for i in order]

    def recommend_similar(
        self,
        book_id: int,
        top_n: int = 6,
        exclude_book_ids: Optional[Iterable[int]] = None,
    ) -> List[Dict[str, Any]]:
        """Direct wrapper matching hybrid_recommender.py for a single seed book."""
        return self.recommend_personalized(
            seed_book_ids=[book_id],
            read_book_ids=list(exclude_book_ids or []),
            top_n=top_n,
            discovery_score=35,
            quality_filter=False,
        )

    def _cosine_against_centroid(self, matrix, centroid: np.ndarray) -> np.ndarray:
        """Dot product of L2-normalized TF-IDF rows against an L2-normalized centroid."""
        return np.asarray(matrix.dot(centroid)).ravel().astype(np.float64)

    def _best_reference_explanation(
        self,
        candidate_idx: int,
        ref_indices: Sequence[Tuple[int, str]],
    ) -> Tuple[Optional[str], List[str]]:
        """Find the strongest real tag/author overlap with a user's reference books."""
        cand_tags = self.tag_sets[candidate_idx]
        cand_author = _primary_author(self.books.iloc[candidate_idx]["authors"])

        best_score = 0.0
        best_reason: Optional[str] = None
        best_shared: List[str] = []

        for ref_idx, label in ref_indices:
            if ref_idx == candidate_idx:
                continue
            ref_row = self.books.iloc[ref_idx]
            shared = sorted(
                t
                for t in cand_tags.intersection(self.tag_sets[ref_idx])
                if t not in EXPLANATION_NOISE_TAGS
            )
            same_author = bool(cand_author and cand_author == _primary_author(ref_row["authors"]))
            score = len(shared) + (3.0 if same_author else 0.0)
            if score > best_score:
                best_score = score
                best_shared = shared[:3]
                title = str(ref_row["title"])
                if same_author and best_shared:
                    best_reason = (
                        f"Same author and shared tags ({', '.join(best_shared)}) "
                        f"with \"{title}\" ({label})."
                    )
                elif same_author:
                    best_reason = f"Same author as \"{title}\" ({label})."
                elif best_shared:
                    best_reason = (
                        f"Shares cleaned tags ({', '.join(best_shared)}) "
                        f"with \"{title}\" ({label})."
                    )

        return best_reason, best_shared

    def recommend_personalized(
        self,
        *,
        genres: Sequence[str] = (),
        tags: Sequence[str] = (),
        seed_book_ids: Sequence[int] = (),
        liked_book_ids: Sequence[int] = (),
        shortlisted_book_ids: Sequence[int] = (),
        disliked_book_ids: Sequence[int] = (),
        read_book_ids: Sequence[int] = (),
        discovery_score: int = 50,
        quality_filter: bool = True,
        exclude_read: bool = True,
        exclude_disliked: bool = True,
        top_n: int = 9,
        max_per_author: int = 1,
    ) -> List[Dict[str, Any]]:
        """Rank books combining content similarity, user interactions, and discovery."""
        self.ensure_loaded()
        n_books = self.book_count
        d = max(0.0, min(100.0, float(discovery_score))) / 100.0

        def to_indices(ids: Sequence[int]) -> List[int]:
            seen: Set[int] = set()
            result: List[int] = []
            for bid in ids:
                idx = self.book_id_to_idx.get(int(bid))
                if idx is not None and idx not in seen:
                    seen.add(idx)
                    result.append(idx)
            return result

        seed_idxs = to_indices(seed_book_ids)
        liked_idxs = to_indices(liked_book_ids)
        shortlisted_idxs = to_indices(shortlisted_book_ids)
        disliked_idxs = to_indices(disliked_book_ids)
        read_idxs = to_indices(read_book_ids)

        # 1. Seed book similarity (exact 0.80 tag / 0.20 author blend from hybrid_recommender.py).
        seed_scores = np.zeros(n_books, dtype=np.float64)
        if seed_idxs:
            for s_idx in seed_idxs:
                t_sim = _linear_sim(self.tag_matrix[s_idx], self.tag_matrix)
                a_sim = _linear_sim(self.author_matrix[s_idx], self.author_matrix)
                seed_scores += self.tag_weight * t_sim + self.author_weight * a_sim
            seed_scores = _normalize_scores(seed_scores / len(seed_idxs))

        # 2. Preference genre + reader-tag query vector.
        clean_pref_tags: List[str] = []
        for genre in genres:
            mapped = GENRE_TAG_MAP.get(genre, genre.lower().strip().replace(" ", "-"))
            if mapped and mapped not in clean_pref_tags:
                clean_pref_tags.append(mapped)
        for tag in tags:
            cleaned = clean_tag_list([tag])
            if cleaned and cleaned[0] not in clean_pref_tags:
                clean_pref_tags.append(cleaned[0])
            else:
                norm_tag = str(tag).strip().lower().replace(" ", "-")
                if norm_tag and norm_tag not in clean_pref_tags:
                    clean_pref_tags.append(norm_tag)

        pref_scores = np.zeros(n_books, dtype=np.float64)
        if clean_pref_tags:
            query_text = " ".join(clean_pref_tags)
            query_vec = self.tag_vectorizer.transform([query_text])
            raw_pref = _linear_sim(query_vec, self.tag_matrix)
            pref_scores = _normalize_scores(raw_pref)

        # 3. Positive user interaction vector (liked weighted higher than shortlisted).
        pos_tag_vecs: List[np.ndarray] = []
        pos_author_vecs: List[np.ndarray] = []
        pos_weights: List[float] = []

        liked_tag_c = _mean_normalized_row(self.tag_matrix, liked_idxs)
        liked_author_c = _mean_normalized_row(self.author_matrix, liked_idxs)
        if liked_tag_c is not None:
            pos_tag_vecs.append(liked_tag_c)
            pos_weights.append(1.0)
        if liked_author_c is not None:
            pos_author_vecs.append(liked_author_c)

        short_tag_c = _mean_normalized_row(self.tag_matrix, shortlisted_idxs)
        short_author_c = _mean_normalized_row(self.author_matrix, shortlisted_idxs)
        if short_tag_c is not None:
            pos_tag_vecs.append(short_tag_c)
            pos_weights.append(0.55)
        if short_author_c is not None:
            pos_author_vecs.append(short_author_c)

        pos_scores = np.zeros(n_books, dtype=np.float64)
        if pos_tag_vecs:
            tag_blend = np.zeros(n_books, dtype=np.float64)
            total_w = sum(pos_weights)
            for vec, w in zip(pos_tag_vecs, pos_weights):
                tag_blend += (w / total_w) * self._cosine_against_centroid(self.tag_matrix, vec)

            author_blend = np.zeros(n_books, dtype=np.float64)
            if pos_author_vecs:
                for vec in pos_author_vecs:
                    author_blend += self._cosine_against_centroid(self.author_matrix, vec)
                author_blend /= len(pos_author_vecs)

            pos_scores = _normalize_scores(
                self.tag_weight * tag_blend + self.author_weight * author_blend
            )

        # 4. Negative user interaction repulsion (disliked books).
        neg_scores = np.zeros(n_books, dtype=np.float64)
        if disliked_idxs:
            dis_tag_c = _mean_normalized_row(self.tag_matrix, disliked_idxs)
            dis_author_c = _mean_normalized_row(self.author_matrix, disliked_idxs)
            t_neg = (
                self._cosine_against_centroid(self.tag_matrix, dis_tag_c)
                if dis_tag_c is not None
                else np.zeros(n_books, dtype=np.float64)
            )
            a_neg = (
                self._cosine_against_centroid(self.author_matrix, dis_author_c)
                if dis_author_c is not None
                else np.zeros(n_books, dtype=np.float64)
            )
            neg_scores = _normalize_scores(self.tag_weight * t_neg + self.author_weight * a_neg)

        # 5. Combine personal relevance separately from popularity.
        has_seed = bool(seed_idxs)
        has_pref = bool(clean_pref_tags)
        has_pos = bool(pos_tag_vecs)
        has_any_signal = has_seed or has_pref or has_pos

        if has_any_signal:
            weights = {
                "seed": 0.45 if has_seed else 0.0,
                "pref": 0.35 if has_pref else 0.0,
                "pos": 0.40 if has_pos else 0.0,
            }
            w_sum = sum(weights.values())
            relevance = (
                (weights["seed"] / w_sum) * seed_scores
                + (weights["pref"] / w_sum) * pref_scores
                + (weights["pos"] / w_sum) * pos_scores
            )
        else:
            # Cold-start: rely on quality score (not raw bestseller count alone).
            relevance = self.quality_score.copy()

        # Apply dislike penalty strongly to similar books/authors.
        penalty = 0.65 * neg_scores
        personal_relevance = np.maximum(relevance - penalty, 0.0)

        # 6. Popularity debiasing & discovery slider (0=familiar, 1=long-tail gems).
        novelty = 1.0 - self.popularity_percentile
        if d <= 0.35:
            # Familiar: slight preference for well-rated, widely read titles.
            familiarity_strength = (0.35 - d) / 0.35
            discovery_component = 0.22 * familiarity_strength * self.popularity_percentile
        else:
            # Balanced -> Hidden gems -> Surprise me: push into less popular relevant titles.
            gem_strength = (d - 0.35) / 0.65
            relevance_gate = np.clip(personal_relevance / 0.15, 0.25, 1.0) if has_any_signal else 1.0
            mega_penalty = np.where(self.popularity_percentile > 0.85, 0.18 * gem_strength, 0.0)
            discovery_component = (
                0.42 * gem_strength * novelty * (0.4 + 0.6 * self.quality_score) * relevance_gate
                - mega_penalty
            )

        # Keep a modest quality baseline so low-signal spam never dominates.
        final_scores = personal_relevance + discovery_component + 0.08 * self.quality_score

        # 7. Hard exclusions.
        excluded: Set[int] = set(seed_idxs)
        if exclude_read:
            excluded.update(read_idxs)
        if exclude_disliked:
            excluded.update(disliked_idxs)
        # Never re-recommend books the user already liked when suggesting new reads.
        excluded.update(liked_idxs)
        for ex in excluded:
            final_scores[ex] = -1e9

        # Quality filter (minimum ratings count & complete title/author).
        if quality_filter:
            counts = pd.to_numeric(self.books["ratings_count"], errors="coerce").fillna(0).to_numpy()
            low_quality = counts < 5000
            final_scores[low_quality] = np.where(
                final_scores[low_quality] > -1e8,
                final_scores[low_quality] - 0.35,
                final_scores[low_quality],
            )

        # 8. Rank with author diversity guard.
        ranked_indices = np.argsort(-final_scores)
        author_counts: Dict[str, int] = {}
        pref_tag_set = set(clean_pref_tags)

        ref_pairs: List[Tuple[int, str]] = (
            [(i, "liked") for i in liked_idxs]
            + [(i, "seed") for i in seed_idxs]
            + [(i, "shortlisted") for i in shortlisted_idxs]
        )

        # Two-pass selection: enforce max_per_author strictly first, relax only if needed.
        selected_indices: List[int] = []
        for strict in (True, False):
            for idx_np in ranked_indices:
                idx = int(idx_np)
                if final_scores[idx] < -1e7:
                    break
                if idx in selected_indices:
                    continue
                author_key = _primary_author(self.books.iloc[idx]["authors"])
                if strict and author_key and author_counts.get(author_key, 0) >= max_per_author:
                    continue
                selected_indices.append(idx)
                if author_key:
                    author_counts[author_key] = author_counts.get(author_key, 0) + 1
                if len(selected_indices) >= top_n:
                    break
            if len(selected_indices) >= top_n:
                break

        results: List[Dict[str, Any]] = []
        for idx in selected_indices:
            payload = self.serialize_book(idx, include_tags=8)
            reasons: List[str] = []

            if ref_pairs:
                ref_reason, _ = self._best_reference_explanation(idx, ref_pairs)
                if ref_reason:
                    reasons.append(ref_reason)

            if pref_tag_set:
                matched_pref = sorted(self.tag_sets[idx].intersection(pref_tag_set))
                if matched_pref:
                    reasons.append(
                        f"Matches your selected tags: {', '.join(matched_pref[:4])}."
                    )

            pop_pct = float(self.popularity_percentile[idx])
            rating_cnt = payload["ratingsCount"]
            avg_r = payload["averageRating"]
            if d >= 0.55 and pop_pct <= 0.55:
                reasons.append(
                    f"Discovery pick: lower profile ({rating_cnt:,} ratings) with a {avg_r:.2f}★ average."
                )
            elif d <= 0.25 and pop_pct >= 0.70:
                reasons.append(
                    f"Familiar pick: widely read ({rating_cnt:,} ratings, {avg_r:.2f}★)."
                )

            if disliked_idxs and float(neg_scores[idx]) < 0.15:
                reasons.append("Distinct from tags/authors you disliked.")

            if not reasons:
                reasons.append(
                    f"Strong catalog starter ({avg_r:.2f}★ across {rating_cnt:,} ratings)."
                )

            payload["reasons"] = reasons
            payload["explanation"] = " ".join(reasons)
            payload["scores"] = {
                "relevance": round(float(personal_relevance[idx]), 4),
                "seedSimilarity": round(float(seed_scores[idx]), 4),
                "tagMatch": round(float(pref_scores[idx]), 4),
                "positiveAffinity": round(float(pos_scores[idx]), 4),
                "negativePenalty": round(float(penalty[idx]), 4),
                "popularityPercentile": round(pop_pct, 4),
                "discoveryBoost": round(float(discovery_component[idx]), 4),
                "finalScore": round(float(final_scores[idx]), 4),
            }
            results.append(payload)

        return results


_recommender_singleton: Optional[ShelfwiseRecommender] = None
_singleton_lock = Lock()


def get_recommender() -> ShelfwiseRecommender:
    """Return process-wide lazy ShelfwiseRecommender singleton."""
    global _recommender_singleton
    if _recommender_singleton is None:
        with _singleton_lock:
            if _recommender_singleton is None:
                _recommender_singleton = ShelfwiseRecommender()
    return _recommender_singleton
