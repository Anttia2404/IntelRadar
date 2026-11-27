"use strict";

(function attachWatchlist(global) {
    const STORAGE_KEY = "intelRadar.watchlist.v1";
    const MAX_KEYWORDS = 20;
    const MAX_KEYWORD_LENGTH = 80;
    const MAX_STORED_LENGTH = 32768;

    function dedupeKey(value) {
        return value.normalize("NFKC").toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ");
    }

    function normalizeKeyword(value) {
        if (typeof value !== "string") throw new TypeError("Từ khóa phải là văn bản.");
        const normalized = value.normalize("NFKC").trim();
        if (!normalized) throw new RangeError("Từ khóa không được để trống.");
        if (Array.from(normalized).some(character => {
            const code = character.codePointAt(0);
            return code <= 0x1f || (code >= 0x7f && code <= 0x9f);
        })) throw new RangeError("Từ khóa không được chứa ký tự điều khiển.");
        if (Array.from(normalized).length > MAX_KEYWORD_LENGTH) {
            throw new RangeError(`Từ khóa tối đa ${MAX_KEYWORD_LENGTH} ký tự.`);
        }
        return normalized;
    }

    function cleanKeywords(values) {
        if (!Array.isArray(values) || values.length > MAX_KEYWORDS) {
            throw new RangeError(`Watchlist tối đa ${MAX_KEYWORDS} từ khóa.`);
        }
        const result = [];
        const keys = new Set();
        for (const value of values) {
            const normalized = normalizeKeyword(value);
            const key = dedupeKey(normalized);
            if (!keys.has(key)) {
                keys.add(key);
                result.push(normalized);
            }
        }
        return result;
    }

    function read(storage) {
        try {
            const raw = storage.getItem(STORAGE_KEY);
            if (raw === null) return { keywords: [], warning: "" };
            if (raw.length > MAX_STORED_LENGTH) throw new RangeError("Dữ liệu watchlist quá lớn.");
            const parsed = JSON.parse(raw);
            if (!parsed || parsed.version !== 1) throw new TypeError("Phiên bản watchlist không hợp lệ.");
            return { keywords: cleanKeywords(parsed.keywords), warning: "" };
        } catch {
            return {
                keywords: [],
                warning: "Không đọc được watchlist đã lưu; feed vẫn dùng được. Hãy lưu lại từ khóa để tạo danh sách mới."
            };
        }
    }

    function write(storage, keywords) {
        const clean = cleanKeywords(keywords);
        const serialized = JSON.stringify({ version: 1, keywords: clean });
        if (serialized.length > MAX_STORED_LENGTH) throw new RangeError("Watchlist vượt giới hạn lưu trữ.");
        storage.setItem(STORAGE_KEY, serialized);
        return clean;
    }

    function add(keywords, value) {
        const current = cleanKeywords(keywords);
        const normalized = normalizeKeyword(value);
        const key = dedupeKey(normalized);
        if (current.some(item => dedupeKey(item) === key)) return { keywords: current, added: false };
        if (current.length >= MAX_KEYWORDS) throw new RangeError(`Watchlist tối đa ${MAX_KEYWORDS} từ khóa.`);
        return { keywords: [...current, normalized], added: true };
    }

    function remove(keywords, value) {
        const key = dedupeKey(normalizeKeyword(value));
        return cleanKeywords(keywords).filter(item => dedupeKey(item) !== key);
    }

    global.IntelRadarWatchlist = Object.freeze({
        STORAGE_KEY, MAX_KEYWORDS, MAX_KEYWORD_LENGTH, normalizeKeyword,
        cleanKeywords, read, write, add, remove
    });
})(window);
