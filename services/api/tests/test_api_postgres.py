"""FastAPI PostgreSQL selection/lifecycle tests using only a fake connection."""

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from intel_radar import api as api_module
from intel_radar.api import create_app


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.closed = False

    def execute(self, query, params=()):
        self.connection.queries.append((query, params))
        if self.connection.fail_query:
            raise RuntimeError("secret DSN should never appear in response")

    def fetchall(self):
        return [("AI release", "https://example.test/release", "source-1", "Example",
                 datetime(2026, 11, 26, 17, tzinfo=timezone.utc),
                 datetime(2026, 11, 26, 16, tzinfo=timezone.utc), "AI source excerpt")]

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, *, fail_query=False):
        self.fail_query = fail_query
        self.queries = []
        self.cursors = []
        self.closed = False

    def cursor(self):
        cursor = FakeCursor(self)
        self.cursors.append(cursor)
        return cursor

    def commit(self):
        raise AssertionError("read-only request must not commit")

    def rollback(self):
        raise AssertionError("read-only request must not rollback")

    def close(self):
        self.closed = True


class FastAPIPostgresReadTests(unittest.TestCase):
    def test_postgres_factory_is_lazy_and_health_does_not_connect(self):
        connections = []

        def factory():
            connection = FakeConnection()
            connections.append(connection)
            return connection

        app = create_app(backend="postgres", postgres_connection_factory=factory)
        with TestClient(app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
        self.assertEqual(connections, [])

    def test_feed_watchlist_and_briefing_each_close_their_connection(self):
        connections = []

        def factory():
            connection = FakeConnection()
            connections.append(connection)
            return connection

        app = create_app(backend="postgres", postgres_connection_factory=factory)
        with TestClient(app) as client:
            feed = client.get("/api/v1/feed")
            watchlist = client.get("/api/v1/watchlist", params={"keyword": "ai"})
            briefing = client.get("/api/v1/briefing", params={
                "day": "2026-11-26", "timezone": "+07:00"
            })
        self.assertEqual([feed.status_code, watchlist.status_code, briefing.status_code], [200, 200, 200])
        self.assertEqual(len(feed.json()["items"]), 1)
        self.assertEqual(len(watchlist.json()["items"]), 1)
        self.assertEqual(len(briefing.json()["entries"]), 1)
        self.assertEqual(len(connections), 3)
        self.assertTrue(all(connection.closed for connection in connections))
        self.assertTrue(all(connection.cursors[0].closed for connection in connections))

    def test_connection_or_query_error_is_generic_503_without_sqlite_fallback(self):
        connection = FakeConnection(fail_query=True)
        with patch.object(api_module, "open_existing_project_store",
                          side_effect=AssertionError("must not fall back to SQLite")) as open_sqlite:
            app = create_app(backend="postgres", postgres_connection_factory=lambda: connection)
            with TestClient(app) as client:
                response = client.get("/api/v1/feed")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "Saved store unavailable"})
        self.assertNotIn("secret", response.text)
        self.assertTrue(connection.closed)
        open_sqlite.assert_not_called()

    def test_connection_factory_failure_is_generic_503(self):
        app = create_app(
            backend="postgres",
            postgres_connection_factory=lambda: (_ for _ in ()).throw(RuntimeError("secret DSN")),
        )
        with TestClient(app) as client:
            response = client.get("/api/v1/feed")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret DSN", response.text)

    def test_backend_selection_requires_unambiguous_configuration(self):
        with self.assertRaises(ValueError):
            create_app(backend="postgres")
        with self.assertRaises(ValueError):
            create_app(items_provider=lambda: (), backend="postgres",
                       postgres_connection_factory=lambda: FakeConnection())


if __name__ == "__main__":
    unittest.main()
