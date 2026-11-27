"""Source-linked daily briefing assembly without generated prose."""

from dataclasses import dataclass
from datetime import date, datetime, time, tzinfo
from typing import Iterable

from .models import NewsItem


@dataclass(frozen=True, slots=True)
class BriefingEntry:
    """Verifiable source fields copied directly from one collected item."""

    title: str
    source_id: str
    source_name: str
    original_url: str
    published_at: datetime | None
    collected_at: datetime
    source_summary: str | None


@dataclass(frozen=True, slots=True)
class DailyBriefing:
    """A local-calendar-day set of source-linked entries and timezone label."""

    day: date
    timezone_name: str
    entries: tuple[BriefingEntry, ...]


def _timezone_name(zone: tzinfo, day: date) -> str:
    key = getattr(zone, "key", None)
    if isinstance(key, str) and key:
        return key
    local_midnight = datetime.combine(day, time.min, tzinfo=zone)
    return local_midnight.tzname() or str(zone)


def build_daily_briefing(
    items: Iterable[NewsItem],
    *,
    day: date,
    timezone: tzinfo,
) -> DailyBriefing:
    """Select records for a local day in the supplied timezone.

    Publication time determines the day when present; otherwise collection
    time does. The input is expected to be a deduplicated feed and its order is
    preserved. Entries contain only source/collector fields; no summary,
    citation, or narrative is synthesized.
    """

    if not isinstance(day, date) or isinstance(day, datetime):
        raise TypeError("day must be a date, not a datetime")
    if not isinstance(timezone, tzinfo):
        raise TypeError("timezone must be a datetime timezone")

    entries: list[BriefingEntry] = []
    for item in items:
        if not isinstance(item, NewsItem):
            raise TypeError("briefing inputs must be NewsItem instances")
        effective_time = item.published_at or item.collected_at
        if effective_time.astimezone(timezone).date() != day:
            continue
        entries.append(
            BriefingEntry(
                title=item.title,
                source_id=item.source_id,
                source_name=item.source_name,
                original_url=item.original_url,
                published_at=item.published_at,
                collected_at=item.collected_at,
                source_summary=item.source_summary,
            )
        )

    return DailyBriefing(
        day=day,
        timezone_name=_timezone_name(timezone, day),
        entries=tuple(entries),
    )
