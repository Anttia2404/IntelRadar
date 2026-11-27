"""Contract tests for the injected PostgreSQL repository (no PostgreSQL used)."""

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intel_radar.models import NewsItem
from intel_radar.postgres_store import PostgresNewsRepository


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rowcount = 0
        self.result = []
        self.closed = False

    def executemany(self, operation, rows):
        self.connection.operations.append((operation, list(rows)))
        for row in rows:
            if self.connection.fail_after_one and self.rowcount == 1:
                raise RuntimeError("simulated write failure")
            key = row[1]
            if key not in self.connection.records:
                self.connection.records[key] = row
                self.rowcount += 1

    def execute(self, operation, parameters=()):
        self.connection.operations.append((operation, parameters))
        self.result = list(self.connection.read_rows)

    def fetchall(self):
        return self.result

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self):
        self.records = {}
        self.snapshot = None
        self.operations = []
        self.read_rows = []
        self.fail_after_one = False
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        self.snapshot = dict(self.records)
        return FakeCursor(self)

    def commit(self):
        self.commits += 1
        self.snapshot = None

    def rollback(self):
        self.rollbacks += 1
        self.records = self.snapshot or {}
        self.snapshot = None


class PostgresRepositoryContractTests(unittest.TestCase):
    def setUp(self):
        self.connection = FakeConnection()
        self.repository = PostgresNewsRepository(self.connection)

    def item(self, url, title="Example", source="fixture", published=True):
        return NewsItem(
            title=title,
            original_url=url,
            source_id=source,
            source_name="Fixture source",
            collected_at=datetime(2026, 11, 26, 17, tzinfo=timezone.utc),
            published_at=datetime(2026, 11, 26, 16, tzinfo=timezone.utc) if published else None,
            source_summary="Source text",
        )

    def test_writes_one_source_batch_with_parameterized_idempotent_insert(self):
        count = self.repository.save_source_batch("fixture", (
            self.item("https://example.test/a#one"),
            self.item("https://EXAMPLE.test:443/a#two", title="duplicate"),
            self.item("https://example.test/b", published=False),
        ))
        self.assertEqual(count, 2)
        sql, rows = self.connection.operations[0]
        self.assertIn("VALUES (%s, %s, %s, %s, %s, %s, %s)", sql)
        self.assertIn("ON CONFLICT (canonical_url) DO NOTHING", sql)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][2], "https://example.test/a#one")
        self.assertEqual(rows[0][1], "https://example.test/a")
        self.assertEqual(self.connection.commits, 1)
        self.assertEqual(self.connection.rollbacks, 0)

    def test_rejects_mixed_source_before_opening_transaction(self):
        with self.assertRaises(ValueError):
            self.repository.save_source_batch("fixture", (self.item("https://example.test/a", source="other"),))
        self.assertEqual(self.connection.operations, [])

    def test_write_failure_rolls_back_entire_source_batch(self):
        self.connection.records["https://old.test/"] = ("old-record",)
        self.connection.fail_after_one = True
        with self.assertRaisesRegex(RuntimeError, "simulated"):
            self.repository.save_source_batch("fixture", (
                self.item("https://example.test/a"), self.item("https://example.test/b"),
                self.item("https://example.test/c"),
            ))
        self.assertEqual(set(self.connection.records), {"https://old.test/"})
        self.assertEqual(self.connection.rollbacks, 1)
        self.assertEqual(self.connection.commits, 0)

    def test_reads_joined_source_rows_and_keeps_timezone(self):
        collected = datetime(2026, 11, 26, 17, tzinfo=timezone.utc)
        published = datetime(2026, 11, 26, 16, tzinfo=timezone.utc)
        self.connection.read_rows = [("Title", "https://example.test/a", "fixture", "Fixture", collected, published, "text")]
        items = self.repository.list_items(limit=12)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_name, "Fixture")
        self.assertEqual(items[0].published_at, published)
        sql, params = self.connection.operations[0]
        self.assertIn("JOIN sources AS s", sql)
        self.assertIn("LIMIT %s", sql)
        self.assertEqual(params, (12,))

    def test_rejects_unbounded_limit(self):
        with self.assertRaises(ValueError):
            self.repository.list_items(limit=0)
        self.assertEqual(self.connection.operations, [])

    def test_write_rejects_autocommit_connection(self):
        connection = FakeConnection()
        connection.autocommit = True
        with self.assertRaisesRegex(ValueError, "autocommit=False"):
            PostgresNewsRepository(connection).save_source_batch("fixture", (self.item("https://example.test/a"),))
        self.assertEqual(connection.operations, [])


if __name__ == "__main__":
    unittest.main()
