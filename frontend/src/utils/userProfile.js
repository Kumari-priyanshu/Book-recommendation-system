// Persistent anonymous profile ID stored in browser localStorage.
// No login, password, or personal information is ever collected.

const PROFILE_ID_KEY = "shelfwise.anonymous_profile_id";
const PROFILE_ID_PATTERN = /^[A-Za-z0-9_-]{8,64}$/;

function generateAnonymousId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const rand = Math.random().toString(36).slice(2, 12);
  return `sw-${Date.now().toString(36)}-${rand}`;
}

export function getOrCreateAnonymousId() {
  try {
    const existing = window.localStorage.getItem(PROFILE_ID_KEY);
    if (existing && PROFILE_ID_PATTERN.test(existing)) {
      return existing;
    }
    const created = generateAnonymousId();
    window.localStorage.setItem(PROFILE_ID_KEY, created);
    return created;
  } catch {
    return generateAnonymousId();
  }
}

export const DEFAULT_PREFERENCES = {
  genres: [],
  tags: [],
  seedBookIds: [],
  discoveryMode: "balanced",
  discoveryScore: 50,
  qualityFilter: true,
};

export const DEFAULT_INTERACTIONS = {
  liked: [],
  disliked: [],
  shortlisted: [],
  read: [],
};
