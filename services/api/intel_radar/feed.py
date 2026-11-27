"""Deterministic offline feed aggregation and cross-source deduplication."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from .models import NewsItem
from .sources.url import URLValidationError, canonicalize_url


@dataclass(frozen=True, slots=True)
class FeedEntry:
    """A source item paired with the independent key used to deduplicate it."""

    item: NewsItem
    canonical_url: str


@dataclass(frozen=True, slots=True)
class FeedResult:
    """Aggregated entries and counts for skipped URLs and removed duplicates."""

    entries: tuple[FeedEntry, ...]
    duplicates_removed: int
    invalid_urls_skipped: int

    @property
    def items(self) -> tuple[NewsItem, ...]:
        """Return the source records in display order."""

        return tuple(entry.item for entry in self.entries)


def _effective_time(item: NewsItem) -> datetime:
    return (item.published_at or item.collected_at).astimezone(timezone.utc)


def build_feed(items: Iterable[NewsItem]) -> FeedResult:
    """Deduplicate exact canonical URLs, then stably sort newest first.

    The first valid item encountered wins a duplicate URL, independent of its
    later sort position. Invalid URLs are skipped and counted. Equal effective
    timestamps retain their input order. The effective sort time is publication
    time when available, otherwise collection time.
    """

    entries: list[FeedEntry] = []
    seen: set[str] = set()
    duplicates_removed = 0
    invalid_urls_skipped = 0

    for item in items:
        if not isinstance(item, NewsItem):
            raise TypeError("feed inputs must be NewsItem instances")
        try:
            canonical_url = canonicalize_url(item.original_url)
        except URLValidationError:
            invalid_urls_skipped += 1
            continue
        if canonical_url in seen:
            duplicates_removed += 1
            continue
        seen.add(canonical_url)
        entries.append(FeedEntry(item=item, canonical_url=canonical_url))

    entries.sort(key=lambda entry: _effective_time(entry.item), reverse=True)
    return FeedResult(
        entries=tuple(entries),
        duplicates_removed=duplicates_removed,
        invalid_urls_skipped=invalid_urls_skipped,
    )
