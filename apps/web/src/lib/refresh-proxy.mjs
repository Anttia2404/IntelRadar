const WEB_ORIGIN = "http://127.0.0.1:3000";
const WEB_HOST = "127.0.0.1:3000";
const API_ORIGIN = "http://127.0.0.1:8000";
const API_PATH = "/api/v1/refresh";
const ALLOWED_SOURCES = new Set(["python-blog", "github-blog-changelog", "fastapi-releases"]);
export const REFRESH_TIMEOUT_MS = 20_000;

function json(body, status) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

export function isSameOriginRefresh(request) {
  if (request.method !== "POST") return false;
  try {
    const url = new URL(request.url);
    const host = request.headers.get("host");
    const origin = request.headers.get("origin");
    const fetchSite = request.headers.get("sec-fetch-site");
    return url.pathname === "/api/refresh" &&
      host === WEB_HOST && origin === WEB_ORIGIN &&
      (fetchSite === null || fetchSite === "same-origin");
  } catch {
    return false;
  }
}

function validReport(value) {
  return value !== null && typeof value === "object" &&
    typeof value.collected_at === "string" && Array.isArray(value.sources) &&
    value.sources.length === ALLOWED_SOURCES.size && value.sources.every(source =>
      source !== null && typeof source === "object" &&
      ALLOWED_SOURCES.has(source.source_id) && typeof source.source_name === "string" &&
      (source.http_status === null || Number.isInteger(source.http_status)) &&
      ["success", "empty", "failed"].includes(source.state) &&
      Number.isInteger(source.parsed) && source.parsed >= 0 &&
      Number.isInteger(source.inserted) && source.inserted >= 0 &&
      typeof source.message === "string");
}

export async function proxyRefresh(request, fetchImpl = fetch) {
  if (!isSameOriginRefresh(request)) return json({ error: "Same-origin POST required." }, 403);
  const length = request.headers.get("content-length");
  if ((length !== null && length !== "0") || request.headers.has("transfer-encoding")) {
    return json({ error: "Refresh accepts an empty request only." }, 400);
  }
  // Next may represent a framed empty POST as an already-ended stream.
  if (request.body !== null) {
    const reader = request.body.getReader();
    try {
      const first = await reader.read();
      if (!first.done) {
        void reader.cancel().catch(() => {});
        return json({ error: "Refresh accepts an empty request only." }, 400);
      }
    } catch {
      return json({ error: "Refresh request body is invalid." }, 400);
    }
  }

  let response;
  try {
    response = await fetchImpl(`${API_ORIGIN}${API_PATH}`, {
      method: "POST",
      headers: { Accept: "application/json", Origin: WEB_ORIGIN },
      body: undefined,
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
      signal: AbortSignal.timeout(REFRESH_TIMEOUT_MS),
    });
  } catch {
    return json({ error: "FastAPI local không phản hồi; kiểm tra tiến trình và thử lại." }, 503);
  }

  if (response.status === 409) return json({ error: "Đang có lượt refresh khác chạy." }, 409);
  if (response.status !== 200) return json({ error: `FastAPI local từ chối refresh (HTTP ${response.status}).` }, 502);
  let report;
  try {
    report = await response.json();
  } catch {
    return json({ error: "FastAPI local trả kết quả không hợp lệ." }, 502);
  }
  if (!validReport(report)) return json({ error: "FastAPI local trả kết quả không hợp lệ." }, 502);
  return json(report, 200);
}
