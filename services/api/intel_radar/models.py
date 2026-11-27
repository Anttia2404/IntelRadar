"""Validated source-origin records for the ingestion pipeline.

AI-generated analysis is intentionally modeled separately in a later slice;
this record contains only values supplied by a source or by the collector.
"""

from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit


def _require_text(field_name: str, value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def _require_aware_datetime(field_name: str, value: object) -> None:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(f"{field_name} must be a timezone-aware datetime")


def _require_http_url(field_name: str, value: object) -> None:
    _require_text(field_name, value)
    try:
        parsed = urlsplit(value)
        valid = parsed.scheme in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(f"{field_name} must be an absolute HTTP(S) URL")


@dataclass(frozen=True, slots=True)
class NewsItem:
    """A source-origin article plus collector timestamps, without AI analysis."""

    title: str
    original_url: str
    source_id: str
    source_name: str
    collected_at: datetime
    published_at: datetime | None = None
    source_summary: str | None = None

    def __post_init__(self) -> None:
        _require_text("title", self.title)
        _require_http_url("original_url", self.original_url)
        _require_text("source_id", self.source_id)
        _require_text("source_name", self.source_name)
        _require_aware_datetime("collected_at", self.collected_at)
        if self.published_at is not None:
            _require_aware_datetime("published_at", self.published_at)
        if self.source_summary is not None:
            _require_text("source_summary", self.source_summary)
