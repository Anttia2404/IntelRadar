const $ = id => document.getElementById(id);
const watchlist = window.IntelRadarWatchlist;
let activeSource = null;
let requestVersion = 0;
let savedKeywords = [];
let watchlistStorage = null;
function message(text, error = false) {
    const node = $("status");
    node.textContent = text;
    node.className = error ? "status error" : "status";
}
function safeLink(value) {
    try {
        const url = new URL(value);
        return (url.protocol === "https:" || url.protocol === "http:") && !url.username && !url.password ? url.href : null;
    } catch { return null; }
}
function render(data) {
    const area = $("results");
    area.replaceChildren();
    const label = data.label.includes("SYNTHETIC")
        ? "D\u1eef li\u1ec7u m\u1eabu - KH\u00d4NG PH\u1ea2I TIN TH\u1eacT"
        : data.label.includes("SAVED")
            ? "\u0110\u00e3 l\u01b0u trong Intel Radar"
            : "T\u1ec7p c\u1ee5c b\u1ed9 do b\u1ea1n ch\u1ecdn";
    const watchTerms = data.watchlist_keywords && data.watchlist_keywords.length
        ? ` \u00b7 Watchlist: ${data.watchlist_keywords.join(", ")}` : "";
    message(`${label} \u00b7 ${data.items.length} m\u1ee5c \u00b7 \u0111\u00e3 b\u1ecf tr\u00f9ng: ${data.duplicates_removed || 0}${watchTerms}`);
    $("save").disabled = !activeSource || activeSource.url !== "/api/preview";
    if (!data.items.length) {
        const box = document.createElement("div");
        box.className = "empty";
        const heading = document.createElement("h2");
        heading.textContent = "Kh\u00f4ng c\u00f3 m\u1ee5c ph\u00f9 h\u1ee3p";
        const note = document.createElement("p");
        note.textContent = "Th\u1eed \u0111\u1ed5i ch\u1ebf \u0111\u1ed9, ng\u00e0y ho\u1eb7c t\u1eeb kh\u00f3a.";
        box.append(heading, note);
        area.append(box);
        return;
    }
    for (const item of data.items) {
        const card = document.createElement("article");
        card.className = "card";
        const top = document.createElement("div");
        top.className = "cardtop";
        const source = document.createElement("span");
        source.textContent = item.source_name;
        const time = document.createElement("time");
        time.textContent = item.published_at || item.collected_at;
        top.append(source, time);
        const heading = document.createElement("h2");
        const href = safeLink(item.url);
        if (href) {
            const anchor = document.createElement("a");
            anchor.href = href;
            anchor.target = "_blank";
            anchor.rel = "noopener noreferrer";
            anchor.textContent = item.title;
            heading.append(anchor);
        } else {
            heading.textContent = item.title;
        }
        card.append(top, heading);
        if (item.summary) {
            const summary = document.createElement("p");
            summary.className = "summary";
            summary.textContent = item.summary;
            card.append(summary);
        }
        area.append(card);
    }
}
function currentFilters() {
    return { mode: $("mode").value, keyword: $("keyword").value, day: $("day").value };
}
function showWatchlistStatus(text, error = false) {
    const node = $("watchlistStatus");
    node.textContent = text;
    node.className = error ? "watchlist-status error" : "watchlist-status";
}
function renderWatchlist() {
    const list = $("watchlistList");
    list.replaceChildren();
    for (const term of savedKeywords) {
        const chip = document.createElement("span");
        chip.className = "keyword-chip";
        const text = document.createElement("span");
        text.textContent = term;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "\u00d7";
        remove.setAttribute("aria-label", `X\u00f3a t\u1eeb kh\u00f3a ${term}`);
        remove.addEventListener("click", () => {
            savedKeywords = watchlist.remove(savedKeywords, term);
            persistWatchlist();
        });
        chip.append(text, remove);
        list.append(chip);
    }
    if (savedKeywords.length === 0) {
        const empty = document.createElement("span");
        empty.className = "watchlist-empty";
        empty.textContent = "Ch\u01b0a l\u01b0u t\u1eeb kh\u00f3a n\u00e0o.";
        list.append(empty);
    }
}
function persistWatchlist() {
    try {
        savedKeywords = watchlist.write(watchlistStorage, savedKeywords);
        showWatchlistStatus(`${savedKeywords.length}/${watchlist.MAX_KEYWORDS} t\u1eeb kh\u00f3a \u0111\u01b0\u1ee3c l\u01b0u c\u1ee5c b\u1ed9. Kh\u1edbp chu\u1ed7i con NFKC, kh\u00f4ng ph\u00e2n bi\u1ec7t hoa th\u01b0\u1eddng trong ti\u00eau \u0111\u1ec1/t\u00f3m t\u1eaft ngu\u1ed3n.`);
    } catch {
        showWatchlistStatus("B\u1ed9 nh\u1edb tr\u00ecnh duy\u1ec7t kh\u00f4ng kh\u1ea3 d\u1ee5ng; danh s\u00e1ch ch\u1ec9 c\u00f2n trong phi\u00ean n\u00e0y.", true);
    }
    renderWatchlist();
    if (activeSource && activeSource.url === "saved-watchlist") loadSavedWatchlist();
}
function loadWatchlist() {
    try { watchlistStorage = window.localStorage; } catch { watchlistStorage = null; }
    const stored = watchlist.read(watchlistStorage);
    savedKeywords = stored.keywords;
    if (stored.warning) showWatchlistStatus(`${stored.warning} Kh\u1edbp chu\u1ed7i con NFKC, kh\u00f4ng ph\u00e2n bi\u1ec7t hoa th\u01b0\u1eddng trong ti\u00eau \u0111\u1ec1/t\u00f3m t\u1eaft ngu\u1ed3n.`, true);
    else showWatchlistStatus(`${savedKeywords.length}/${watchlist.MAX_KEYWORDS} t\u1eeb kh\u00f3a \u0111\u00e3 l\u01b0u trong tr\u00ecnh duy\u1ec7t n\u00e0y. Kh\u1edbp chu\u1ed7i con NFKC, kh\u00f4ng ph\u00e2n bi\u1ec7t hoa th\u01b0\u1eddng trong ti\u00eau \u0111\u1ec1/t\u00f3m t\u1eaft ngu\u1ed3n.`);
    renderWatchlist();
}
function saveTemporaryKeyword() {
    try {
        const result = watchlist.add(savedKeywords, $("keyword").value);
        savedKeywords = result.keywords;
        if (!result.added) {
            showWatchlistStatus("T\u1eeb kh\u00f3a n\u00e0y \u0111\u00e3 c\u00f3 trong watchlist.");
            return;
        }
        persistWatchlist();
    } catch (error) {
        showWatchlistStatus(error.message || "T\u1eeb kh\u00f3a kh\u00f4ng h\u1ee3p l\u1ec7.", true);
    }
}
async function post(url, payload, token = ++requestVersion) {
    $("save").disabled = true;
    try {
        const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        const data = await response.json();
        if (token !== requestVersion) return;
        if (!response.ok) throw new Error("Invalid request or source data");
        activeSource = { url, payload };
        render(data);
    } catch {
        if (token === requestVersion) message("Kh\u00f4ng th\u1ec3 x\u1eed l\u00fd y\u00eau c\u1ea7u n\u00e0y.", true);
    }
}
async function loadSaved(token = ++requestVersion) {
    $("save").disabled = true;
    const filters = currentFilters();
    const query = new URLSearchParams(filters);
    try {
        const response = await fetch(`/api/saved?${query.toString()}`);
        const data = await response.json();
        if (token !== requestVersion) return;
        if (!response.ok) throw new Error("Local store unavailable");
        activeSource = { url: "/api/saved", payload: filters };
        render(data);
    } catch {
        if (token === requestVersion) message("Kh\u00f4ng th\u1ec3 \u0111\u1ecdc danh s\u00e1ch \u0111\u00e3 l\u01b0u.", true);
    }
}
async function loadSavedWatchlist() {
    const token = ++requestVersion;
    if (!savedKeywords.length) {
        activeSource = null;
        $("save").disabled = true;
        const area = $("results");
        area.replaceChildren();
        const box = document.createElement("div");
        box.className = "empty";
        const heading = document.createElement("h2");
        heading.textContent = "Watchlist ch\u01b0a c\u00f3 t\u1eeb kh\u00f3a";
        const note = document.createElement("p");
        note.textContent = "L\u01b0u t\u1eeb kh\u00f3a r\u1ed3i t\u00ecm trong kho tin \u0111\u00e3 l\u01b0u.";
        box.append(heading, note);
        area.append(box);
        message("Ch\u01b0a c\u00f3 t\u1eeb kh\u00f3a watchlist \u0111\u1ec3 l\u1ecdc kho \u0111\u00e3 l\u01b0u.");
        return;
    }
    $("mode").value = "watchlist";
    const query = new URLSearchParams({ mode: "watchlist" });
    for (const term of savedKeywords) query.append("keyword", term);
    try {
        const response = await fetch(`/api/saved?${query.toString()}`);
        const data = await response.json();
        if (token !== requestVersion) return;
        if (!response.ok) throw new Error("Saved watchlist unavailable");
        activeSource = { url: "saved-watchlist", payload: { mode: "watchlist", keywords: [...savedKeywords] } };
        render(data);
    } catch {
        if (token === requestVersion) message("Kh\u00f4ng th\u1ec3 t\u00ecm trong c\u00e1c tin \u0111\u00e3 l\u01b0u.", true);
    }
}
function refresh() {
    if (!activeSource) return;
    if (activeSource.url === "/api/saved") return loadSaved();
    if (activeSource.url === "saved-watchlist") {
        if ($("mode").value !== "watchlist") return loadSaved();
        return;
    }
    const filters = currentFilters();
    post(activeSource.url, activeSource.url === "/api/demo" ? filters : { ...activeSource.payload, ...filters });
}
async function saveCurrent() {
    if (!activeSource || activeSource.url !== "/api/preview") return;
    const payload = activeSource.payload;
    const token = ++requestVersion;
    $("save").disabled = true;
    try {
        const response = await fetch("/api/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ format: payload.format, content: payload.content, collected_at: payload.collected_at }) });
        const result = await response.json();
        if (token !== requestVersion) return;
        if (!response.ok) throw new Error("Save failed");
        message(`\u0110\u00e3 l\u01b0u ${result.saved_count} m\u1ee5c; t\u1ed5ng c\u1ed9ng ${result.total}.`);
        $("save").disabled = false;
    } catch {
        if (token === requestVersion) {
            message("Kh\u00f4ng th\u1ec3 l\u01b0u d\u1eef li\u1ec7u c\u1ee5c b\u1ed9.", true);
            $("save").disabled = false;
        }
    }
}
$("demo").addEventListener("click", () => post("/api/demo", currentFilters()));
$("saved").addEventListener("click", () => loadSaved());
$("save").addEventListener("click", saveCurrent);
$("saveKeyword").addEventListener("click", saveTemporaryKeyword);
$("savedWatchlist").addEventListener("click", loadSavedWatchlist);
$("file").addEventListener("change", async event => {
    const file = event.target.files[0];
    if (!file) return;
    const token = ++requestVersion;
    activeSource = null;
    $("save").disabled = true;
    if (file.size > 1048576) { message("T\u1ec7p v\u01b0\u1ee3t gi\u1edbi h\u1ea1n 1 MiB", true); return; }
    try {
        const content = await file.text();
        const payload = { format: $("format").value, content, collected_at: new Date().toISOString(), ...currentFilters() };
        activeSource = { url: "/api/preview", payload };
        post("/api/preview", payload, token);
    } catch {
        if (token === requestVersion) message("Kh\u00f4ng th\u1ec3 \u0111\u1ecdc t\u1ec7p \u0111\u00e3 ch\u1ecdn.", true);
    }
});
$("mode").addEventListener("change", refresh);
$("keyword").addEventListener("change", refresh);
$("day").addEventListener("change", refresh);
loadWatchlist();
