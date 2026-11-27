"""Run a loopback-only FastAPI fixture for testing the Next.js UI.

All records are synthetic and live only in memory. This entry point never
opens a database, fetches a source, or writes runtime data.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import uvicorn

from intel_radar.api import create_app
from intel_radar.models import NewsItem


def demo_items(now: datetime | None = None) -> tuple[NewsItem, ...]:
    """Return clearly labeled synthetic records for UI acceptance checks."""

    collected_at = now or datetime.now(timezone.utc)
    if collected_at.tzinfo is None or collected_at.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    source_name = "Dữ liệu mẫu kiểm thử — KHÔNG PHẢI TIN THẬT"
    fixtures = (
        (
            "DEMO — FastAPI Watchlist sample",
            "fastapi",
            "Dữ liệu tổng hợp trong bộ nhớ để kiểm tra lọc FastAPI; không phải tin thật.",
            10,
        ),
        (
            "DEMO — Python RSS sample",
            "python",
            "Dữ liệu tổng hợp trong bộ nhớ cho kiểm tra feed và bản tin.",
            35,
        ),
        (
            "DEMO — Empty-state filter sample",
            "empty",
            "Không chứa từ khóa kiểm thử rỗng.",
            50,
        ),
    )
    return tuple(
        NewsItem(
            title=title,
            original_url=f"https://example.invalid/demo/{slug}",
            source_id="demo-fixture",
            source_name=source_name,
            collected_at=collected_at,
            published_at=collected_at - timedelta(minutes=minutes),
            source_summary=summary,
        )
        for title, slug, summary, minutes in fixtures
    )


def main() -> None:
    items = demo_items()
    print("Intel Radar DEMO API: 127.0.0.1:8000 — 3 synthetic in-memory items; no database or network")
    uvicorn.run(create_app(items_provider=lambda: items), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
