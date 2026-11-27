const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../local_ui/watchlist.js"), "utf8");
function makeApi() {
    const window = {};
    vm.runInNewContext(source, { window });
    return window.IntelRadarWatchlist;
}
function storage(initial = null) {
    let value = initial;
    return {
        getItem(key) { return value; },
        setItem(key, next) { value = next; },
        value() { return value; }
    };
}

const cases = [];
function test(name, callback) { cases.push([name, callback]); }

test("watchlist persists a versioned list and deduplicates NFKC case variants", () => {
    const api = makeApi();
    const saved = storage();
    const first = api.add([], "  CAFÉ  ");
    const second = api.add(first.keywords, "cafe\u0301");
    assert.equal(first.added, true);
    assert.equal(second.added, false);
    api.write(saved, second.keywords);
    assert.equal(saved.value(), JSON.stringify({ version: 1, keywords: ["CAFÉ"] }));
    assert.equal(JSON.stringify(api.read(saved).keywords), JSON.stringify(["CAFÉ"]));
    assert.equal(JSON.stringify(makeApi().read(saved).keywords), JSON.stringify(["CAFÉ"]));
    assert.equal(JSON.stringify(api.remove(["CAFÉ", "python"], "cafe\u0301")), JSON.stringify(["python"]));
});

test("corrupt, stale, and unavailable browser storage degrades to an empty usable list", () => {
    const api = makeApi();
    for (const value of ["not-json", JSON.stringify({ version: 8, keywords: ["x"] }),
        JSON.stringify({ version: 1, keywords: ["x".repeat(81)] })]) {
        const result = api.read(storage(value));
        assert.equal(JSON.stringify(result.keywords), "[]");
        assert.match(result.warning, /Không đọc được/);
    }
    const blocked = api.read({ getItem() { throw new Error("disabled"); } });
    assert.equal(JSON.stringify(blocked.keywords), "[]");
    assert.match(blocked.warning, /Không đọc được/);
});

test("keyword count and length are bounded", () => {
    const api = makeApi();
    assert.throws(() => api.add([], " "), /không được để trống/);
    assert.throws(() => api.add([], "x".repeat(81)), /tối đa 80/);
    assert.throws(() => api.add([], "ﬁ".repeat(41)), /tối đa 80/);
    const many = Array.from({ length: api.MAX_KEYWORDS }, (_, index) => `word-${index}`);
    assert.throws(() => api.add(many, "overflow"), /tối đa 20/);
    assert.throws(() => api.write(storage(), many.concat("overflow")), /tối đa 20/);
    assert.throws(() => api.add([], "line\nbreak"), /ký tự điều khiển/);
});

test("twenty keywords of eighty Unicode code points survive storage round-trip", () => {
    const api = makeApi();
    const saved = storage();
    const symbol = String.fromCodePoint(0x1f6f0);
    const terms = Array.from({ length: 20 }, (_, index) => `${index}${symbol.repeat(80 - String(index).length)}`);
    assert.equal(terms.every(term => Array.from(term).length === 80), true);
    api.write(saved, terms);
    assert.equal(saved.value().length <= 32768, true);
    assert.equal(JSON.stringify(api.read(saved).keywords), JSON.stringify(terms));
    const escaped = JSON.stringify({ version: 1, keywords: terms })
        .replaceAll(symbol, "\\uD83D\\uDEF0");
    assert.equal(escaped.length > 4096, true);
    assert.equal(JSON.stringify(api.read(storage(escaped)).keywords), JSON.stringify(terms));
});

test("write failure is left for the UI to report without corrupting its current state", () => {
    const api = makeApi();
    assert.throws(() => api.write({ setItem() { throw new Error("quota"); } }, ["python"]), /quota/);
});

let failed = 0;
for (const [name, callback] of cases) {
    try {
        callback();
        process.stdout.write(`PASS ${name}\n`);
    } catch (error) {
        failed += 1;
        process.stderr.write(`FAIL ${name}\n${error.stack || error}\n`);
    }
}
process.stdout.write(`${cases.length - failed}/${cases.length} watchlist checks passed\n`);
if (failed) process.exitCode = 1;
