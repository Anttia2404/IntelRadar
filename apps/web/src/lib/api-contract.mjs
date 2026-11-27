export const API_BASE_URL = "http://127.0.0.1:8000";

export const API_PATHS = Object.freeze({
  feed: "/api/v1/feed",
  watchlist: "/api/v1/watchlist",
  briefing: "/api/v1/briefing",
});

export const FETCH_POLICY = Object.freeze({
  cache: "no-store",
  redirect: "error",
  credentials: "omit",
  timeoutMs: 4000,
});

const MAX_KEYWORDS = 20;
const MAX_KEYWORD_LENGTH = 80;

export function buildApiUrl(route, params = {}) {
  const path = API_PATHS[route];
  if (!path) throw new TypeError("Unknown fixed API route");
  const url = new URL(path, API_BASE_URL);
  if (url.origin !== API_BASE_URL || !url.pathname.startsWith("/api/v1/")) {
    throw new TypeError("API route escaped its fixed loopback origin");
  }
  for (const [key, value] of Object.entries(params)) {
    if (Array.isArray(value)) {
      for (const entry of value) url.searchParams.append(key, entry);
    } else if (typeof value === "string") {
      url.searchParams.set(key, value);
    }
  }
  return url;
}

export function safeExternalHref(value) {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    if ((url.protocol !== "http:" && url.protocol !== "https:") ||
        url.username !== "" || url.password !== "") return null;
    return url.href;
  } catch {
    return null;
  }
}

function fold(value) {
  return value.normalize("NFKC").toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ");
}

export function validateWatchlistTerms(values) {
  if (!Array.isArray(values) || values.length > MAX_KEYWORDS) {
    throw new RangeError("Watchlist tối đa 20 từ khóa.");
  }
  const result = [];
  const seen = new Set();
  for (const value of values) {
    if (typeof value !== "string") throw new TypeError("Từ khóa phải là văn bản.");
    const normalized = value.normalize("NFKC").trim();
    if (!normalized) continue;
    if (Array.from(normalized).length > MAX_KEYWORD_LENGTH) {
      throw new RangeError("Mỗi từ khóa tối đa 80 ký tự Unicode.");
    }
    if (Array.from(normalized).some(character => {
      const code = character.codePointAt(0);
      return code <= 0x1f || (code >= 0x7f && code <= 0x9f);
    })) throw new RangeError("Từ khóa không được chứa ký tự điều khiển.");
    const key = fold(normalized);
    if (!seen.has(key)) {
      seen.add(key);
      result.push(normalized);
    }
  }
  return result;
}
