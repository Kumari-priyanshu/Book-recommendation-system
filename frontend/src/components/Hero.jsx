export default function Hero({ onStart }) {
  return (
    <section className="hero">
      <div className="hero-copy">
        <div className="eyebrow">
          <span className="eyebrow-line" aria-hidden="true"></span>
          BOOK RECOMMENDATIONS WITHOUT THE SLOP
        </div>
        <h1>
          Find books you'll
          <br />
          <em>actually love.</em>
        </h1>
        <p className="hero-description">
          Not another bestseller feed. Tell Shelfwise what you enjoy reading,
          choose how far off the beaten path to look, and see why every book
          earned its spot.
        </p>
        <div className="hero-actions">
          <button type="button" className="primary-button" onClick={onStart}>
            Find my next read <span aria-hidden="true">↗</span>
          </button>
        </div>
        <div className="hero-footnote">
          <span aria-hidden="true">✳</span> Explainable picks, finite lists, zero account required.
        </div>
      </div>

      <div className="hero-art" aria-hidden="true">
        <div className="art-circle"></div>
        <div className="floating-note note-top">A story worth staying up for.</div>
        <div className="book-stack">
          <div className="art-book book-back">
            <span>
              THE ART OF
              <br />
              SLOW LIVING
            </span>
          </div>
          <div className="art-book book-middle">
            <span>
              WILD
              <br />
              &amp; WONDER
            </span>
          </div>
          <div className="art-book book-front">
            <small>THE NEXT CHAPTER</small>
            <strong>
              Somewhere
              <br />
              Between
              <br />
              the Pages
            </strong>
            <span>YOUR NEXT FAVOURITE</span>
          </div>
        </div>
        <div className="floating-note note-bottom">Made for your kind of curious.</div>
      </div>
    </section>
  );
}
