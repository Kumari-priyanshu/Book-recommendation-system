

import { useState } from "react";

const genres = [
  "Fantasy", "Romance", "Mystery", "Thriller",
  "Science Fiction", "Historical Fiction",
  "Literary Fiction", "Young Adult", "Non-fiction"
];

const sampleBooks = [
  {
    id: 1,
    title: "The Night Circus",
    author: "Erin Morgenstern",
    genre: "Fantasy",
    rating: "4.03",
    reason: "A magical, atmospheric story for readers who enjoy immersive worlds.",
    color: "cover-one",
    mark: "A world of\npossibilities"
  },
  {
    id: 2,
    title: "The Seven Husbands of Evelyn Hugo",
    author: "Taylor Jenkins Reid",
    genre: "Romance",
    rating: "4.41",
    reason: "Character-driven storytelling with emotional depth and unexpected turns.",
    color: "cover-two",
    mark: "A life\nremembered"
  },
  {
    id: 3,
    title: "The Shadow of the Wind",
    author: "Carlos Ruiz Zafón",
    genre: "Mystery",
    rating: "4.28",
    reason: "A mysterious literary adventure with a strong sense of atmosphere.",
    color: "cover-three",
    mark: "Some books\nnever leave us"
  }
];

function App() {
  const [selectedGenres, setSelectedGenres] = useState([]);
  const [discovery, setDiscovery] = useState("Balanced");
  const [started, setStarted] = useState(false);
  const [showResults, setShowResults] = useState(false);
  const [liked, setLiked] = useState([]);
  const [read, setRead] = useState([]);
  const [hidden, setHidden] = useState([]);

  function toggleGenre(genre) {
    setSelectedGenres((current) =>
      current.includes(genre)
        ? current.filter((item) => item !== genre)
        : [...current, genre]
    );
  }

  const visibleBooks = sampleBooks.filter((book) => {
    const matchesGenre =
      selectedGenres.length === 0 ||
      selectedGenres.includes(book.genre);
    return matchesGenre && !hidden.includes(book.id);
  });

  return (
    <div className="app">
      <nav className="navbar">
        <a className="brand" href="#">
          <span className="brand-icon">S</span>
          shelfwise<span className="brand-period">.</span>
        </a>
        <div className="nav-note">A little less scrolling. A lot more reading.</div>
        <a className="nav-link" href="#how-it-works">How it works ↗</a>
      </nav>

      <main>
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow">
              <span className="eyebrow-line"></span>
              YOUR NEXT CHAPTER STARTS HERE
            </div>
            <h1>Find books you'll<br />
              <em>actually love.</em>
            </h1>
            <p className="hero-description">
              Not another list of bestsellers. Tell us what you love
              reading, and discover stories that feel like they were
              picked just for you.
            </p>
            <button
              className="primary-button"
              onClick={() => {
                setStarted(true);
                document.getElementById("preferences")?.scrollIntoView({
                  behavior: "smooth"
                });
              }}
            >
              Find my next read <span>↗</span>
            </button>
            <div className="hero-footnote">
              <span>✳</span> Thoughtful recommendations, not endless feeds.
            </div>
          </div>

          <div className="hero-art">
            <div className="art-circle"></div>
            <div className="floating-note note-top">A story worth staying up for.</div>
            <div className="book-stack">
              <div className="art-book book-back">
                <span>THE ART OF<br />SLOW LIVING</span>
              </div>
              <div className="art-book book-middle">
                <span>WILD<br />& WONDER</span>
              </div>
              <div className="art-book book-front">
                <small>THE NEXT CHAPTER</small>
                <strong>Somewhere<br />Between<br />the Pages</strong>
                <span>YOUR NEXT FAVOURITE</span>
              </div>
            </div>
            <div className="floating-note note-bottom">Made for your kind of curious.</div>
          </div>
        </section>

        <section className="preference-section" id="preferences">
          <div className="section-heading">
            <div className="eyebrow">LET'S GET TO KNOW YOUR TASTE</div>
            <h2>Your reading mood, <em>your rules.</em></h2>
            <p>A few choices help us move beyond the usual recommendations.</p>
          </div>

          <div className="preference-card">
            <div className="step-label">01 <span> / YOUR INTERESTS</span></div>
            <h3>What do you love getting lost in?</h3>
            <p className="helper">Pick as many genres as you like.</p>

            <div className="genre-list">
              {genres.map((genre) => (
                <button
                  key={genre}
                  className={`genre-chip ${selectedGenres.includes(genre) ? "selected" : ""}`}
                  onClick={() => toggleGenre(genre)}
                >
                  {selectedGenres.includes(genre) ? "✓ " : "+ "}
                  {genre}
                </button>
              ))}
            </div>

            <div className="preference-divider"></div>

            <div className="step-label">02 <span> / DISCOVERY STYLE</span></div>
            <h3>How adventurous should we be?</h3>
            <p className="helper">Choose the kind of discovery you want today.</p>

            <div className="discovery-options">
              {[
                {
                  name: "Familiar",
                  detail: "Books close to what I already love.",
                  symbol: "↗"
                },
                {
                  name: "Balanced",
                  detail: "A mix of familiar and unexpected.",
                  symbol: "◈"
                },
                {
                  name: "Surprise me",
                  detail: "Show me something I wouldn't find myself.",
                  symbol: "✳"
                }
              ].map((option) => (
                <button
                  key={option.name}
                  className={`discovery-option ${discovery === option.name ? "active" : ""}`}
                  onClick={() => setDiscovery(option.name)}
                >
                  <span className="option-symbol">{option.symbol}</span>
                  <span className="option-copy">
                    <strong>{option.name}</strong>
                    <small>{option.detail}</small>
                  </span>
                  <span className="option-radio">
                    {discovery === option.name ? "●" : "○"}
                  </span>
                </button>
              ))}
            </div>

            <button
              className="primary-button generate-button"
              onClick={() => {
                setShowResults(true);
                setHidden([]);
                document.getElementById("results")?.scrollIntoView({
                  behavior: "smooth"
                });
              }}
            >
              Discover my books <span>↗</span>
            </button>
            <p className="privacy-note">
              No account needed for this preview. Your choices stay on this page.
            </p>
          </div>
        </section>

        {showResults && (
          <section className="results-section" id="results">
            <div className="results-heading">
              <div>
                <div className="eyebrow">YOUR SHELF, YOUR WAY</div>
                <h2>A few stories to <em>explore.</em></h2>
                <p>
                  {selectedGenres.length
                    ? `Showing sample picks for ${selectedGenres.join(", ")}.`
                    : "A little mix to get your discovery started."}
                </p>
              </div>
              <span className="sample-label">DEMO RECOMMENDATIONS</span>
            </div>

            <div className="book-grid">
              {visibleBooks.map((book) => (
                <article className="book-card" key={book.id}>
                  <div className={`book-cover ${book.color}`}>
                    <span className="cover-kicker">SHELFWISE PICK</span>
                    <strong>{book.title}</strong>
                    <small>{book.author}</small>
                    <span className="cover-decoration">✳</span>
                  </div>
                  <div className="book-info">
                    <div className="book-genre">{book.genre}</div>
                    <h3>{book.title}</h3>
                    <p className="book-author">{book.author}</p>
                    <div className="book-rating">★ {book.rating} <span>Goodreads rating</span></div>
                    <p className="book-reason">{book.reason}</p>
                    <div className="book-actions">
                      <button
                        className={liked.includes(book.id) ? "action active-action" : "action"}
                        onClick={() => setLiked((old) =>
                          old.includes(book.id)
                            ? old.filter((id) => id !== book.id)
                            : [...old, book.id]
                        )}
                      >
                        {liked.includes(book.id) ? "♥ Liked" : "♡ Like"}
                      </button>
                      <button
                        className={read.includes(book.id) ? "action active-action" : "action"}
                        onClick={() => setRead((old) =>
                          old.includes(book.id)
                            ? old.filter((id) => id !== book.id)
                            : [...old, book.id]
                        )}
                      >
                        {read.includes(book.id) ? "✓ Read" : "Already read"}
                      </button>
                      <button
                        className="action dismiss-action"
                        onClick={() => setHidden((old) => [...old, book.id])}
                      >
                        Not for me
                      </button>
                    </div>
                  </div>
                </article>
              ))}
            </div>

            {visibleBooks.length === 0 && (
              <p className="empty-message">
                No sample books in that combination yet. Try selecting fewer genres.
              </p>
            )}
            <p className="demo-disclaimer">
              These are illustrative demo results, not yet generated by your hybrid recommender.
            </p>
          </section>
        )}

        <section className="how-section" id="how-it-works">
          <div className="eyebrow">THE IDEA BEHIND SHELFWISE</div>
          <h2>Less algorithm.<br /><em>More understanding.</em></h2>
          <div className="how-grid">
            <div><span>01</span><h3>Your taste first</h3><p>Start with the genres, themes and books you genuinely enjoy.</p></div>
            <div><span>02</span><h3>Beyond bestsellers</h3><p>Discover books beyond the same popular titles everyone sees.</p></div>
            <div><span>03</span><h3>Every pick has a reason</h3><p>Understand why a book made your list, and shape what comes next.</p></div>
          </div>
        </section>
      </main>

      <footer>
        <a className="brand" href="#"><span className="brand-icon">S</span> shelfwise<span className="brand-period">.</span></a>
        <span>Built for people who'd rather read than scroll.</span>
      </footer>
    </div>
  );
}

export default App;
