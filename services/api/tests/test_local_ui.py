import http.client
import json
import sqlite3
import socket
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.message import Message
from types import SimpleNamespace
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

from intel_radar import local_ui as ui_module
from intel_radar import store as store_module
from intel_radar.cli import PROJECT_ROOT
from intel_radar.local_ui import IntelRadarUIHandler, _parse_content, _view
from intel_radar.models import NewsItem
from intel_radar.store import SQLiteNewsStore


def http_request(port, method, path, payload=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    request_headers = {"Host": f"127.0.0.1:{port}", "Connection": "close"}
    if method == "POST":
        request_headers.update({"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
    if headers:
        request_headers.update(headers)
    body = json.dumps(payload).encode("utf-8") if isinstance(payload, dict) else payload
    try:
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        response_body = response.read()
        return response.status, response.getheaders(), response_body
    finally:
        connection.close()


class LocalUITests(unittest.TestCase):
    def test_empty_render(self):
        self.assertEqual(_view(())["items"], [])

    def test_watchlist_and_briefing(self):
        item = NewsItem(title="Python update", original_url="https://example.test/a?x=1", source_id="fixture", source_name="Fixture", collected_at=datetime(2026, 11, 26, 17, 0, tzinfo=timezone.utc), published_at=datetime(2026, 11, 26, 16, 59, tzinfo=timezone.utc), source_summary="Python source summary")
        self.assertEqual(_view((item,), "watchlist", "python")["items"][0]["url"], item.original_url)
        self.assertEqual(len(_view((item,), "briefing", day="2026-11-26")["items"]), 1)
        self.assertEqual(_view((item,), "briefing", day="2026-11-27")["items"], [])

    def test_static_safety_and_actions(self):
        html = (PROJECT_ROOT / "services/api/local_ui/index.html").read_text(encoding="utf-8")
        from html import unescape
        decoded_html = unescape(html)
        self.assertIn("Chọn tệp cục bộ", decoded_html)
        self.assertIn("Bộ lọc tạm", decoded_html)
        js = (PROJECT_ROOT / "services/api/local_ui/app.js").read_text(encoding="utf-8")
        self.assertIn('id="saved"', html)
        self.assertIn('id="save"', html)
        self.assertIn('id="saveKeyword"', html)
        self.assertIn('id="savedWatchlist"', html)
        self.assertIn('src="/watchlist.js"', html)
        self.assertIn("textContent", js)
        self.assertNotIn("innerHTML", js)
        self.assertIn("requestVersion", js)
        self.assertIn("token !== requestVersion", js)
        self.assertIn(r"\u0110\u00e3 l\u01b0u", js)

    def test_github_json_import_keeps_local_import_identity(self):
        payload = [{"tag_name":"v1.2","name":"Release","draft":False,"prerelease":False,"published_at":"2026-11-26T10:00:00Z","body":"Source release notes","html_url":"https://github.com/acme/tools/releases/tag/v1.2"}]
        items = _parse_content(json.dumps(payload), "github-releases", "2026-11-26T12:00:00+07:00")
        self.assertEqual(items[0].original_url, payload[0]["html_url"])
        self.assertEqual(items[0].source_id, "github-local-import:acme/tools")
        self.assertIn("local import", items[0].source_name)
        self.assertNotIn("fastapi", items[0].source_name.lower())
        fake = [{**payload[0], "html_url":"https://example.invalid/releases/tag/v1.2"}]
        self.assertEqual(_parse_content(json.dumps(fake), "github-releases", "2026-11-26T12:00:00+07:00"), ())

    def test_malformed_origin_is_rejected_without_exception(self):
        handler = object.__new__(IntelRadarUIHandler)
        handler.headers = Message()
        handler.headers["Host"] = "127.0.0.1:8765"
        handler.headers["Origin"] = "http://[broken"
        handler.server = SimpleNamespace(server_port=8765)
        self.assertFalse(handler._loopback_request(require_origin=True))

    def test_http_preview_demo_save_filter_reopen_and_concurrency(self):
        rss = """<rss version="2.0"><channel><title>Fixture</title><item><title>Python security item</title><link>https://example.test/saved-one</link><pubDate>Thu, 26 Nov 2026 02:00:00 +0000</pubDate><description>Offline test source text</description></item></channel></rss>"""
        upload = {"format":"rss", "content":rss, "collected_at":"2026-11-26T12:00:00+07:00", "mode":"feed"}
        second_upload = {**upload, "content":rss.replace("security item", "security second").replace("saved-one", "saved-two")}
        uri = "file:intel-radar-http-test?mode=memory&cache=shared"
        anchor_connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
        anchor = SQLiteNewsStore(anchor_connection)
        calls = {"write": 0, "read": 0}
        def open_writer():
            calls["write"] += 1
            connection = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
            return SQLiteNewsStore(connection)
        def open_reader():
            calls["read"] += 1
            connection = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
            return SQLiteNewsStore(connection, read_only=True)
        servers = []
        def start_server():
            server = ThreadingHTTPServer(("127.0.0.1", 0), IntelRadarUIHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            servers.append((server, thread))
            return server
        def stop_server(server, thread):
            server.shutdown(); server.server_close(); thread.join(timeout=3)
        try:
            with patch.object(ui_module, "open_project_store", open_writer), patch.object(ui_module, "open_existing_project_store", open_reader):
                server = start_server()
                status, headers, body = http_request(server.server_port, "GET", "/watchlist.js")
                self.assertEqual(status, 200)
                self.assertIn("javascript", dict(headers)["Content-Type"])
                self.assertIn(b"intelRadar.watchlist.v1", body)
                status, headers, raw = http_request(server.server_port, "GET", "/api/saved")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(raw)["items"], [])
                self.assertEqual(calls["write"], 0)
                self.assertIsNone(dict(headers).get("Access-Control-Allow-Origin"))

                status, _, raw = http_request(server.server_port, "POST", "/api/preview", upload)
                self.assertEqual(status, 200)
                self.assertEqual(len(json.loads(raw)["items"]), 1)
                self.assertEqual(calls["write"], 0)

                status, _, raw = http_request(server.server_port, "POST", "/api/demo", {"mode":"feed"})
                self.assertEqual(status, 200)
                self.assertIn("SYNTHETIC", json.loads(raw)["label"])
                self.assertEqual(calls["write"], 0)

                bad_origin = {"Origin":f"https://127.0.0.1:{server.server_port}"}
                status, _, _ = http_request(server.server_port, "POST", "/api/save", upload, bad_origin)
                self.assertEqual(status, 403)
                self.assertEqual(calls["write"], 0)
                bad_host = {"Host":f"127.0.0.1:{server.server_port+1}"}
                status, _, _ = http_request(server.server_port, "GET", "/api/saved", headers=bad_host)
                self.assertEqual(status, 403)

                status, _, raw = http_request(server.server_port, "POST", "/api/save", upload)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(raw)["saved_count"], 1)
                status, _, raw = http_request(server.server_port, "POST", "/api/save", upload)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(raw)["saved_count"], 0)

                status, _, raw = http_request(server.server_port, "GET", "/api/saved?" + urlencode({"mode":"watchlist", "keyword":["python", "security"]}, doseq=True))
                self.assertEqual(status, 200)
                self.assertEqual(len(json.loads(raw)["items"]), 1)
                self.assertEqual(json.loads(raw)["watchlist_keywords"], ["python", "security"])
                too_many = urlencode({"mode":"watchlist", "keyword":[f"k{i}" for i in range(21)]}, doseq=True)
                status, _, _ = http_request(server.server_port, "GET", "/api/saved?" + too_many)
                self.assertEqual(status, 400)
                expanded = urlencode({"mode":"watchlist", "keyword":"ﬁ" * 41})
                status, _, _ = http_request(server.server_port, "GET", "/api/saved?" + expanded)
                self.assertEqual(status, 400)
                status, _, raw = http_request(server.server_port, "GET", "/api/saved?" + urlencode({"mode":"briefing", "day":"2026-11-26"}))
                self.assertEqual(status, 200)
                self.assertEqual(len(json.loads(raw)["items"]), 1)

                with ThreadPoolExecutor(max_workers=3) as pool:
                    futures = [
                        pool.submit(http_request, server.server_port, "POST", "/api/save", second_upload),
                        pool.submit(http_request, server.server_port, "POST", "/api/save", second_upload),
                        pool.submit(http_request, server.server_port, "GET", "/api/saved"),
                    ]
                    results = [future.result(timeout=10) for future in futures]
                self.assertTrue(all(status == 200 for status, _, _ in results))
                self.assertEqual(sum(json.loads(raw).get("saved_count", 0) for status, _, raw in results if status == 200), 1)
                stop_server(server, servers[-1][1])
                server = start_server()
                status, _, raw = http_request(server.server_port, "GET", "/api/saved")
                self.assertEqual(status, 200)
                self.assertEqual(len(json.loads(raw)["items"]), 2)
        finally:
            for active, thread in servers:
                if thread.is_alive(): stop_server(active, thread)
            anchor.close()

    def test_body_read_timeout_returns_short_response(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), IntelRadarUIHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = None
        try:
            client = socket.create_connection(("127.0.0.1", server.server_port), timeout=4)
            client.settimeout(4)
            client.sendall((f"POST /api/demo HTTP/1.1\r\nHost: 127.0.0.1:{server.server_port}\r\nOrigin: http://127.0.0.1:{server.server_port}\r\nContent-Type: application/json\r\nContent-Length: 20\r\n\r\n{{").encode())
            response = client.recv(4096).decode("ascii", errors="replace")
            self.assertIn("408", response)
            self.assertNotIn("README", response)
        finally:
            if client is not None: client.close()
            server.shutdown(); server.server_close(); thread.join(timeout=3)

if __name__ == "__main__":
    unittest.main()
