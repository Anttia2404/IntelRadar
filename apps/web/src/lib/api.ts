import {
  API_BASE_URL,
  FETCH_POLICY,
  buildApiUrl,
  type ApiRoute,
  type QueryValue,
} from "./api-contract.mjs";

export interface NewsRecord {
  title: string;
  source_id: string;
  source_name: string;
  original_url: string;
  canonical_url?: string | null;
  published_at: string | null;
  collected_at: string;
  source_summary: string | null;
}

export interface FeedResponse {
  mode: "feed";
  items: NewsRecord[];
  duplicates_removed: number;
  invalid_urls_skipped: number;
}

export interface WatchlistResponse {
  mode: "watchlist";
  keywords: string[];
  match_rule: string;
  items: NewsRecord[];
  duplicates_removed: number;
  invalid_urls_skipped: number;
}

export interface BriefingResponse {
  mode: "briefing";
  day: string;
  timezone: string;
  entries: NewsRecord[];
}

export class LocalApiError extends Error {
  constructor() {
    super("FastAPI cục bộ không phản hồi dữ liệu hợp lệ.");
    this.name = "LocalApiError";
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseNewsRecord(value: unknown): NewsRecord | null {
  if (!isRecord(value)) return null;
  const requiredText = ["title", "source_id", "source_name", "original_url", "collected_at"];
  if (requiredText.some(key => typeof value[key] !== "string")) return null;
  if (value.published_at !== null && typeof value.published_at !== "string") return null;
  if (value.source_summary !== null && typeof value.source_summary !== "string") return null;
  if (value.canonical_url !== undefined && value.canonical_url !== null &&
      typeof value.canonical_url !== "string") return null;
  return {
    title: value.title as string,
    source_id: value.source_id as string,
    source_name: value.source_name as string,
    original_url: value.original_url as string,
    canonical_url: value.canonical_url as string | null | undefined,
    published_at: value.published_at as string | null,
    collected_at: value.collected_at as string,
    source_summary: value.source_summary as string | null,
  };
}

function parseItems(value: unknown): NewsRecord[] {
  if (!Array.isArray(value)) throw new LocalApiError();
  const items = value.map(parseNewsRecord);
  if (items.some(item => item === null)) throw new LocalApiError();
  return items as NewsRecord[];
}

async function requestJson(route: ApiRoute, params: Readonly<Record<string, QueryValue>>): Promise<unknown> {
  const url = buildApiUrl(route, params);
  if (url.origin !== API_BASE_URL) throw new LocalApiError();
  try {
    const response = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: FETCH_POLICY.credentials,
      cache: FETCH_POLICY.cache,
      redirect: FETCH_POLICY.redirect,
      signal: AbortSignal.timeout(FETCH_POLICY.timeoutMs),
    });
    if (!response.ok) throw new LocalApiError();
    return await response.json() as unknown;
  } catch {
    throw new LocalApiError();
  }
}

export async function fetchFeed(): Promise<FeedResponse> {
  const value = await requestJson("feed", {});
  if (!isRecord(value) || value.mode !== "feed" ||
      !Number.isInteger(value.duplicates_removed) || !Number.isInteger(value.invalid_urls_skipped)) {
    throw new LocalApiError();
  }
  return {
    mode: "feed",
    items: parseItems(value.items),
    duplicates_removed: value.duplicates_removed as number,
    invalid_urls_skipped: value.invalid_urls_skipped as number,
  };
}

export async function fetchWatchlist(keywords: readonly string[]): Promise<WatchlistResponse> {
  const value = await requestJson("watchlist", { keyword: keywords });
  if (!isRecord(value) || value.mode !== "watchlist" || !Array.isArray(value.keywords) ||
      value.keywords.some(term => typeof term !== "string") || typeof value.match_rule !== "string" ||
      !Number.isInteger(value.duplicates_removed) || !Number.isInteger(value.invalid_urls_skipped)) {
    throw new LocalApiError();
  }
  return {
    mode: "watchlist",
    keywords: value.keywords as string[],
    match_rule: value.match_rule,
    items: parseItems(value.items),
    duplicates_removed: value.duplicates_removed as number,
    invalid_urls_skipped: value.invalid_urls_skipped as number,
  };
}

export async function fetchBriefing(day?: string): Promise<BriefingResponse> {
  const params: Record<string, QueryValue> = { timezone: "+07:00" };
  if (day) params.day = day;
  const value = await requestJson("briefing", params);
  if (!isRecord(value) || value.mode !== "briefing" || typeof value.day !== "string" ||
      typeof value.timezone !== "string") throw new LocalApiError();
  return {
    mode: "briefing",
    day: value.day,
    timezone: value.timezone,
    entries: parseItems(value.entries),
  };
}
