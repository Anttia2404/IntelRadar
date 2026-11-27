import assert from "node:assert/strict";
import { isSameOriginRefresh, proxyRefresh, REFRESH_TIMEOUT_MS } from "../src/lib/refresh-proxy.mjs";

const report = {
  collected_at: "2026-11-27T10:00:00+07:00",
  sources: [
    { source_id: "python-blog", source_name: "Python Blog", http_status: 200, state: "success", parsed: 1, inserted: 1, message: "updated" },
    { source_id: "github-blog-changelog", source_name: "GitHub Changelog", http_status: 200, state: "success", parsed: 1, inserted: 1, message: "updated" },
    { source_id: "fastapi-releases", source_name: "GitHub: fastapi/fastapi", http_status: 200, state: "success", parsed: 1, inserted: 1, message: "updated" },
  ],
};

function makeRequest({
  url = "http://127.0.0.1:3000/api/refresh",
  method = "POST",
  host = "127.0.0.1:3000",
  origin = "http://127.0.0.1:3000",
  fetchSite = "same-origin",
  body,
} = {}) {
  const headers = { Host: host, Origin: origin };
  if (fetchSite !== null) headers["Sec-Fetch-Site"] = fetchSite;
  return new Request(url, { method, headers, body });
}

const checks = [];
function test(name, callback) { checks.push([name, callback]); }

test("same-origin route rejects cross-origin, wrong host, and GET requests", () => {
  assert.equal(isSameOriginRefresh(makeRequest()), true);
  // The framework can reconstruct an internal URL authority independently of browser headers.
  assert.equal(isSameOriginRefresh(makeRequest({ url: "http://localhost:3000/api/refresh" })), true);
  assert.equal(isSameOriginRefresh(makeRequest({ origin: "http://evil.test" })), false);
  assert.equal(isSameOriginRefresh(makeRequest({ host: "localhost:3000" })), false);
  assert.equal(isSameOriginRefresh(makeRequest({ fetchSite: "cross-site" })), false);
  assert.equal(isSameOriginRefresh(makeRequest({ method: "GET" })), false);
  assert.equal(isSameOriginRefresh(makeRequest({ url: "http://127.0.0.1:3000/other" })), false);
});

test("same-origin route proxies only to the fixed API without cookies or redirects", async () => {
  const calls = [];
  const response = await proxyRefresh(makeRequest(), async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify(report), { status: 200 });
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), report);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/refresh");
  assert.equal(calls[0].options.method, "POST");
  assert.deepEqual(calls[0].options.headers, { Accept: "application/json", Origin: "http://127.0.0.1:3000" });
  assert.equal(calls[0].options.credentials, "omit");
  assert.equal(calls[0].options.redirect, "error");
  assert.equal(calls[0].options.cache, "no-store");
  assert.equal(calls[0].options.body, undefined);
  assert.equal(REFRESH_TIMEOUT_MS, 20_000);
  assert.ok(calls[0].options.signal instanceof AbortSignal);
});

test("invalid browser requests and bodies do not trigger upstream refresh", async () => {
  let calls = 0;
  const fake = async () => { calls += 1; return new Response("{}", { status: 200 }); };
  assert.equal((await proxyRefresh(makeRequest({ origin: "http://evil.test" }), fake)).status, 403);
  assert.equal((await proxyRefresh(makeRequest({ body: "{}" }), fake)).status, 400);
  assert.equal(calls, 0);
});

test("production request may carry an already-ended body stream", async () => {
  const empty = makeRequest();
  const response = await proxyRefresh({
    method: empty.method, url: empty.url, headers: empty.headers,
    body: new ReadableStream({ start(controller) { controller.close(); } }),
  }, async () => new Response(JSON.stringify(report)));
  assert.equal(response.status, 200);
});

test("upstream busy, unavailable, and malformed responses produce bounded local errors", async () => {
  assert.equal((await proxyRefresh(makeRequest(), async () => new Response("{}", { status: 409 }))).status, 409);
  assert.equal((await proxyRefresh(makeRequest(), async () => { throw new Error("private"); })).status, 503);
  assert.equal((await proxyRefresh(makeRequest(), async () => new Response("{}", { status: 200 }))).status, 502);
});

let failed = 0;
for (const [name, callback] of checks) {
  try {
    await callback();
    process.stdout.write(`PASS ${name}\n`);
  } catch (error) {
    failed += 1;
    process.stderr.write(`FAIL ${name}\n${error.stack || error}\n`);
  }
}
process.stdout.write(`${checks.length - failed}/${checks.length} local refresh checks passed\n`);
if (failed) process.exitCode = 1;
