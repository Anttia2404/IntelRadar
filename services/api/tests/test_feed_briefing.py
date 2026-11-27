"""Offline integration tests for source adapters, feed, watchlist, and briefing."""

import unittest
from datetime import date, datetime, timedelta, timezone

from intel_radar.briefing import build_daily_briefing
from intel_radar.feed import build_feed
from intel_radar.models import NewsItem
from intel_radar.sources.rss_atom import ATOM_NAMESPACE, RSSAtomAdapter
from intel_radar.watchlist import filter_by_keywords


ICT = timezone(timedelta(hours=7), name="ICT")
COLLECTED_AT = datetime(2026, 11, 26, 10, 0, tzinfo=ICT)


def make_item(
    title: str,
    url: str,
    *,
    source_id: str = "source",
    source_name: str = "Source",
    published_at: datetime | None = None,
    collected_at: datetime = COLLECTED_AT,
    source_summary: str | None = None,
) -> NewsItem:
    return NewsItem(
        title=title,
        original_url=url,
        source_id=source_id,
        source_name=source_name,
        collected_at=collected_at,
        published_at=published_at,
        source_summary=source_summary,
    )


class FeedAggregationTests(unittest.TestCase):
    def test_cross_source_duplicates_keep_first_and_sort_stably(self) -> None:
        tie_first = make_item(
            "Tie first",
            "https://example.test/tie-first",
            published_at=datetime(2026, 11, 26, 8, 0, tzinfo=timezone.utc),
        )
        tie_second = make_item(
            "Tie second",
            "https://example.test/tie-second",
            published_at=datetime(2026, 11, 26, 15, 0, tzinfo=ICT),
        )
        newest = make_item(
            "Newest",
            "https://example.test/newest",
            published_at=datetime(2026, 11, 26, 9, 0, tzinfo=timezone.utc),
        )
        duplicate = make_item(
            "Duplicate from another source",
            "https://EXAMPLE.test:443/tie-first#section",
            source_id="other",
            source_name="Other",
            published_at=datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc),
        )
        invalid = make_item("Invalid URL", "https://user:pass@example.test/private")

        result = build_feed([tie_first, tie_second, newest, duplicate, invalid])

        self.assertEqual(
            [item.title for item in result.items],
            ["Newest", "Tie first", "Tie second"],
        )
        self.assertEqual(result.duplicates_removed, 1)
        self.assertEqual(result.invalid_urls_skipped, 1)
        self.assertEqual(result.items[1].original_url, tie_first.original_url)
        self.assertEqual(
            result.entries[1].canonical_url,
            "https://example.test/tie-first",
        )

    def test_collection_time_is_sort_fallback_when_publication_is_missing(self) -> None:
        older = make_item(
            "Older collection",
            "https://example.test/older",
            collected_at=datetime(2026, 11, 26, 7, 0, tzinfo=timezone.utc),
        )
        newer = make_item(
            "Newer collection",
            "https://example.test/newer",
            collected_at=datetime(2026, 11, 26, 9, 0, tzinfo=timezone.utc),
        )

        result = build_feed([older, newer])

        self.assertEqual([item.title for item in result.items], ["Newer collection", "Older collection"])

    def test_empty_feed_is_empty(self) -> None:
        result = build_feed([])

        self.assertEqual(result.items, ())
        self.assertEqual(result.duplicates_removed, 0)
        self.assertEqual(result.invalid_urls_skipped, 0)


class WatchlistTests(unittest.TestCase):
    def test_unicode_nfkc_casefold_matches_title_and_source_summary(self) -> None:
        title_match = make_item("Straße launches a tool", "https://example.test/1")
        summary_match = make_item(
            "Another story",
            "https://example.test/2",
            source_summary="Includes ＡＩ research",
        )
        no_match = make_item("Cooking news", "https://example.test/3")

        matched = filter_by_keywords(
            [title_match, summary_match, no_match],
            ["STRASSE", "ai"],
        )

        self.assertEqual(matched, (title_match, summary_match))

    def test_empty_keywords_and_empty_items_match_nothing(self) -> None:
        item = make_item("AI news", "https://example.test/1")

        self.assertEqual(filter_by_keywords([item], [" ", ""]), ())
        self.assertEqual(filter_by_keywords([], ["ai"]), ())


