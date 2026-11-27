import http.client
import io
import json
import sqlite3
import threading
import unittest
from datetime import datetime, timezone
from contextlib import redirect_stdout
from email.message import Message
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from intel_radar import local_ui
from intel_radar.public_update_cli import main
from intel_radar.store import SQLiteNewsStore
from intel_radar.sources.public_fetch import PUBLIC_SOURCES
from intel_radar.sources.public_update import update_public_sources


COLLECTED_AT = datetime(2026, 11, 26, 9, 0, tzinfo=timezone.utc)
RSS = (b'<rss version="2.0"><channel><item><title>Public source item</title>'
       b'<link>https://example.test/public-item</link>'
       b'<pubDate>Thu, 26 Nov 2026 02:00:00 +0000</pubDate>'
       b'<description>Original source summary</description></item></channel></rss>')
EMPTY_RSS = b'<rss version="2.0"><channel><title>Empty</title></channel></rss>'
RELEASES = (b'[{"tag_name":"v1.2","name":"FastAPI 1.2","draft":false,'
            b'"prerelease":false,"published_at":"2026-11-26T02:00:00Z",'
            b'"body":"Source release notes","html_url":"https://attacker.invalid/release"}]')


class FakeResponse:
    def __init__(self, body=b"", *, status=200, headers=None):
        self.status = status
        self.headers = Message()
        for name, value in (headers or {}).items():
            self.headers[name] = value
        self.body = body
        self.position = 0
        self.closed = False

    def read(self, amount=-1):
        if amount < 0:
            amount = len(self.body) - self.position
        start = self.position
        self.position = min(len(self.body), self.position + amount)
        return self.body[start:self.position]

    def close(self):
        self.closed = True


class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def open(self, request, *, timeout):
        self.urls.append(request.full_url)
        if not self.responses:
            raise AssertionError("unexpected extra request")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


