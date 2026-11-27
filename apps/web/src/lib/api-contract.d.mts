export type ApiRoute = "feed" | "watchlist" | "briefing";
export type QueryValue = string | readonly string[] | undefined;
export const API_BASE_URL: "http://127.0.0.1:8000";
export const API_PATHS: Readonly<Record<ApiRoute, string>>;
export const FETCH_POLICY: Readonly<{
  cache: "no-store";
  redirect: "error";
  credentials: "omit";
  timeoutMs: 4000;
}>;
export function buildApiUrl(route: ApiRoute, params?: Readonly<Record<string, QueryValue>>): URL;
export function safeExternalHref(value: string): string | null;
export function validateWatchlistTerms(values: readonly string[]): string[];
