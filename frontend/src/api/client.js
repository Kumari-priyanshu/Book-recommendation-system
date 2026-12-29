// API client for the Shelfwise FastAPI backend.
// Vite proxies `/api` to http://127.0.0.1:8000 in development.

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api";

export class ApiError extends Error {
  constructor(message, status, detail = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export async function apiRequest(path, options = {}) {
  const url = `${API_BASE}${path}`;
  let response;
  try {
    response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });
  } catch {
    throw new ApiError(
      "Cannot reach Shelfwise API. Make sure FastAPI is running on http://127.0.0.1:8000.",
      0
    );
  }

  if (!response.ok) {
    let detail = null;
    try {
      detail = await response.json();
    } catch {
      detail = null;
    }
    const msg =
      typeof detail?.detail === "string"
        ? detail.detail
        : `Request failed (${response.status})`;
    throw new ApiError(msg, response.status, detail);
  }

  if (response.status === 204) {
    return null;
  }
  return response.json();
}

export const shelfwiseApi = {
  health: () => apiRequest("/health"),
  getFilters: () => apiRequest("/meta/filters"),
  searchBooks: (query, limit = 10) =>
    apiRequest(`/books/search?q=${encodeURIComponent(query)}&limit=${limit}`),
  getBook: (bookId, { enrich = true } = {}) =>
    apiRequest(`/books/${bookId}?enrich=${enrich ? "true" : "false"}`),
  getMetadataStatus: () => apiRequest("/metadata/status"),
  getSimilar: (bookId, limit = 6) =>
    apiRequest(`/books/${bookId}/similar?limit=${limit}`),

  // Anonymous profiles, preferences, shelf & interactions
  getOrCreateProfile: (profileId) =>
    apiRequest(`/profiles/${encodeURIComponent(profileId)}`, { method: "POST" }),
  savePreferences: (profileId, preferences) =>
    apiRequest(`/profiles/${encodeURIComponent(profileId)}/preferences`, {
      method: "PUT",
      body: JSON.stringify(preferences),
    }),
  getShelf: (profileId) =>
    apiRequest(`/profiles/${encodeURIComponent(profileId)}/shelf`),
  addInteraction: (profileId, bookId, interactionType) =>
    apiRequest(`/profiles/${encodeURIComponent(profileId)}/interactions`, {
      method: "POST",
      body: JSON.stringify({ bookId, interactionType }),
    }),
  removeInteraction: (profileId, interactionType, bookId) =>
    apiRequest(
      `/profiles/${encodeURIComponent(profileId)}/interactions/${encodeURIComponent(
        interactionType
      )}/${bookId}`,
      { method: "DELETE" }
    ),

  // Personalized recommendations
  getRecommendations: (payload) =>
    apiRequest("/recommendations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
