import assert from "node:assert/strict";
import {
  API_BASE_URL,
  API_PATHS,
  FETCH_POLICY,
  buildApiUrl,
  safeExternalHref,
  validateWatchlistTerms,
} from "../src/lib/api-contract.mjs";

const checks = [];
function test(name, callback) { checks.push([name, callback]); }

test("all requests use fixed loopback routes; user input remains query data", () => {
  const metadataProbe = "http://169.254.169.254/latest/meta-data";
  const url = buildApiUrl("watchlist", { keyword: [metadataProbe, "AI"] });
  assert.equal(API_BASE_URL, "http://127.0.0.1:8000");
  assert.equal(url.origin, API_BASE_URL);
  assert.equal(url.pathname, API_PATHS.watchlist);
  assert.deepEqual(url.searchParams.getAll("keyword"), [metadataProbe, "AI"]);
  assert.throws(() => buildApiUrl(metadataProbe), /Unknown fixed API route/);
  assert.deepEqual(Object.values(API_PATHS), ["/api/v1/feed", "/api/v1/watchlist", "/api/v1/briefing"]);
});

test("server fetch policy disables cache, redirect, and credentials with finite timeout", () => {
  assert.equal(FETCH_POLICY.cache, "no-store");
  assert.equal(FETCH_POLICY.redirect, "error");
  assert.equal(FETCH_POLICY.credentials, "omit");
  assert.equal(FETCH_POLICY.timeoutMs, 4000);
});

test("external links accept only absolute HTTP(S) URLs without credentials", () => {
  assert.equal(safeExternalHref("https://example.test/path?q=1"), "https://example.test/path?q=1");
  assert.equal(safeExternalHref("http://example.test/source"), "http://example.test/source");
  assert.equal(safeExternalHref("javascript:alert(1)"), null);
  assert.equal(safeExternalHref("data:text/html,hello"), null);
  assert.equal(safeExternalHref("https://user:pass@example.test/"), null);
  assert.equal(safeExternalHref("not a URL"), null);
});

test("watchlist contract applies Unicode normalization, bounds, and control rejection", () => {
  assert.deepEqual(validateWatchlistTerms(["ＡＩ", "AI", " ai "]), ["AI"]);
  assert.throws(() => validateWatchlistTerms(["line\nbreak"]), /ký tự điều khiển/);
  assert.throws(() => validateWatchlistTerms(["x".repeat(81)]), /80/);
  assert.throws(() => validateWatchlistTerms(Array.from({ length: 21 }, (_, i) => `k${i}`)), /20/);
  const symbol = String.fromCodePoint(0x1f6f0);
  const maximum = Array.from({ length: 20 }, (_, i) => `${i}${symbol.repeat(80 - String(i).length)}`);
  assert.equal(maximum.every(term => Array.from(term).length === 80), true);
  assert.equal(validateWatchlistTerms(maximum).length, 20);
});

let failed = 0;
for (const [name, callback] of checks) {
  try {
    callback();
    process.stdout.write(`PASS ${name}\n`);
  } catch (error) {
    failed += 1;
    process.stderr.write(`FAIL ${name}\n${error.stack || error}\n`);
  }
}
process.stdout.write(`${checks.length - failed}/${checks.length} web contract checks passed\n`);
if (failed) process.exitCode = 1;
