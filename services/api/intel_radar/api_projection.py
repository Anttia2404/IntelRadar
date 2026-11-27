"""Framework-independent read projections for the local Intel Radar API."""

from __future__ import annotations

import unicodedata
from datetime import date, datetime, tzinfo
from typing import Iterable

from .briefing import build_daily_briefing
from .feed import FeedResult, build_feed
from .models import NewsItem
from .watchlist import filter_by_keywords

MAX_WATCHLIST_KEYWORDS = 20
MAX_WATCHLIST_KEYWORD_LENGTH = 80


def normalize_watchlist_keywords(values: Iterable[str]) -> tuple[str, ...]:
    """Validate and NFKC-deduplicate a bounded list of keyword filters."""

    if isinstance(values, str):
        values = (values,)
    else:
        values = tuple(values)
    if len(values) > MAX_WATCHLIST_KEYWORDS:
        raise ValueError("at most 20 watchlist keywords are allowed")
    keywords: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            raise ValueError("keywords must be strings")
        normalized = unicodedata.normalize("NFKC", value).strip()
        if not normalized:
            continue
        if len(normalized) > MAX_WATCHLIST_KEYWORD_LENGTH:
            raise ValueError("each keyword must be at most 80 Unicode characters")
        if any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in normalized):
            raise ValueError("keywords may not contain control characters")
        folded = normalized.casefold()
        if folded not in seen:
            seen.add(folded)
            keywords.append(normalized)
            if len(keywords) > MAX_WATCHLIST_KEYWORDS:
                raise ValueError("at most 20 watchlist keywords are allowed")
    return tuple(keywords)


def _serialize_item(item: NewsItem, canonical_url: str | None = None) -> dict[str, object]:
    return {
        "title": item.title,
        "source_id": item.source_id,
        "source_name": item.source_name,
        "original_url": item.original_url,
        "canonical_url": canonical_url,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "collected_at": item.collected_at.isoformat(),
        "source_summary": item.source_summary,
    }


def project_feed(items: Iterable[NewsItem]) -> dict[str, object]:
    """Create a deterministic feed response from source records."""

    feed: FeedResult = build_feed(items)
    return {
        "mode": "feed",
        "items": [_serialize_item(entry.item, entry.canonical_url) for entry in feed.entries],
        "duplicates_removed": feed.duplicates_removed,
        "invalid_urls_skipped": feed.invalid_urls_skipped,
    }


def project_watchlist(
    items: Iterable[NewsItem], keywords: Iterable[str]
) -> dict[str, object]:
    """Match any validated term against source title/summary via shared logic."""

    normalized = normalize_watchlist_keywords(keywords)
    if not normalized:
        raise ValueError("at least one keyword is required")
    feed = build_feed(items)
    matches = filter_by_keywords(feed.items, normalized)
    return {
        "mode": "watchlist",
        "keywords": list(normalized),
        "match_rule": "Chuỗi con NFKC, không phân biệt hoa thường trong tiêu đề hoặc tóm tắt nguồn; khớp bất kỳ từ khóa nào",
        "items": [_serialize_item(item) for item in matches],
        "duplicates_removed": feed.duplicates_removed,
        "invalid_urls_skipped": feed.invalid_urls_skipped,
    }


def project_briefing(
    items: Iterable[NewsItem], *, day: date, timezone: tzinfo
) -> dict[str, object]:
    """Project an existing source-linked briefing without generated prose."""

    feed = build_feed(items)
    briefing = build_daily_briefing(feed.items, day=day, timezone=timezone)
    return {
        "mode": "briefing",
        "day": briefing.day.isoformat(),
        "timezone": briefing.timezone_name,
        "entries": [
            {
                "title": entry.title,
                "source_id": entry.source_id,
                "source_name": entry.source_name,
                "original_url": entry.original_url,
                "published_at": entry.published_at.isoformat() if entry.published_at else None,
                "collected_at": entry.collected_at.isoformat(),
                "source_summary": entry.source_summary,
            }
            for entry in briefing.entries
        ],
    }
