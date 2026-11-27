"""Unicode-aware, offline keyword filtering for source-origin feed items."""

import unicodedata
from typing import Iterable

from .models import NewsItem


def _fold(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def filter_by_keywords(
    items: Iterable[NewsItem],
    keywords: Iterable[str] | str,
) -> tuple[NewsItem, ...]:
    """Match any keyword in source title/summary using NFKC plus casefold.

    Matching is substring-based, Unicode compatibility-normalized, and
    case-insensitive. Empty keywords are ignored. Results preserve input order;
    only original source title and source-provided summary are searched.
    """

    if isinstance(keywords, str):
        keywords = (keywords,)

    normalized_keywords: list[str] = []
    for keyword in keywords:
        if not isinstance(keyword, str):
            raise TypeError("watchlist keywords must be strings")
        normalized = _fold(keyword.strip())
        if normalized and normalized not in normalized_keywords:
            normalized_keywords.append(normalized)

    if not normalized_keywords:
        return ()

    matches: list[NewsItem] = []
    for item in items:
        if not isinstance(item, NewsItem):
            raise TypeError("watchlist inputs must be NewsItem instances")
        searchable = _fold(item.title + " " + (item.source_summary or ""))
        if any(keyword in searchable for keyword in normalized_keywords):
            matches.append(item)
    return tuple(matches)
