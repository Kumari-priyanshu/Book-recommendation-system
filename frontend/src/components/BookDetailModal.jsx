import { useEffect, useState } from "react";

export default function BookDetailModal({
  book,
  status,
  busyAction,
  onClose,
  onToggleInteraction,
  onMoreLikeThis,
}) {
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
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

  const isBusy = Boolean(busyAction);
  const showImage = Boolean(book.coverUrl) && !imgFailed;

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
          <div className={`modal-cover ${book.coverTheme || "cover-one"}`}>
            {showImage ? (
              <img
                src={book.coverUrl}
                alt={`Cover of ${book.title}`}
                onError={() => setImgFailed(true)}
              />
            ) : (
              <>
                <span className="cover-kicker">BOOK DETAILS</span>
                <strong>{book.title}</strong>
                <small>{book.authors}</small>
                <span className="cover-decoration" aria-hidden="true">
                  ✳
                </span>
              </>
            )}
          </div>

          <div className="modal-content">
            <div className="eyebrow">
              {book.genres?.length ? book.genres.join(" · ") : "GOODBOOKS-10K"}
            </div>
            <h2 id="modal-book-title">{book.title}</h2>
            <p className="modal-author">
              {book.authors}
              {book.publicationYear ? ` · ${book.publicationYear}` : ""}
            </p>

            <div className="modal-stats">
              <div>
                <span>AVG RATING</span>
                <strong>
                  ★ {Number(book.averageRating || 0).toFixed(2)}
                </strong>
              </div>
              <div>
                <span>RATINGS</span>
                <strong>
                  {book.ratingsCount
                    ? book.ratingsCount.toLocaleString()
                    : "Not available"}
                </strong>
              </div>
              <div>
                <span>ISBN</span>
                <strong>{book.isbn || "Not in dataset"}</strong>
              </div>
            </div>

            <div className="modal-section">
              <span className="reason-label">DESCRIPTION</span>
              <p>
                {book.description ||
                  "Not included in the Goodbooks-10k dataset. No description is fabricated."}
              </p>
            </div>

            <div className="modal-section">
              <span className="reason-label">CLEANED TAGS</span>
              <div className="tag-row">
                {(book.tags || []).length > 0 ? (
                  book.tags.map((tag) => (
                    <span key={tag} className="mini-tag">
                      {tag}
                    </span>
                  ))
                ) : (
                  <span className="helper">No cleaned tags available.</span>
                )}
              </div>
            </div>

            {(book.explanation || book.previewReason) && (
              <div className="modal-section reason-box">
                <span className="reason-label">WHY IT APPEARED</span>
                <p>{book.explanation || book.previewReason}</p>
              </div>
            )}

            <div className="book-actions modal-actions">
              <button
                type="button"
                className={`action ${status.liked ? "active-action" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("like", book.bookId)}
              >
                {status.liked ? "♥ Liked" : "♡ Like"}
              </button>
              <button
                type="button"
                className={`action ${status.shortlisted ? "active-action" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("shortlist", book.bookId)}
              >
                {status.shortlisted ? "★ Saved" : "+ Shortlist"}
              </button>
              <button
                type="button"
                className={`action ${status.read ? "active-action" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("read", book.bookId)}
              >
                {status.read ? "✓ Read" : "Mark read"}
              </button>
              <button
                type="button"
                className={`action dismiss-action ${status.disliked ? "active-dislike" : ""}`}
                disabled={isBusy}
                onClick={() => onToggleInteraction("dislike", book.bookId)}
              >
                {status.disliked ? "✕ Disliked" : "Dislike"}
              </button>
            </div>

            <button
              type="button"
              className="primary-button modal-similar-btn"
              onClick={() => {
                onMoreLikeThis(book);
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