class PublicUpdateTests(unittest.TestCase):
    def setUp(self):
        self.uri = f"file:public-update-{id(self)}?mode=memory&cache=shared"
        self.anchor = sqlite3.connect(self.uri, uri=True, check_same_thread=False)
        self.store = SQLiteNewsStore(self.anchor)
        self.factory_calls = 0

    def tearDown(self):
        self.anchor.close()

    def store_factory(self):
        self.factory_calls += 1
        return SQLiteNewsStore(sqlite3.connect(
            self.uri, uri=True, timeout=5, check_same_thread=False
        ))

    def test_partial_refresh_saves_successful_sources_and_saved_feed_reads_same_store(self):
        transport = FakeTransport(
            FakeResponse(RSS),
            FakeResponse(status=429, headers={"Retry-After": "31"}),
            FakeResponse(RELEASES),
        )
        with redirect_stdout(io.StringIO()):
            code = main(
                ["--collected-at", "2026-11-26T09:00:00Z", "--source", "python-blog",
                 "--source", "github-blog-changelog", "--source", "fastapi-releases"],
                transport=transport,
                store_factory=self.store_factory,
            )
        self.assertEqual(code, 1)
        self.assertEqual(transport.urls, [source.url for source in PUBLIC_SOURCES.values()])
        self.assertEqual(self.store.count(), 2)
        self.assertEqual(self.factory_calls, 2)

        # Exercise the real Saved Feed HTTP read path against the same isolated store.
        server = ThreadingHTTPServer(("127.0.0.1", 0), local_ui.IntelRadarUIHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def open_reader():
            return SQLiteNewsStore(sqlite3.connect(
                self.uri, uri=True, timeout=5, check_same_thread=False
            ), read_only=True)
        try:
            with patch.object(local_ui, "open_existing_project_store", open_reader):
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                connection.request("GET", "/api/saved", headers={"Host": f"127.0.0.1:{server.server_port}"})
                response = connection.getresponse()
                saved = json.loads(response.read())
                connection.close()
            self.assertEqual(response.status, 200)
            self.assertEqual(len(saved["items"]), 2)
            self.assertEqual({item["source_id"] for item in saved["items"]},
                             {"python-blog", "fastapi-releases"})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

        rerun = FakeTransport(FakeResponse(RSS), FakeResponse(RELEASES))
        results = update_public_sources(
            ["python-blog", "fastapi-releases"], collected_at=COLLECTED_AT,
            transport=rerun, store_factory=self.store_factory,
        )
        self.assertEqual([result.saved_count for result in results], [0, 0])
        self.assertEqual(self.store.count(), 2)

    def test_all_failures_and_rate_limit_leave_existing_records_and_do_not_open_store(self):
        seed = SQLiteNewsStore.in_memory()
        try:
            from tests.test_store import SQLiteNewsStoreTests
            seed.save_items((SQLiteNewsStoreTests.item("https://example.test/keep", source="python-blog"),))
            existing = seed.list_items()[0]
        finally:
            seed.close()
        self.store.save_items((existing,))
        self.factory_calls = 0
        transport = FakeTransport(
            FakeResponse(status=429, headers={"Retry-After": "9"}),
            FakeResponse(b"<rss><channel>broken"),
            FakeResponse(status=403, headers={"X-RateLimit-Remaining": "0"}),
        )
        results = update_public_sources(
            tuple(PUBLIC_SOURCES), collected_at=COLLECTED_AT,
            transport=transport, store_factory=self.store_factory,
        )
        self.assertEqual([result.state for result in results], ["failed"] * 3)
        self.assertIn("429", results[0].message)
        self.assertIn("parse", results[1].message)
        self.assertIn("rate limited", results[2].message)
        self.assertEqual(self.factory_calls, 0)
        self.assertEqual(self.store.count(), 1)
        self.assertEqual(self.store.list_items()[0].original_url, existing.original_url)

    def test_empty_feed_invalid_ids_and_duplicates_never_write_or_fetch_arbitrary_urls(self):
        self.factory_calls = 0
        empty = update_public_sources(
            ["python-blog"], collected_at=COLLECTED_AT,
            transport=FakeTransport(FakeResponse(EMPTY_RSS)), store_factory=self.store_factory,
        )
        self.assertEqual(empty[0].state, "empty")
        self.assertEqual(self.factory_calls, 0)
        for ids in ([], ["python-blog", "python-blog"], ["https://arbitrary.invalid/rss"]):
            transport = FakeTransport()
            with self.assertRaises(ValueError):
                update_public_sources(ids, collected_at=COLLECTED_AT,
                                      transport=transport, store_factory=self.store_factory)
            self.assertEqual(transport.urls, [])
        self.assertEqual(self.factory_calls, 0)

    def test_cli_all_failed_returns_two_and_emits_source_statuses(self):
        output = io.StringIO()
        transport = FakeTransport(
            FakeResponse(status=429), FakeResponse(status=503), FakeResponse(status=403)
        )
        with redirect_stdout(output):
            code = main(["--collected-at", "2026-11-26T09:00:00Z"],
                        transport=transport, store_factory=self.store_factory)
        report = json.loads(output.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual([row["status"] for row in report["results"]], ["failed"] * 3)
        self.assertEqual(report["saved_total"], 0)
        self.assertEqual(self.factory_calls, 0)

    def test_cli_defaults_collection_time_to_current_timezone_aware_timestamp(self):
        transport = FakeTransport(FakeResponse(RSS))
        with redirect_stdout(io.StringIO()):
            code = main(["--source", "python-blog"],
                        transport=transport, store_factory=self.store_factory)
        self.assertEqual(code, 0)
        saved = self.store.list_items()
        self.assertEqual(len(saved), 1)
        self.assertIsNotNone(saved[0].collected_at.utcoffset())
        self.assertEqual(transport.urls, [PUBLIC_SOURCES["python-blog"].url])


if __name__ == "__main__":
    unittest.main()
