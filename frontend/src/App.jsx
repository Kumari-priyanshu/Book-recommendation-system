import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Navbar from "./components/Navbar.jsx";
import Hero from "./components/Hero.jsx";
import PreferencePanel from "./components/PreferencePanel.jsx";
import BookCard from "./components/BookCard.jsx";
import BookDetailModal from "./components/BookDetailModal.jsx";
import ShelfView from "./components/ShelfView.jsx";
import HowItWorks from "./components/HowItWorks.jsx";
import Footer from "./components/Footer.jsx";
import { DISCOVERY_MODES, GENRE_OPTIONS } from "./data/previewCatalog.js";
import {
  DEFAULT_INTERACTIONS,
  DEFAULT_PREFERENCES,
  getOrCreateAnonymousId,
} from "./utils/userProfile.js";
import { shelfwiseApi } from "./api/client.js";

const INTERACTION_BUCKET = {
  like: "liked",
  dislike: "disliked",
  shortlist: "shortlisted",
  read: "read",
};

function toggleInList(list, item) {
  return list.includes(item)
    ? list.filter((entry) => entry !== item)
    : [...list, item];
}

export default function App() {
  const [anonymousId] = useState(() => getOrCreateAnonymousId());
  const [preferences, setPreferences] = useState(DEFAULT_PREFERENCES);
  const [interactions, setInteractions] = useState(DEFAULT_INTERACTIONS);
  const [storageBackend, setStorageBackend] = useState("");
  const [fallbackReason, setFallbackReason] = useState(null);

  const [genreOptions, setGenreOptions] = useState(GENRE_OPTIONS);
  const [tagOptions, setTagOptions] = useState([]);
  const [selectedSeeds, setSelectedSeeds] = useState([]);

  const [activeView, setActiveView] = useState("discover");
  const [backendReady, setBackendReady] = useState(false);
  const [initError, setInitError] = useState("");
  const [isSavingPrefs, setIsSavingPrefs] = useState(false);

  const [recommendations, setRecommendations] = useState([]);
  const [signalsUsed, setSignalsUsed] = useState(null);
  const [hasLoadedRecs, setHasLoadedRecs] = useState(false);
  const [isLoadingRecs, setIsLoadingRecs] = useState(false);
  const [recsError, setRecsError] = useState("");

  const [shelfBooks, setShelfBooks] = useState({
    liked: [],
    disliked: [],
    shortlisted: [],
    read: [],
  });
  const [shelfLoading, setShelfLoading] = useState(false);
  const [shelfError, setShelfError] = useState("");

  const [busyBookId, setBusyBookId] = useState(null);
  const [selectedBook, setSelectedBook] = useState(null);
  const [toast, setToast] = useState("");

  const saveTimerRef = useRef(null);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = window.setTimeout(() => setToast(""), 2600);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const loadShelf = useCallback(async () => {
    setShelfLoading(true);
    setShelfError("");
    try {
      const shelf = await shelfwiseApi.getShelf(anonymousId);
      setInteractions(shelf.interactions || DEFAULT_INTERACTIONS);
      setShelfBooks(
        shelf.books || { liked: [], disliked: [], shortlisted: [], read: [] }
      );
      setStorageBackend(shelf.storageBackend || "");
      setFallbackReason(shelf.fallbackReason || null);
    } catch (err) {
      setShelfError(err.message || "Failed to load your shelf.");
    } finally {
      setShelfLoading(false);
    }
  }, [anonymousId]);

  // Initialize anonymous profile and real filter metadata from FastAPI.
  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const [filters, profile] = await Promise.all([
          shelfwiseApi.getFilters(),
          shelfwiseApi.getOrCreateProfile(anonymousId),
        ]);
        if (cancelled) return;

        if (filters.genres?.length) setGenreOptions(filters.genres);
        if (filters.tags?.length) setTagOptions(filters.tags);

        const loadedPrefs = {
          ...DEFAULT_PREFERENCES,
          ...(profile.preferences || {}),
        };
        setPreferences(loadedPrefs);
        setInteractions(profile.interactions || DEFAULT_INTERACTIONS);
        setStorageBackend(profile.storageBackend || "");
        setFallbackReason(profile.fallbackReason || null);
        setBackendReady(true);
        setInitError("");

        // Hydrate seed book metadata if the user already saved seed books.
        if (loadedPrefs.seedBookIds?.length) {
          const seedDetails = await Promise.all(
            loadedPrefs.seedBookIds.map((id) =>
              shelfwiseApi.getBook(id).catch(() => null)
            )
          );
          if (!cancelled) {
            setSelectedSeeds(seedDetails.filter(Boolean));
          }
        }
      } catch (err) {
        if (!cancelled) {
          setInitError(
            err.message ||
              "Could not connect to the Shelfwise backend API."
          );
          setBackendReady(false);
        }
      }
    }
    bootstrap();
    return () => {
      cancelled = true;
    };
  }, [anonymousId]);

  // Load real shelf data whenever user switches to My Shelf.
  useEffect(() => {
    if (activeView === "shelf" && backendReady) {
      loadShelf();
    }
  }, [activeView, backendReady, loadShelf]);

  const uniqueShelfCount = useMemo(() => {
    const ids = new Set([
      ...interactions.liked,
      ...interactions.shortlisted,
      ...interactions.read,
    ]);
    return ids.size;
  }, [interactions]);

  const persistPreferences = useCallback(
    (nextPrefs) => {
      if (!backendReady) return;
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
      }
      saveTimerRef.current = window.setTimeout(async () => {
        setIsSavingPrefs(true);
        try {
          const updated = await shelfwiseApi.savePreferences(
            anonymousId,
            nextPrefs
          );
          setStorageBackend(updated.storageBackend || storageBackend);
          setFallbackReason(updated.fallbackReason || null);
        } catch (err) {
          setToast(err.message || "Could not save preferences.");
        } finally {
          setIsSavingPrefs(false);
        }
      }, 280);
    },
    [anonymousId, backendReady, storageBackend]
  );

  function updatePreferences(updater) {
    setPreferences((prev) => {
      const next = updater(prev);
      persistPreferences(next);
      return next;
    });
  }

  const fetchRecommendations = useCallback(
    async (overridePrefs = null, { scrollToResults = false } = {}) => {
      const active = overridePrefs || preferences;
      setIsLoadingRecs(true);
      setRecsError("");
      try {
        const res = await shelfwiseApi.getRecommendations({
          profileId: anonymousId,
          genres: active.genres,
          tags: active.tags,
          seedBookIds: active.seedBookIds,
          discoveryScore: active.discoveryScore,
          qualityFilter: active.qualityFilter,
          excludeRead: true,
          excludeDisliked: true,
          topN: 9,
        });
        setRecommendations(res.recommendations || []);
        setSignalsUsed(res.signalsUsed || null);
        setStorageBackend(res.storageBackend || storageBackend);
        setHasLoadedRecs(true);
        if (scrollToResults) {
          window.setTimeout(() => {
            document
              .getElementById("results")
              ?.scrollIntoView({ behavior: "smooth" });
          }, 40);
        }
      } catch (err) {
        setRecsError(err.message || "Failed to generate recommendations.");
      } finally {
        setIsLoadingRecs(false);
      }
    },
    [anonymousId, preferences, storageBackend]
  );

  function handleToggleGenre(genre) {
    updatePreferences((prev) => ({
      ...prev,
      genres: toggleInList(prev.genres, genre),
    }));
  }

  function handleToggleTag(tag) {
    updatePreferences((prev) => ({
      ...prev,
      tags: toggleInList(prev.tags, tag),
    }));
  }

  function handleToggleSeedBook(book) {
    const bookId = book.bookId;
    setSelectedSeeds((prev) => {
      const exists = prev.some((item) => item.bookId === bookId);
      return exists ? prev.filter((item) => item.bookId !== bookId) : [...prev, book];
    });
    updatePreferences((prev) => ({
      ...prev,
      seedBookIds: toggleInList(prev.seedBookIds, bookId),
    }));
  }

  function handleSelectDiscoveryMode(mode) {
    updatePreferences((prev) => ({
      ...prev,
      discoveryMode: mode.id,
      discoveryScore: mode.score,
    }));
  }

  function handleChangeDiscoveryScore(score) {
    const matched = DISCOVERY_MODES.find(
      (mode) => Math.abs(mode.score - score) <= 10
    );
    updatePreferences((prev) => ({
      ...prev,
      discoveryScore: score,
      discoveryMode: matched ? matched.id : "custom",
    }));
  }

  function handleToggleQualityFilter() {
    updatePreferences((prev) => ({
      ...prev,
      qualityFilter: !prev.qualityFilter,
    }));
  }

  function handleResetPreferences() {
    setSelectedSeeds([]);
    updatePreferences(() => DEFAULT_PREFERENCES);
    setToast("Preferences cleared.");
  }

  async function handleToggleInteraction(interactionType, bookId) {
    if (!backendReady) {
      setToast("Backend API is offline.");
      return;
    }

    const bucket = INTERACTION_BUCKET[interactionType];
    const alreadyActive = (interactions[bucket] || []).includes(bookId);

    setBusyBookId(bookId);
    try {
      const res = alreadyActive
        ? await shelfwiseApi.removeInteraction(anonymousId, interactionType, bookId)
        : await shelfwiseApi.addInteraction(anonymousId, bookId, interactionType);

      setInteractions(res.interactions || DEFAULT_INTERACTIONS);
      setStorageBackend(res.storageBackend || storageBackend);

      const actionLabels = {
        like: alreadyActive ? "Removed from liked." : "Added to liked.",
        dislike: alreadyActive ? "Removed from disliked." : "Marked disliked.",
        shortlist: alreadyActive ? "Removed from shortlist." : "Saved to shortlist.",
        read: alreadyActive ? "Removed from read shelf." : "Marked as read.",
      };
      setToast(actionLabels[interactionType]);

      if (activeView === "shelf") {
        await loadShelf();
      }
      if (hasLoadedRecs) {
        await fetchRecommendations();
      }
    } catch (err) {
      setToast(err.message || "Could not update interaction.");
    } finally {
      setBusyBookId(null);
    }
  }

  function handleUseAsSeed(book) {
    const nextSeedIds = preferences.seedBookIds.includes(book.bookId)
      ? preferences.seedBookIds
      : [...preferences.seedBookIds, book.bookId];
    setSelectedSeeds((prev) =>
      prev.some((item) => item.bookId === book.bookId) ? prev : [...prev, book]
    );
    const nextPrefs = { ...preferences, seedBookIds: nextSeedIds };
    setPreferences(nextPrefs);
    persistPreferences(nextPrefs);
    setActiveView("discover");
    setToast(`Using "${book.title}" as a seed.`);
    fetchRecommendations(nextPrefs, { scrollToResults: true });
  }

  function getBookStatus(bookId) {
    return {
      liked: (interactions.liked || []).includes(bookId),
      shortlisted: (interactions.shortlisted || []).includes(bookId),
      read: (interactions.read || []).includes(bookId),
      disliked: (interactions.disliked || []).includes(bookId),
    };
  }

  function handleStart() {
    setActiveView("discover");
    window.setTimeout(() => {
      document
        .getElementById("preferences")
        ?.scrollIntoView({ behavior: "smooth" });
    }, 40);
  }

  const activeDiscoveryName =
    DISCOVERY_MODES.find((m) => m.id === preferences.discoveryMode)?.name ||
    `Custom (${preferences.discoveryScore})`;

  return (
    <div className="app">
      <Navbar
        activeView={activeView}
        onNavigate={(view) => {
          setActiveView(view);
          window.scrollTo({ top: 0, behavior: "smooth" });
        }}
        shelfCount={uniqueShelfCount}
      />

      <main>
        {initError && (
          <div className="status-banner is-error top-banner" role="alert">
            {initError}
          </div>
        )}

        {activeView === "shelf" ? (
          <ShelfView
            anonymousId={anonymousId}
            storageBackend={storageBackend}
            fallbackReason={fallbackReason}
            shelfBooks={shelfBooks}
            interactions={interactions}
            isLoading={shelfLoading}
            error={shelfError}
            busyBookId={busyBookId}
            onToggleInteraction={handleToggleInteraction}
            onOpenDetails={setSelectedBook}
            onRefresh={loadShelf}
            onBackToDiscover={() => setActiveView("discover")}
          />
        ) : (
          <>
            <Hero onStart={handleStart} />

            <PreferencePanel
              preferences={preferences}
              genreOptions={genreOptions}
              tagOptions={tagOptions}
              selectedSeeds={selectedSeeds}
              isSavingPrefs={isSavingPrefs}
              isLoadingRecs={isLoadingRecs}
              backendReady={backendReady}
              onToggleGenre={handleToggleGenre}
              onToggleTag={handleToggleTag}
              onToggleSeedBook={handleToggleSeedBook}
              onSelectDiscoveryMode={handleSelectDiscoveryMode}
              onChangeDiscoveryScore={handleChangeDiscoveryScore}
              onToggleQualityFilter={handleToggleQualityFilter}
              onResetPreferences={handleResetPreferences}
              onDiscover={() =>
                fetchRecommendations(null, { scrollToResults: true })
              }
            />

            {(hasLoadedRecs || isLoadingRecs || recsError) && (
              <section className="results-section" id="results">
                <div className="results-heading">
                  <div>
                    <div className="eyebrow">
                      {signalsUsed &&
                      (signalsUsed.likedCount > 0 ||
                        signalsUsed.shortlistedCount > 0 ||
                        signalsUsed.dislikedCount > 0)
                        ? "PERSONALIZED FROM YOUR SHELF"
                        : "GOODBOOKS-10K RECOMMENDATIONS"}
                    </div>
                    <h2>
                      Books picked for <em>your taste.</em>
                    </h2>
                    <p>
                      Discovery: <strong>{activeDiscoveryName}</strong>
                      {signalsUsed
                        ? ` · Liked: ${signalsUsed.likedCount} · Shortlisted: ${signalsUsed.shortlistedCount} · Excluded read/disliked: ${signalsUsed.readCount + signalsUsed.dislikedCount}`
                        : ""}
                    </p>
                  </div>
                  <span className="sample-label">
                    {storageBackend
                      ? `LIVE ENGINE · ${storageBackend.toUpperCase()}`
                      : "LIVE GOODBOOKS-10K"}
                  </span>
                </div>

                {recsError && (
                  <div className="status-banner is-error" role="alert">
                    {recsError}
                  </div>
                )}

                {isLoadingRecs && recommendations.length === 0 ? (
                  <div className="empty-state">
                    <p>Ranking recommendations from Goodbooks-10k…</p>
                  </div>
                ) : recommendations.length > 0 ? (
                  <div
                    className={`book-grid ${isLoadingRecs ? "is-updating" : ""}`}
                  >
                    {recommendations.map((book) => (
                      <BookCard
                        key={book.bookId}
                        book={book}
                        status={getBookStatus(book.bookId)}
                        busyAction={busyBookId === book.bookId}
                        onToggleInteraction={handleToggleInteraction}
                        onOpenDetails={setSelectedBook}
                      />
                    ))}
                  </div>
                ) : (
                  !isLoadingRecs && (
                    <div className="empty-state">
                      <p>
                        No books matched those filters after exclusions. Try broadening your selections.
                      </p>
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={handleResetPreferences}
                      >
                        Clear filters
                      </button>
                    </div>
                  )
                )}

                <p className="demo-disclaimer">
                  Powered by your cleaned Goodbooks-10k catalog (10,000 books) and
                  dual TF-IDF tag + author model with popularity debiasing and
                  interaction-based personalization. Explanations cite actual
                  shared tags, authors, and ratings only.
                </p>
              </section>
            )}

            <HowItWorks />
          </>
        )}
      </main>

      <Footer />

      <BookDetailModal
        book={selectedBook}
        status={selectedBook ? getBookStatus(selectedBook.bookId) : {}}
        busyAction={selectedBook && busyBookId === selectedBook.bookId}
        onClose={() => setSelectedBook(null)}
        onToggleInteraction={handleToggleInteraction}
        onMoreLikeThis={handleUseAsSeed}
      />

      {toast && (
        <div className="toast" role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </div>
  );
}
