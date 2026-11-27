"""Offline tests for normalized source records and adapter contracts."""

import unittest
from datetime import datetime, timedelta, timezone

from intel_radar.models import NewsItem
from intel_radar.sources.contracts import SourceAdapter


COLLECTED_AT = datetime(2026, 11, 26, 9, 30, tzinfo=timezone(timedelta(hours=7)))


class FakeAdapter:
    source_id = "fixture-source"

    def parse(self, payload: object, *, collected_at: datetime):
        if payload != "fixture":
            raise ValueError("unexpected fixture")
        return (
            NewsItem(
                title="Fixture article",
                original_url="https://example.test/article",
                source_id=self.source_id,
                source_name="Fixture Source",
                collected_at=collected_at,
                published_at=datetime(
                    2026, 11, 26, 8, 0, tzinfo=timezone.utc
                ),
                source_summary="Summary supplied by the fixture source.",
            ),
        )


class NewsItemTests(unittest.TestCase):
    def test_initializes_valid_source_record_and_preserves_timezones(self) -> None:
        published_at = datetime(
            2026, 11, 26, 8, 0, tzinfo=timezone(timedelta(hours=2))
        )
        item = NewsItem(
            title="Example",
            original_url="https://example.test/story",
            source_id="example",
            source_name="Example Source",
            collected_at=COLLECTED_AT,
            published_at=published_at,
        )

        self.assertEqual(item.title, "Example")
        self.assertEqual(item.original_url, "https://example.test/story")
        self.assertEqual(item.source_name, "Example Source")
        self.assertEqual(item.collected_at.utcoffset(), timedelta(hours=7))
        self.assertEqual(item.published_at, published_at)
        self.assertIsNone(item.source_summary)

    def test_rejects_missing_or_invalid_required_data(self) -> None:
        required = {
            "title": "Example",
            "original_url": "https://example.test/story",
            "source_id": "example",
            "source_name": "Example Source",
            "collected_at": COLLECTED_AT,
        }
        for field_name, value in (
            ("title", ""),
            ("original_url", "not-a-url"),
            ("source_id", " "),
            ("source_name", ""),
        ):
            with self.subTest(field=field_name):
                values = dict(required)
                values[field_name] = value
                with self.assertRaises(ValueError):
                    NewsItem(**values)

        with self.assertRaises(TypeError):
            NewsItem(
                title="Example",
                original_url="https://example.test/story",
                source_id="example",
                source_name="Example Source",
            )

    def test_requires_explicit_timezone_for_collected_and_published_times(self) -> None:
        required = {
            "title": "Example",
            "original_url": "https://example.test/story",
            "source_id": "example",
            "source_name": "Example Source",
        }
        with self.assertRaises(ValueError):
            NewsItem(**required, collected_at=datetime(2026, 11, 26, 9, 30))
        with self.assertRaises(ValueError):
            NewsItem(
                **required,
                collected_at=COLLECTED_AT,
                published_at=datetime(2026, 11, 26, 8, 0),
            )


class SourceAdapterTests(unittest.TestCase):
    def test_fake_adapter_satisfies_contract_and_parses_fixture_offline(self) -> None:
        adapter = FakeAdapter()

        self.assertIsInstance(adapter, SourceAdapter)
        items = tuple(adapter.parse("fixture", collected_at=COLLECTED_AT))

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_id, "fixture-source")
        self.assertEqual(items[0].collected_at, COLLECTED_AT)


if __name__ == "__main__":
    unittest.main()
