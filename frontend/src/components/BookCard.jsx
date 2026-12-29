import { useState } from "react";

const TIER_LABELS = {
  "hidden-gem": "Hidden gem",
  balanced: "Balanced pick",
  "well-known": "Well-known",
};

export default function BookCard({
  book,
  status,
  busyAction,
  onToggleInteraction,
  onOpenDetails,
}) {
  const [imgFailed, setImgFailed] = useState(false);

  const isLiked = status.liked;
  const isDisliked = status.disliked;
  const isShortlisted = status.shortlisted;
  const isRead = status.read;
  const isBusy = Boolean(busyAction);
  const showImage = Boolean(book.coverUrl) && !imgFailed;
  const reasonText = book.explanation || book.previewReason || "";

  return (
    <article className={`book-card ${isDisliked ? "is-dimmed" : ""}`}>
      <button
        type="button"
        className={`book-cover ${book.coverTheme || "cover-one"}`}
        onClick={() => onOpenDetails(book)}
        aria-label={`Inspect details for ${book.title}`}
      >
        {showImage ? (
          <img
            src={book.coverUrl}
            alt={`Cover of ${book.title}`}
            loading="lazy"
            onError={() => setImgFailed(true)}
          />
        ) : (
          <>
            <span className="cover-kicker">
              {TIER_LABELS[book.popularityTier] || "SHELFWISE PICK"}
            </span>
            <strong>{book.title}</strong>
            <small>{book.authors}</small>
            <span className="cover-decoration" aria-hidden="true">
              ✳
            </span>
          </>
        )}
      </button>

      <div className="book-info">
        <div className="book-meta-row">
          <span className="book-genre">
            {book.genres?.[0] || TIER_LABELS[book.popularityTier] || "Book"}
          </span>
          {(book.publicationYear || book.pageCount) && (
            <span className="book-year">
              {book.publicationYear || ""}
              {book.publicationYear && book.pageCount ? " · " : ""}
              {book.pageCount ? `${book.pageCount} pp.` : ""}
            </span>
          )}
        </div>

        <h3>
          <button
            type="button"
            className="card-title-btn"
            onClick={() => onOpenDetails(book)}
          >
            {book.title}
          </button>
        </h3>
        <p className="book-author">{book.authors}</p>

        <div className="book-rating">
          ★ {Number(book.averageRating || 0).toFixed(2)}{" "}
          <span>
            {book.ratingsCount
              ? `(${book.ratingsCount.toLocaleString()} ratings)`
              : "Avg rating"}
          </span>
        </div>

        <div className="tag-row">
          {(book.tags || []).slice(0, 3).map((tag) => (
            <span key={tag} className="mini-tag">
              {tag}
            </span>
          ))}
        </div>

        <div className="reason-box">
          <span className="reason-label">WHY THIS PICK</span>
          <p>{reasonText}</p>
        </div>

        {book.scores && (
          <div className="score-pills" aria-label="Recommendation score breakdown">
            <span>Relevance {Math.round((book.scores.relevance || 0) * 100)}%</span>
            <span>Pop. pct {Math.round((book.scores.popularityPercentile || 0) * 100)}%</span>
          </div>
        )}

        <div className="book-actions">
          <button
            type="button"
            className={`action ${isLiked ? "active-action" : ""}`}
            aria-pressed={isLiked}
            disabled={isBusy}
            onClick={() => onToggleInteraction("like", book.bookId)}
          >
            {isLiked ? "♥ Liked" : "♡ Like"}
          </button>
          <button
            type="button"
            className={`action ${isShortlisted ? "active-action" : ""}`}
            aria-pressed={isShortlisted}
            disabled={isBusy}
            onClick={() => onToggleInteraction("shortlist", book.bookId)}
          >
            {isShortlisted ? "★ Saved" : "+ Shortlist"}
          </button>
          <button
            type="button"
            className={`action ${isRead ? "active-action" : ""}`}
            aria-pressed={isRead}
            disabled={isBusy}
            onClick={() => onToggleInteraction("read", book.bookId)}
          >
            {isRead ? "✓ Read" : "Mark read"}
          </button>
          <button
            type="button"
            className={`action dismiss-action ${isDisliked ? "active-dislike" : ""}`}
            aria-pressed={isDisliked}
            disabled={isBusy}
            onClick={() => onToggleInteraction("dislike", book.bookId)}
          >
            {isDisliked ? "✕ Disliked" : "Dislike"}
          </button>
        </div>

        <button
          type="button"
          className="details-link"
          onClick={() => onOpenDetails(book)}
        >
          View details &amp; tags ↗
        </button>
      </div>
    </article>
  );
}
