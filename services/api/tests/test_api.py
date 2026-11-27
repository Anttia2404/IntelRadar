import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from intel_radar import api as api_module
from intel_radar.api import create_app
from intel_radar.models import NewsItem


COLLECTED = datetime(2026, 11, 26, 12, 0, tzinfo=timezone(timedelta(hours=7)))
ITEMS = (
    NewsItem(
        title="Café Radar update", original_url="https://example.test/cafe?x=1",
        source_id="fixture-a", source_name="Fixture A", collected_at=COLLECTED,
        published_at=datetime(2026, 11, 26, 4, 0, tzinfo=timezone.utc),
        source_summary="AI source summary",
    ),
    NewsItem(
        title="Security bulletin", original_url="https://example.test/security",
        source_id="fixture-b", source_name="Fixture B", collected_at=COLLECTED,
        source_summary="Patch details",
    ),
)


class FastAPIReadOnlyTests(unittest.TestCase):
    def test_app_factory_and_health_do_not_touch_database(self):
        with patch.object(api_module, "open_existing_project_store",
                          side_effect=AssertionError("health must not open SQLite")) as open_store:
            app = create_app()
            with TestClient(app) as client:
                response = client.get("/health")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "ok"})
            open_store.assert_not_called()

    def test_feed_watchlist_and_briefing_are_read_only_views_over_injected_items(self):
        provider_calls = []
        app = create_app(items_provider=lambda: provider_calls.append(True) or ITEMS)
        with TestClient(app) as client:
            feed = client.get("/api/v1/feed")
            watched = client.get("/api/v1/watchlist", params=[
                ("keyword", "CAFE\u0301"), ("keyword", "security")
            ])
            briefing = client.get("/api/v1/briefing", params={
                "day": "2026-11-26", "timezone": "+07:00"
            })
            unsupported_write = client.post("/api/v1/feed", json={"title": "ignored"})
        self.assertEqual(feed.status_code, 200)
        self.assertEqual([item["title"] for item in feed.json()["items"]],
                         ["Security bulletin", "Café Radar update"])
        self.assertEqual(watched.status_code, 200)
        self.assertEqual(len(watched.json()["items"]), 2)
        self.assertEqual(watched.json()["keywords"], ["CAFÉ", "security"])
        self.assertEqual(briefing.status_code, 200)
        self.assertEqual(briefing.json()["day"], "2026-11-26")
        self.assertEqual(len(briefing.json()["entries"]), 2)
        self.assertEqual(unsupported_write.status_code, 405)
        self.assertEqual(len(provider_calls), 3)

    def test_invalid_watchlist_and_timezone_return_validation_error_without_store_access(self):
        with patch.object(api_module, "open_existing_project_store",
                          side_effect=AssertionError("invalid query must fail before DB read")) as open_store:
            with TestClient(create_app()) as client:
                missing = client.get("/api/v1/watchlist")
                oversized = client.get("/api/v1/watchlist", params={"keyword": "x" * 81})
                control = client.get("/api/v1/watchlist", params={"keyword": "line\nbreak"})
                bad_zone = client.get("/api/v1/briefing", params={"timezone": "Invalid/Zone"})
            self.assertEqual([missing.status_code, oversized.status_code,
                              control.status_code, bad_zone.status_code], [422] * 4)
            open_store.assert_not_called()

    def test_missing_or_invalid_store_does_not_create_database(self):
        with patch.object(api_module, "open_existing_project_store", return_value=None) as open_store:
            with TestClient(create_app()) as client:
                response = client.get("/api/v1/feed")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["items"], [])
            open_store.assert_called_once()
        with patch.object(api_module, "open_existing_project_store",
                          side_effect=ValueError("unrecognized local store")):
            with TestClient(create_app()) as client:
                response = client.get("/api/v1/feed")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["detail"], "Saved store unavailable")


if __name__ == "__main__":
    unittest.main()
