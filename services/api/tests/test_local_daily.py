"""Offline end-to-end checks for the manual daily refresh path."""

import json
import shutil
import socket
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from intel_radar.cli import PROJECT_ROOT
from intel_radar.local_daily import create_local_daily_app
from run_local_app import _require_free_port
from intel_radar.sources.public_fetch import PUBLIC_SOURCES
from intel_radar.store import _daily_database_target


RSS = b'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Offline fixture</title><item>
<title>Shared test item</title><link>https://example.test/shared</link>
<pubDate>Fri, 27 Nov 2026 03:00:00 +0000</pubDate><description>Watchlist fixture</description>
</item></channel></rss>'''
RELEASES = json.dumps([{
    "tag_name": "v1.0.0", "name": "FastAPI test release", "draft": False,
    "prerelease": False, "published_at": "2026-11-27T03:00:00Z",
    "body": "Offline release fixture", "html_url": "https://example.invalid/ignored",
}]).encode()


class FakeResponse:
    def __init__(self, status, payload=b""):
        self.status = status
        self.headers = {"Content-Length": str(len(payload))}
        self.payload = payload
        self.offset = 0
        self.closed = False

    def read(self, amount=-1):
        if self.offset >= len(self.payload):
            return b""
        end = len(self.payload) if amount < 0 else self.offset + amount
        chunk = self.payload[self.offset:end]
        self.offset = end
        return chunk

    def close(self):
        self.closed = True


class FakeTransport:
    def __init__(self, *, failing=()):
        self.failing = set(failing)
        self.calls = []

    def open(self, request, *, timeout):
        self.calls.append((request.method, request.full_url, timeout, dict(request.header_items())))
        if request.full_url in self.failing:
            return FakeResponse(503)
        if request.full_url == PUBLIC_SOURCES["python-blog"].url:
            return FakeResponse(200, RSS)
        if request.full_url == PUBLIC_SOURCES["github-blog-changelog"].url:
            return FakeResponse(200, RSS)
        if request.full_url == PUBLIC_SOURCES["fastapi-releases"].url:
            return FakeResponse(200, RELEASES)
        raise AssertionError("transport received a URL outside the fixed allowlist")


class LocalDailyRefreshTests(unittest.TestCase):
    def setUp(self):
        self.created_root = False
        self.daily_root = PROJECT_ROOT / ".local-intel-radar"
        if not self.daily_root.exists():
            self.daily_root.mkdir()
            self.created_root = True
        self.test_dir = Path(tempfile.mkdtemp(prefix="test-", dir=self.daily_root))
        self.database_path = Path(".local-intel-radar") / self.test_dir.name / "intel-radar-daily.sqlite3"
        self.origin = "http://127.0.0.1:3000"
        self.host = "127.0.0.1:8000"

    def tearDown(self):
        shutil.rmtree(self.test_dir)
        if self.created_root:
            try:
                self.daily_root.rmdir()
            except OSError:
                pass

    def headers(self):
        return {"Host": self.host, "Origin": self.origin}

    def app(self, transport=None, lock=None):
        return create_local_daily_app(
            database_path=self.database_path,
            allowed_web_origin=self.origin,
            expected_host=self.host,
            transport_factory=lambda: transport,
            refresh_lock=lock,
        )

    def test_read_paths_do_not_create_store_and_refresh_persists_across_app_restart(self):
        transport = FakeTransport()
        app = self.app(transport)
        database = PROJECT_ROOT / self.database_path
        self.assertFalse(database.exists())
        with TestClient(app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/api/v1/feed").json()["items"], [])
            self.assertFalse(database.exists())
            response = client.post("/api/v1/refresh", headers=self.headers())
            self.assertEqual(response.status_code, 200, response.text)
            report = response.json()
            self.assertEqual([result[1] for result in transport.calls],
                             [source.url for source in PUBLIC_SOURCES.values()])
            self.assertTrue(all(result[0] == "GET" for result in transport.calls))
            self.assertTrue(all(result[2] <= 5 for result in transport.calls))
            self.assertEqual([source["http_status"] for source in report["sources"]], [200, 200, 200])
            self.assertEqual([source["parsed"] for source in report["sources"]], [1, 1, 1])
            self.assertEqual([source["inserted"] for source in report["sources"]], [1, 0, 1])
            feed = client.get("/api/v1/feed").json()["items"]
            self.assertEqual(len(feed), 2)
            self.assertEqual({item["source_id"] for item in feed}, {"python-blog", "fastapi-releases"})
            matches = client.get("/api/v1/watchlist?keyword=shared").json()["items"]
            self.assertEqual(len(matches), 1)
            brief = client.get("/api/v1/briefing?day=2026-11-27&timezone=%2B07%3A00").json()
            self.assertEqual(len(brief["entries"]), 2)
        # A newly constructed app/store reader models stopping and restarting the app.
        restarted = self.app(FakeTransport())
        with TestClient(restarted) as client:
            self.assertEqual(len(client.get("/api/v1/feed").json()["items"]), 2)

    def test_partial_source_failure_keeps_last_good_rows_and_reports_status(self):
        initial = FakeTransport()
        with TestClient(self.app(initial)) as client:
            self.assertEqual(client.post("/api/v1/refresh", headers=self.headers()).status_code, 200)
        failed_url = PUBLIC_SOURCES["github-blog-changelog"].url
        partial = FakeTransport(failing={failed_url})
        with TestClient(self.app(partial)) as client:
            response = client.post("/api/v1/refresh", headers=self.headers())
            self.assertEqual(response.status_code, 200)
            sources = {item["source_id"]: item for item in response.json()["sources"]}
            self.assertEqual(sources["github-blog-changelog"]["state"], "failed")
            self.assertEqual(sources["github-blog-changelog"]["http_status"], 503)
            self.assertEqual(sources["github-blog-changelog"]["inserted"], 0)
            self.assertEqual(len(client.get("/api/v1/feed").json()["items"]), 2)

    def test_refresh_rejects_wrong_origin_host_body_get_and_parallel_call(self):
        transport = FakeTransport()
        app = self.app(transport)
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/v1/refresh").status_code, 403)
            self.assertEqual(client.post("/api/v1/refresh", headers={"Host": self.host, "Origin": "http://evil.test"}).status_code, 403)
            self.assertEqual(client.post("/api/v1/refresh", headers={"Host": "localhost:8000", "Origin": self.origin}).status_code, 403)
            self.assertEqual(client.post("/api/v1/refresh", headers=self.headers(), content=b"{}").status_code, 400)
            self.assertEqual(client.get("/api/v1/refresh").status_code, 405)
            self.assertEqual(transport.calls, [])
        locked = threading.Lock()
        locked.acquire()
        try:
            with TestClient(self.app(transport, locked)) as client:
                self.assertEqual(client.post("/api/v1/refresh", headers=self.headers()).status_code, 409)
            self.assertEqual(transport.calls, [])
        finally:
            locked.release()

    def test_daily_path_rejects_traversal_and_does_not_select_legacy_store(self):
        with self.assertRaises(ValueError):
            _daily_database_target(".local-intel-radar/../services/api/runtime/intel-radar.sqlite3", create=False)
        self.assertEqual(self.database_path.parts[0], ".local-intel-radar")
        self.assertNotEqual(self.database_path, Path("services/api/runtime/intel-radar.sqlite3"))

    def test_launcher_refuses_an_occupied_port_without_replacing_its_owner(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            with self.assertRaisesRegex(RuntimeError, "already in use"):
                _require_free_port("127.0.0.1", port)
            self.assertTrue(listener.fileno() >= 0)


if __name__ == "__main__":
    unittest.main()
