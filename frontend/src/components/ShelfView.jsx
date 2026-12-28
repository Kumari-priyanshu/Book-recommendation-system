import { useState } from "react";

const TABS = [
  {
    id: "liked",
    interactionType: "like",
    label: "Liked",
    empty: "Books you like boost similar tags and authors in your recommendations.",
  },
  {
    id: "shortlisted",
    interactionType: "shortlist",
    label: "Shortlisted",
    empty: "Save promising picks here for later — they also nudge recommendations positively.",
  },
  {
    id: "read",
    interactionType: "read",
    label: "Already read",
    empty: "Books marked read are excluded from recommendations by default.",
  },
  {
    id: "disliked",
    interactionType: "dislike",
    label: "Disliked",
    empty: "Disliked books are excluded and act as negative taste signals.",
  },
];

export default function ShelfView({
  anonymousId,
  storageBackend,
  fallbackReason,
  shelfBooks,
  interactions,
  isLoading,
  error,
  busyBookId,
  onToggleInteraction,
  onOpenDetails,
  onRefresh,
  onBackToDiscover,
}) {
  const [activeTab, setActiveTab] = useState("liked");
  const currentTab = TABS.find((t) => t.id === activeTab) || TABS[0];
  const books = shelfBooks?.[activeTab] || [];

  return (
    <section className="shelf-section">
      <div className="shelf-header">
        <div>
          <div className="eyebrow">ANONYMOUS READING SHELF</div>
          <h2>
            Your shelf, <em>saved on the backend.</em>
          </h2>
          <p>
            Profile ID: <code>{anonymousId.slice(0, 12)}…</code>{" "}
            {storageBackend && (
              <span className="storage-pill" title={fallbackReason || ""}>
                Store: {storageBackend}
              </span>
            )}
          </p>
        </div>
        <div className="shelf-header-actions">
          <button
            type="button"
            className="secondary-button"
            onClick={onRefresh}
            disabled={isLoading}
          >
            {isLoading ? "Refreshing…" : "Refresh"}
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={onBackToDiscover}
          >
            ← Back to Discover
          </button>
        </div>
      </div>

      {error && (
        <div className="status-banner is-error" role="alert">
          {error}
        </div>
      )}

      <div className="shelf-tabs" role="tablist" aria-label="Shelf categories">
        {TABS.map((tab) => {
          const count = (interactions[tab.id] || []).length;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.id}
              className={`shelf-tab ${activeTab === tab.id ? "is-active" : ""}`}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label} <span>{count}</span>
            </button>
          );
        })}
      </div>

      {isLoading ? (
        <div className="shelf-empty">
          <p>Loading your shelf from the backend…</p>
        </div>
      ) : books.length === 0 ? (
        <div className="shelf-empty">
          <p>{currentTab.empty}</p>
          <button type="button" className="primary-button" onClick={onBackToDiscover}>
            Explore books <span aria-hidden="true">↗</span>
          </button>
        </div>
      ) : (
        <div className="shelf-list">
          {books.map((book) => (
            <article key={book.bookId} className="shelf-item">
              <div className={`shelf-thumb ${book.coverTheme || "cover-one"}`} aria-hidden="true">
                {book.coverUrl ? (
                  <img src={book.coverUrl} alt="" loading="lazy" />
                ) : (
                  book.title.slice(0, 1)
                )}
              </div>
              <div className="shelf-item-copy">
                <h3>
                  <button
                    type="button"
                    className="card-title-btn"
                    onClick={() => onOpenDetails(book)}
                  >
                    {book.title}
                  </button>
                </h3>
                <p>
                  {book.authors} · ★ {Number(book.averageRating || 0).toFixed(2)}
                  {book.ratingsCount
                    ? ` (${book.ratingsCount.toLocaleString()} ratings)`
                    : ""}
                </p>
                <div className="tag-row">
                  {(book.tags || []).slice(0, 3).map((tag) => (
                    <span key={tag} className="mini-tag">
                      {tag}
                    </span>
                  ))}
                </div>
              </div>
              <div className="shelf-item-actions">
                <button
                  type="button"
                  className="action"
                  onClick={() => onOpenDetails(book)}
                >
                  Details
                </button>
                <button
                  type="button"
                  className="action dismiss-action"
                  disabled={busyBookId === book.bookId}
                  onClick={() =>
                    onToggleInteraction(currentTab.interactionType, book.bookId)
                  }
                >
                  Remove
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
