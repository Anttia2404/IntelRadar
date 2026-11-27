import unittest
from datetime import datetime, timedelta, timezone

from intel_radar.api_projection import (
    normalize_watchlist_keywords,
    project_briefing,
    project_feed,
    project_watchlist,
)
from intel_radar.models import NewsItem


class APIProjectionTests(unittest.TestCase):
    def setUp(self):
        self.stamp = datetime(2026, 11, 26, 12, 0, tzinfo=timezone(timedelta(hours=7)))
        self.item = NewsItem(
            title="Straße AI Radar", original_url="https://example.test/item",
            source_id="fixture", source_name="Fixture", collected_at=self.stamp,
            published_at=None, source_summary="Source-provided excerpt",
        )

    def test_feed_projects_only_source_fields_and_canonical_key(self):
        result = project_feed((self.item,))
        self.assertEqual(result["items"][0]["title"], self.item.title)
        self.assertEqual(result["items"][0]["source_summary"], self.item.source_summary)
        self.assertEqual(result["items"][0]["original_url"], self.item.original_url)
        self.assertTrue(result["items"][0]["canonical_url"].startswith("https://"))
        self.assertNotIn("analysis", result["items"][0])

    def test_watchlist_uses_shared_unicode_casefold_and_any_keyword_match(self):
        result = project_watchlist((self.item,), [" STRASSE ", "security"])
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["keywords"], ["STRASSE", "security"])
        self.assertIn("khớp bất kỳ từ khóa nào", result["match_rule"])

    def test_briefing_uses_existing_date_and_timezone_logic(self):
        result = project_briefing((self.item,), day=self.stamp.date(), timezone=self.stamp.tzinfo)
        self.assertEqual(len(result["entries"]), 1)
        self.assertEqual(result["entries"][0]["original_url"], self.item.original_url)
        self.assertEqual(result["timezone"], "UTC+07:00")

    def test_keyword_normalization_deduplicates_and_enforces_limits(self):
        self.assertEqual(normalize_watchlist_keywords(["ＡＩ", "AI", "ai"]), ("AI",))
        with self.assertRaisesRegex(ValueError, "20"):
            normalize_watchlist_keywords([f"k{i}" for i in range(21)])
        with self.assertRaisesRegex(ValueError, "80"):
            normalize_watchlist_keywords(["x" * 81])
        with self.assertRaisesRegex(ValueError, "control"):
            normalize_watchlist_keywords(["line\nbreak"])


if __name__ == "__main__":
    unittest.main()
