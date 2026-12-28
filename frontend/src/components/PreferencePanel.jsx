import { useEffect, useState } from "react";
import { DISCOVERY_MODES } from "../data/previewCatalog.js";
import { shelfwiseApi } from "../api/client.js";

export default function PreferencePanel({
  preferences,
  genreOptions,
  tagOptions,
  selectedSeeds,
  isSavingPrefs,
  isLoadingRecs,
  backendReady,
  onToggleGenre,
  onToggleTag,
  onToggleSeedBook,
  onSelectDiscoveryMode,
  onChangeDiscoveryScore,
  onToggleQualityFilter,
  onResetPreferences,
  onDiscover,
}) {
  const [seedQuery, setSeedQuery] = useState("");
  const [seedResults, setSeedResults] = useState([]);
  const [seedLoading, setSeedLoading] = useState(false);

  useEffect(() => {
    if (!backendReady) {
      setSeedResults([]);
      return undefined;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setSeedLoading(true);
      try {
        const res = await shelfwiseApi.searchBooks(seedQuery, 8);
        if (!cancelled) setSeedResults(res.books || []);
      } catch {
        if (!cancelled) setSeedResults([]);
      } finally {
        if (!cancelled) setSeedLoading(false);
      }
    }, 220);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [seedQuery, backendReady]);

  const activeModeLabel =
    DISCOVERY_MODES.find((mode) => mode.id === preferences.discoveryMode)?.name ||
    "Custom";

  return (
    <section className="preference-section" id="preferences">
      <div className="section-heading">
        <div className="eyebrow">LET'S GET TO KNOW YOUR TASTE</div>
        <h2>
          Your reading taste, <em>your rules.</em>
        </h2>
        <p>
          Saved automatically under your anonymous profile — no login required.
        </p>
      </div>

      <div className="preference-card">
        <div className="step-label">
          01 <span>/ GENRES</span>
        </div>
        <h3>What do you love getting lost in?</h3>
        <p className="helper">
          Matched directly against cleaned Goodbooks-10k reader tags.
        </p>

        <div className="chip-list" role="group" aria-label="Genre selection">
          {genreOptions.map((genre) => {
            const selected = preferences.genres.includes(genre);
            return (
              <button
                key={genre}
                type="button"
                className={`chip ${selected ? "selected" : ""}`}
                aria-pressed={selected}
                onClick={() => onToggleGenre(genre)}
              >
                {selected ? "✓ " : "+ "}
                {genre}
              </button>
            );
          })}
        </div>

        <div className="preference-divider"></div>

        <div className="step-label">
          02 <span>/ READER TAGS &amp; THEMES</span>
        </div>
        <h3>Any recurring themes you gravitate toward?</h3>
        <p className="helper">
          Real cleaned tags from the Goodbooks-10k catalog (not synthetic mood labels).
        </p>

        <div className="chip-list" role="group" aria-label="Reader tag selection">
          {tagOptions.map((tag) => {
            const selected = preferences.tags.includes(tag);
            return (
              <button
                key={tag}
                type="button"
                className={`chip chip-tag ${selected ? "selected" : ""}`}
                aria-pressed={selected}
                onClick={() => onToggleTag(tag)}
              >
                {selected ? "✓ " : "# "}
                {tag}
              </button>
            );
          })}
        </div>

        <div className="preference-divider"></div>

        <div className="step-label">
          03 <span>/ START FROM A BOOK (OPTIONAL)</span>
        </div>
        <h3>Anchor results around titles you enjoyed</h3>
        <p className="helper">
          Search across all 10,000 Goodbooks-10k titles by book name or author.
        </p>

        {selectedSeeds.length > 0 && (
          <div className="selected-seeds" aria-label="Selected seed books">
            {selectedSeeds.map((book) => (
              <button
                key={book.bookId}
                type="button"
                className="selected-seed-pill"
                onClick={() => onToggleSeedBook(book)}
                title="Remove seed book"
              >
                <span>{book.title}</span>
                <span aria-hidden="true">✕</span>
              </button>
            ))}
          </div>
        )}

        <input
          type="search"
          className="seed-search"
          placeholder="Search 10,000 books by title or author..."
          value={seedQuery}
          onChange={(e) => setSeedQuery(e.target.value)}
          aria-label="Search seed books"
          disabled={!backendReady}
        />

        {seedLoading ? (
          <p className="helper empty-inline">Searching Goodbooks-10k…</p>
        ) : (
          <div className="seed-list" role="group" aria-label="Seed book selection">
            {seedResults.map((book) => {
              const selected = preferences.seedBookIds.includes(book.bookId);
              return (
                <button
                  key={book.bookId}
                  type="button"
                  className={`seed-chip ${selected ? "selected" : ""}`}
                  aria-pressed={selected}
                  onClick={() => onToggleSeedBook(book)}
                >
                  <span>{selected ? "✓" : "+"}</span>
                  <strong>{book.title}</strong>
                  <small>{book.authors}</small>
                </button>
              );
            })}
            {backendReady && seedResults.length === 0 && (
              <p className="helper empty-inline">
                No titles match "{seedQuery}".
              </p>
            )}
          </div>
        )}

        <div className="preference-divider"></div>

        <div className="step-label">
          04 <span>/ DISCOVERY STYLE</span>
        </div>
        <h3>How adventurous should we be?</h3>
        <p className="helper">
          Popularity is scored separately from personal relevance so the slider genuinely shifts between familiar titles and lower-profile picks.
        </p>

        <div className="discovery-options" role="radiogroup" aria-label="Discovery style">
          {DISCOVERY_MODES.map((option) => {
            const active = preferences.discoveryMode === option.id;
            return (
              <button
                key={option.id}
                type="button"
                role="radio"
                aria-checked={active}
                className={`discovery-option ${active ? "active" : ""}`}
                onClick={() => onSelectDiscoveryMode(option)}
              >
                <span className="option-symbol" aria-hidden="true">
                  {option.symbol}
                </span>
                <span className="option-copy">
                  <strong>{option.name}</strong>
                  <small>{option.detail}</small>
                </span>
                <span className="option-radio" aria-hidden="true">
                  {active ? "●" : "○"}
                </span>
              </button>
            );
          })}
        </div>

        <div className="slider-box">
          <div className="slider-header">
            <label htmlFor="discovery-slider">Popularity vs. discovery</label>
            <span>
              {activeModeLabel} ({preferences.discoveryScore}/100)
            </span>
          </div>
          <input
            id="discovery-slider"
            type="range"
            min="0"
            max="100"
            step="5"
            value={preferences.discoveryScore}
            onChange={(e) => onChangeDiscoveryScore(Number(e.target.value))}
          />
          <div className="slider-scale">
            <span>More familiar</span>
            <span>Balanced</span>
            <span>Long-tail gems</span>
          </div>
        </div>

        <label className="quality-toggle">
          <input
            type="checkbox"
            checked={preferences.qualityFilter}
            onChange={onToggleQualityFilter}
          />
          <span>
            <strong>Quality filter</strong>
            <small>
              Downrank titles with fewer than 5,000 ratings to avoid noisy averages.
            </small>
          </span>
        </label>

        <div className="preference-actions">
          <button
            type="button"
            className="primary-button generate-button"
            onClick={onDiscover}
            disabled={isLoadingRecs || !backendReady}
          >
            {isLoadingRecs ? "Finding books…" : "Find personalized books"}{" "}
            <span aria-hidden="true">↗</span>
          </button>
          <button
            type="button"
            className="text-button reset-button"
            onClick={onResetPreferences}
            disabled={!backendReady}
          >
            Clear selections
          </button>
        </div>

        <p className="privacy-note">
          {isSavingPrefs
            ? "Saving preferences to your anonymous profile…"
            : "Anonymous profile synced with backend. No account or password stored."}
        </p>
      </div>
    </section>
  );
}
