import sqlite3
import stat
import unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from intel_radar.models import NewsItem
from intel_radar import store as store_module
from intel_radar.store import SQLiteNewsStore, open_existing_project_store, open_project_store


class SQLiteNewsStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteNewsStore.in_memory()

    def tearDown(self):
        self.store.close()

    @staticmethod
    def item(url="https://example.test/story", *, title="Source title", source="feed"):
        return NewsItem(
            title=title,
            original_url=url,
            source_id=source,
            source_name="Source name",
            collected_at=datetime(2026, 11, 26, 12, 0, tzinfo=timezone(timedelta(hours=7))),
            published_at=datetime(2026, 11, 26, 4, 0, tzinfo=timezone.utc),
            source_summary="Source summary",
        )

    def test_idempotent_dedup_and_first_source_record_wins(self):
        first = self.item("https://example.test/story#one", title="First title")
        duplicate = self.item("https://example.test/story#two", title="Later title", source="other")
        self.assertEqual(self.store.save_items((first, duplicate)), 1)
        self.assertEqual(self.store.save_items((first,)), 0)
        saved = self.store.list_items()
        self.assertEqual(self.store.count(), 1)
        self.assertEqual(saved[0].title, "First title")
        self.assertEqual(saved[0].source_id, "feed")
        self.assertEqual(saved[0].collected_at.utcoffset(), timedelta(hours=7))
        self.assertEqual(saved[0].published_at.utcoffset(), timedelta(0))

    def test_parameterized_values_and_source_fields_round_trip(self):
        item = self.item(title="title'); DROP TABLE news_items; --")
        self.assertEqual(self.store.save_items((item,)), 1)
        self.assertEqual(self.store.list_items()[0].title, item.title)
        self.assertEqual(self.store.count(), 1)

    def test_invalid_import_keeps_previously_saved_record(self):
        good = self.item(title="Known good")
        self.store.save_items((good,))
        invalid_url = self.item("https://user:secret@example.test/private", title="Invalid")
        with self.assertRaises(ValueError):
            self.store.save_items((self.item("https://example.test/new"), invalid_url))
        self.assertEqual(self.store.count(), 1)
        self.assertEqual(self.store.list_items()[0].title, "Known good")

    def test_rejects_non_news_items(self):
        with self.assertRaises(TypeError):
            self.store.save_items((object(),))
        self.assertEqual(self.store.count(), 0)

    def test_memory_connection_has_no_database_path(self):
        database_list = self.store._connection.execute("PRAGMA database_list").fetchone()
        self.assertEqual(database_list[2], "")
        tables = {
            row[0]
            for row in self.store._connection.execute(
                "SELECT name FROM sqlite_master WHERE type = ?", ("table",)
            )
        }
        self.assertEqual(tables, {"store_meta", "news_items"})

    def test_project_store_reopens_read_only_and_missing_read_does_not_create(self):
        # Shared in-memory SQLite models separate writer/read-only opens without disk IO.
        anchor = sqlite3.connect("file:store-reopen-test?mode=memory&cache=shared", uri=True)
        try:
            writer = SQLiteNewsStore(sqlite3.connect(
                "file:store-reopen-test?mode=memory&cache=shared", uri=True
            ))
            writer.save_items((self.item(title="Isolated synthetic record"),))
            writer.close()
            reader = SQLiteNewsStore(sqlite3.connect(
                "file:store-reopen-test?mode=memory&cache=shared", uri=True
            ), read_only=True)
            self.assertEqual(reader.count(), 1)
            with self.assertRaises(sqlite3.OperationalError):
                reader.save_items((self.item("https://example.test/blocked"),))
            reader.close()
            reopened = SQLiteNewsStore(sqlite3.connect(
                "file:store-reopen-test?mode=memory&cache=shared", uri=True
            ), read_only=True)
            self.assertEqual(reopened.count(), 1)
            reopened.close()
        finally:
            anchor.close()
        with patch.object(store_module, "_project_database_path", return_value=None):
            with patch.object(store_module.sqlite3, "connect") as connect:
                self.assertIsNone(open_existing_project_store())
                connect.assert_not_called()

    def test_unknown_database_is_not_initialized_or_changed(self):
        target = store_module.PROJECT_ROOT / "services/api/runtime/intel-radar.sqlite3"
        with patch.object(store_module, "_project_database_path", return_value=(target, False)):
            check = Mock()
            check.execute.side_effect = sqlite3.DatabaseError("unrecognized database")
            with patch.object(store_module.sqlite3, "connect", return_value=check) as connect:
                with self.assertRaises(ValueError):
                    open_project_store()
            self.assertEqual(connect.call_count, 1)
            self.assertIn("mode=ro", connect.call_args.args[0])
            check.close.assert_called_once()

    def test_project_store_rejects_a_hard_link_to_the_database(self):
        ordinary = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_nlink=1, st_file_attributes=0)
        hard_link = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_nlink=2, st_file_attributes=0)
        self.assertTrue(store_module._is_safe_regular_file(ordinary))
        self.assertFalse(store_module._is_safe_regular_file(hard_link))


if __name__ == "__main__":
    unittest.main()