class DailyBriefingTests(unittest.TestCase):
    def test_local_day_uses_publication_then_collection_time(self) -> None:
        published_inside = make_item(
            "Published near UTC boundary",
            "https://example.test/published",
            published_at=datetime(2026, 11, 25, 17, 30, tzinfo=timezone.utc),
            source_name="RSS",
        )
        collection_fallback_inside = make_item(
            "Collected near UTC boundary",
            "https://example.test/collected",
            collected_at=datetime(2026, 11, 25, 18, 0, tzinfo=timezone.utc),
            source_id="github",
            source_name="GitHub Radar",
        )
        published_outside = make_item(
            "Published next local day",
            "https://example.test/outside",
            published_at=datetime(2026, 11, 26, 17, 30, tzinfo=timezone.utc),
        )

        briefing = build_daily_briefing(
            [published_inside, collection_fallback_inside, published_outside],
            day=date(2026, 11, 26),
            timezone=ICT,
        )

        self.assertEqual(briefing.timezone_name, "ICT")
        self.assertEqual(
            [entry.title for entry in briefing.entries],
            ["Published near UTC boundary", "Collected near UTC boundary"],
        )
        self.assertEqual(briefing.entries[0].original_url, published_inside.original_url)
        self.assertEqual(briefing.entries[0].source_name, "RSS")
        self.assertEqual(briefing.entries[1].source_id, "github")
        self.assertIsNone(briefing.entries[1].source_summary)

    def test_plus_seven_utc_boundary_1659_and_1700_is_local_midnight(self) -> None:
        before_midnight = make_item(
            "Before midnight",
            "https://example.test/before-midnight",
            published_at=datetime(2026, 11, 26, 16, 59, tzinfo=timezone.utc),
        )
        at_midnight = make_item(
            "At midnight",
            "https://example.test/at-midnight",
            published_at=datetime(2026, 11, 26, 17, 0, tzinfo=timezone.utc),
        )

        previous_local_day = build_daily_briefing(
            [before_midnight, at_midnight],
            day=date(2026, 11, 26),
            timezone=ICT,
        )
        next_local_day = build_daily_briefing(
            [before_midnight, at_midnight],
            day=date(2026, 11, 27),
            timezone=ICT,
        )

        self.assertEqual([entry.title for entry in previous_local_day.entries], ["Before midnight"])
        self.assertEqual([entry.title for entry in next_local_day.entries], ["At midnight"])
    def test_empty_daily_briefing_has_no_invented_entries(self) -> None:
        briefing = build_daily_briefing(
            [],
            day=date(2026, 11, 26),
            timezone=ICT,
        )

        self.assertEqual(briefing.entries, ())
        self.assertEqual(briefing.day, date(2026, 11, 26))


class RSSAtomPipelineTests(unittest.TestCase):
    def test_rss_and_atom_flow_through_feed_watchlist_and_daily_briefing(self) -> None:
        rss_adapter = RSSAtomAdapter("rss", "RSS Source")
        atom_adapter = RSSAtomAdapter("github", "GitHub Radar")
        rss_xml = (
            '<rss version="2.0"><channel>'
            "<item><title>Straße AI report</title>"
            "<link>https://news.example/story?source=rss</link>"
            "<pubDate>Thu, 26 Nov 2026 00:30:00 +0000</pubDate>"
            "</item></channel></rss>"
        )
        atom_xml = (
            f'<feed xmlns="{ATOM_NAMESPACE}">'
            "<entry><title>Duplicate from GitHub</title>"
            '<link rel="alternate" href="https://NEWS.EXAMPLE:443/story?source=rss#top" />'
            "<published>2026-11-26T01:00:00+01:00</published>"
            "</entry>"
            "<entry><title>AI helper</title>"
            '<link rel="alternate" href="https://github.example/project" />'
            "<published>2026-11-25T20:00:00Z</published>"
            "</entry></feed>"
        )

        rss_items = tuple(rss_adapter.parse(rss_xml, collected_at=COLLECTED_AT))
        atom_items = tuple(atom_adapter.parse(atom_xml, collected_at=COLLECTED_AT))
        feed = build_feed([*rss_items, *atom_items])
        watched = filter_by_keywords(feed.items, ["STRASSE"])
        briefing = build_daily_briefing(
            feed.items,
            day=date(2026, 11, 26),
            timezone=ICT,
        )

        self.assertEqual(feed.duplicates_removed, 1)
        self.assertEqual([item.title for item in feed.items], [rss_items[0].title, atom_items[1].title])
        self.assertEqual(len(watched), 1)
        self.assertEqual(watched[0].source_id, "rss")
        self.assertEqual(len(briefing.entries), 2)
        report = next(entry for entry in briefing.entries if entry.title == "Straße AI report")
        self.assertEqual(report.original_url, "https://news.example/story?source=rss")
        self.assertEqual(report.source_name, "RSS Source")
        self.assertIsNone(report.source_summary)


if __name__ == "__main__":
    unittest.main()
