export default function Navbar({ activeView, onNavigate, shelfCount }) {
  return (
    <header className="navbar">
      <button
        type="button"
        className="brand"
        onClick={() => onNavigate("discover")}
        aria-label="Shelfwise home"
      >
        <span className="brand-icon">S</span>
        shelfwise<span className="brand-period">.</span>
      </button>

      <div className="nav-note">A little less scrolling. A lot more reading.</div>

      <nav className="nav-links" aria-label="Primary navigation">
        <button
          type="button"
          className={`nav-link-btn ${activeView === "discover" ? "is-active" : ""}`}
          onClick={() => onNavigate("discover")}
        >
          Discover
        </button>
        <button
          type="button"
          className={`nav-link-btn ${activeView === "shelf" ? "is-active" : ""}`}
          onClick={() => onNavigate("shelf")}
        >
          My Shelf
          {shelfCount > 0 && <span className="nav-badge">{shelfCount}</span>}
        </button>
        <a
          className="nav-link-anchor"
          href="#how-it-works"
          onClick={() => {
            if (activeView !== "discover") onNavigate("discover");
          }}
        >
          How it works ↗
        </a>
      </nav>
    </header>
  );
}
