import { useEffect, useState } from "react";
import { shelfwiseApi } from "../api/client.js";

const SOURCE_LABELS = {
  open_library: "Open Library",
  google_books: "Google Books",
  "open_library+google_books": "Open Library + Google Books",
};

export default function BookDetailModal({
  book,
  status,
  busyAction,
  onClose,
  onToggleInteraction,
  onMoreLikeThis,
}) {
  const [imgFailed, setImgFailed] = useState(false);
  const [enriched, setEnriched] = useState(null);
  const [metaLoading, setMetaLoading] = useState(false);

  useEffect(() => {
    setImgFailed(false);
    setEnriched(null);
    if (!book?.bookId) return undefined;

    let cancelled = false;
    setMetaLoading(true);
    shelfwiseApi
      .getBook(book.bookId, { enrich: true })
      .then((detail) => {
        if (!cancelled && detail) {
          setEnriched(detail);
        }
      })
      .catch(() => {
        // Keep displaying the base Goodbooks-10k record if enrichment fails.
      })
      .finally(() => {
        if (!cancelled) setMetaLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [book?.bookId]);

  useEffect(() => {
    if (!book) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [book, onClose]);

  if (!book) return null;

  // Preserve recommendation explanation/scores while applying enriched metadata.
  const display = enriched
    ? {
        ...book,
        ...enriched,
        explanation: book.explanation || enriched.explanation,
        scores: book.scores || enriched.scores,
      }
    : book;

  const isBusy = Boolean(busyAction);
  const coverSrc = display.coverUrl || display.externalCoverUrl;
  const showImage = Boolean(coverSrc) && !imgFailed;
  const sourceLabel = SOURCE_LABELS[display.metadataSource] || null;
  const subjects = Array.isArray(display.subjects) ? display.subjects : [];

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="modal-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-book-title"
      >
        <button
          type="button"
          className="modal-close"
          onClick={onClose}
          aria-label="Close book details"
        >
          ✕
        </button>

        <div className="modal-layout">
          <div className={`modal-cover ${display.coverTheme || "cover-one"}`}>
            {showImage ? (
              <img
                src={coverSrc}
                alt={`Cover of ${display.title}`}
                onError={() => setImgFailed(true)}
              />
            ) : (
              <>
                <span className="cover-kicker">BOOK DETAILS</span>
                <strong>{display.title}</strong>
                <small>{display.authors}</small>
                <span className="cover-decoration" aria-hidden="true">
                  ✳
                </span>
              </>
            )}
          </div>

          <div className="modal-content">
            <div className="eyebrow">
              {display.genres?.length ? display.genres.join(" · ") : "GOODBOOKS-10K"}
            </div>
            <h2 id="modal-book-title">{display.title}</h2>
            <p className="modal-author">
              {display.authors}
              {display.publicationYear ? ` · ${display.publicationYear}` : ""}
              {display.publisher ? ` · ${display.publisher}` : ""}
            </p>

            <div className="modal-stats">
              <div>
                <span>AVG RATING</span>
                <strong>
                  ★ {Number(display.averageRating || 0).toFixed(2)}
                </strong>
              </div>
              <div>
                <span>RATINGS</span>
                <strong>
                  {display.ratingsCount
                    ? display.ratingsCount.toLocaleString()
                    : "Not available"}
                </strong>
              </div>
              <div>
                <span>PAGES</span>
                <strong>
                  {display.pageCount
                    ? `${display.pageCount}`
                    : metaLoading
                    ? "Checking…"
                    : "Not available"}
                </strong>
              </div>
              <div>
                <span>ISBN</span>
                <strong>{display.isbn || "Not available"}</strong>
              </div>
            </div>

            <div className="modal-section">
              <div className="modal-section-header">
                <span className="reason-label">DESCRIPTION</span>
                {metaLoading && (
                  <span className="meta-note">Checking Open Library…</span>
                )}
                {!metaLoading && sourceLabel && (
                  <span className="meta-source-pill">{sourceLabel}</span>
                )}
              </div>
              <p>
                {display.description ||
                  (metaLoading
                    ? "Loading description from external metadata cache…"
                    : "No description available from Open Library or Google Books.")}
              </p>
            </div>

            {subjects.length > 0 && (
              <div className="modal-section">
                <span className="reason-label">SUBJECTS &amp; GENRES</span>
                <div className="tag-row">
                  {subjects.slice(0, 8).map((subject) => (
                    <span key={subject} className="mini-tag subject-tag">
                      {subject}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="modal-section">
              <span className="reason-label">CLEANED TAGS</span>
              <div className="tag-row">
                {(display.tags || []).length > 0 ? (
                  display.tags.map((tag) => (
                    <span key={tag} className="mini-tag">
                      {tag}
                    </span>
                  ))
                ) : (
                  <span className="helper">No cleaned tags available.</span>
                )}
              </div>
            </div>

            {(display.explanation || display.previewReason) && (
              <div className="modal-section reason-box">
                <span className="reason-label">WHY IT APPEARED</span>
                <p>{display.explanation || display.previewReason}</p>
              </div>
            )}

            <div className="book-actions modal-actions">
              <button
                type="button"
                className={`action ${status.liked ? "active-action" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("like", display.bookId)}
              >
                {status.liked ? "♥ Liked" : "♡ Like"}
              </button>
              <button
                type="button"
                className={`action ${status.shortlisted ? "active-action" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("shortlist", display.bookId)}
              >
                {status.shortlisted ? "★ Saved" : "+ Shortlist"}
              </button>
              <button
                type="button"
                className={`action ${status.read ? "active-action" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("read", display.bookId)}
              >
                {status.read ? "✓ Read" : "Mark read"}
              </button>
              <button
                type="button"
                className={`action dismiss-action ${status.disliked ? "active-dislike" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("dislike", display.bookId)}
              >
                {status.disliked ? "✕ Disliked" : "Dislike"}
              </button>
            </div>

            <button
              type="button"
              className="primary-button modal-similar-btn"
              onClick={() => {
                onMoreLikeThis(display);
                onClose();
              }}
            >
              Use as seed book <span aria-hidden="true">↗</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
