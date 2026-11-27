"""Temporary offline local UI for Intel Radar."""
import json
import sqlite3
import unicodedata
from threading import RLock
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit
from xml.etree import ElementTree as ET
from .briefing import build_daily_briefing
from .cli import _parse_collected_at, read_workspace_file
from .feed import build_feed
from .sources.github_releases import GitHubReleaseAdapter
from .sources.rss_atom import ATOM_NAMESPACE, RSSAtomAdapter
from .sources.url import URLValidationError, canonicalize_url
from .store import open_existing_project_store, open_project_store
from .watchlist import filter_by_keywords
MAX_BODY = 1_048_576
MAX_WATCHLIST_KEYWORDS = 20
MAX_WATCHLIST_KEYWORD_LENGTH = 80
OFFSET = timezone(timedelta(hours=7), name="+07:00")
STATIC = {"/": ("services/api/local_ui/index.html", "text/html; charset=utf-8"), "/app.css": ("services/api/local_ui/app.css", "text/css; charset=utf-8"), "/watchlist.js": ("services/api/local_ui/watchlist.js", "text/javascript; charset=utf-8"), "/app.js": ("services/api/local_ui/app.js", "text/javascript; charset=utf-8")}
FIXTURES = ("services/api/tests/fixtures/sample.rss", "services/api/tests/fixtures/sample.atom", "services/api/tests/fixtures/github_releases.json")
_STORE_ACCESS_LOCK = RLock()
def _parse_content(text, kind, collected_at):
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BODY: raise ValueError("Content exceeds 1 MiB")
    stamp = _parse_collected_at(collected_at)
    if kind in ("rss", "atom"):
        parsed = tuple(RSSAtomAdapter("local-upload", "Local file").parse(text, collected_at=stamp))
        root = ET.fromstring(text); expected = "rss" if kind == "rss" else "{" + ATOM_NAMESPACE + "}feed"
        if root.tag != expected: raise ValueError("XML root does not match selected format")
        return parsed
    if kind == "github-releases": return _parse_local_github_json(text, stamp)
    raise ValueError("Unsupported format")

def _parse_local_github_json(text, collected_at):
    try:
        document = json.loads(text)
    except (json.JSONDecodeError, TypeError) as error:
        raise ValueError("Invalid GitHub release JSON") from error
    if not isinstance(document, list):
        raise ValueError("GitHub release JSON must be an array")
    identity = None
    links = {}
    for release in document:
        if not isinstance(release, dict) or release.get("draft") is True or release.get("prerelease") is True:
            continue
        tag = release.get("tag_name")
        url = release.get("html_url")
        try:
            canonicalize_url(url)
            parsed = urlsplit(url)
            parts = parsed.path.split("/")
            if parsed.scheme != "https" or parsed.hostname != "github.com" or parsed.port not in (None, 443) or parsed.username is not None or parsed.password is not None or len(parts) != 6 or parts[3:5] != ["releases", "tag"]:
                continue
            repo_identity = (parts[1], parts[2])
            if not isinstance(tag, str) or unquote(parts[5]) != tag:
                continue
        except (TypeError, ValueError):
            continue
        if identity is not None and identity != repo_identity:
            raise ValueError("GitHub release file contains more than one repository")
        identity = repo_identity
        if tag in links and links[tag] != url:
            raise ValueError("GitHub release file has conflicting release URLs")
        links[tag] = url
    if identity is None:
        return ()
    adapter = GitHubReleaseAdapter(*identity)
    parsed_items = adapter.parse(text, collected_at=collected_at)
    imported = []
    for item in parsed_items:
        tag = unquote(urlsplit(item.original_url).path.rsplit("/", 1)[-1])
        url = links.get(tag)
        if url is None:
            continue
        imported.append(type(item)(
            title=item.title,
            original_url=url,
            source_id=f"github-local-import:{identity[0]}/{identity[1]}",
            source_name=f"GitHub JSON local import: {identity[0]}/{identity[1]}",
            collected_at=item.collected_at,
            published_at=item.published_at,
            source_summary=item.source_summary,
        ))
    return tuple(imported)
def _item(item, key=None):
    return {"title": item.title, "source_id": item.source_id, "source_name": item.source_name, "url": item.original_url, "canonical_url": key, "published_at": item.published_at.isoformat() if item.published_at else None, "collected_at": item.collected_at.isoformat(), "summary": item.source_summary}
def _view(items, mode="feed", keyword="", day=None):
    if mode not in {"feed", "watchlist", "briefing"}: raise ValueError("Invalid view mode")
    if isinstance(keyword, str): keywords = (keyword,) if keyword else ()
    elif isinstance(keyword, (tuple, list)): keywords = tuple(keyword)
    else: raise ValueError("Keyword must be text")
    if len(keywords) > MAX_WATCHLIST_KEYWORDS:
        raise ValueError("Watchlist exceeds its limit")
    normalized_keywords = []
    for value in keywords:
        if not isinstance(value, str):
            raise ValueError("Watchlist exceeds its limit")
        normalized = unicodedata.normalize("NFKC", value).strip()
        if (
            len(normalized) > MAX_WATCHLIST_KEYWORD_LENGTH
            or any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in value)
            or any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in normalized)
        ):
            raise ValueError("Watchlist exceeds its limit")
        normalized_keywords.append(normalized)
    keywords = tuple(normalized_keywords)
    feed = build_feed(items)
    if mode == "watchlist": rendered = [_item(x) for x in filter_by_keywords(feed.items, keywords)]
    elif mode == "briefing":
        selected = date.fromisoformat(day) if day else datetime.now(OFFSET).date()
        brief = build_daily_briefing(feed.items, day=selected, timezone=OFFSET)
        rendered = [{"title": x.title, "source_id": x.source_id, "source_name": x.source_name, "url": x.original_url, "published_at": x.published_at.isoformat() if x.published_at else None, "collected_at": x.collected_at.isoformat(), "summary": x.source_summary} for x in brief.entries]
    else: rendered = [_item(entry.item, entry.canonical_url) for entry in feed.entries]
    return {"mode": mode, "timezone": "+07:00", "watchlist_keywords": list(keywords) if mode == "watchlist" else [], "items": rendered, "duplicates_removed": feed.duplicates_removed, "invalid_urls_skipped": feed.invalid_urls_skipped}
def _load_demo():
    collected = datetime.now(OFFSET).isoformat()
    rss = _parse_content(read_workspace_file(FIXTURES[0]).decode("utf-8"), "rss", collected)
    atom = _parse_content(read_workspace_file(FIXTURES[1]).decode("utf-8"), "atom", collected)
    gh = _parse_content(read_workspace_file(FIXTURES[2]).decode("utf-8"), "github-releases", collected)
    return (*rss, *atom, *gh)
class IntelRadarUIHandler(BaseHTTPRequestHandler):
    server_version = "IntelRadarLocalUI/1"

    def setup(self):
        super().setup()
        self.connection.settimeout(2.0)
    def _send(self, status, payload, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", content_type); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff"); self.send_header("Referrer-Policy", "no-referrer"); self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'"); self.end_headers(); self.wfile.write(body)
    def _loopback_request(self, *, require_origin=False):
        port = self.server.server_port
        allowed = {"127.0.0.1", "localhost"}
        if self.headers.get("Host", "").lower() not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return False
        origin = self.headers.get("Origin")
        if origin is None:
            return not require_origin
        try:
            parsed = urlsplit(origin)
            return (
                parsed.scheme == "http"
                and parsed.hostname in allowed
                and parsed.port == port
                and not parsed.username
                and not parsed.password
                and parsed.path == ""
                and not parsed.query
                and not parsed.fragment
            )
        except ValueError:
            return False
    def do_GET(self):
        if not self._loopback_request(): return self._send(403, {"error": "Loopback only"})
        route = urlsplit(self.path)
        if route.path == "/api/saved":
            try:
                query = parse_qs(route.query, keep_blank_values=True, strict_parsing=True)
                if set(query) - {"mode", "keyword", "day"} or len(query.get("mode", [])) > 1 or len(query.get("day", [])) > 1:
                    raise ValueError
                mode = query.get("mode", ["feed"])[0]
                keyword = query.get("keyword", [""])
                day = query.get("day", [None])[0]
                if len(keyword) > MAX_WATCHLIST_KEYWORDS or any(len(value) > MAX_WATCHLIST_KEYWORD_LENGTH for value in keyword):
                    raise ValueError
                if len(keyword) == 1:
                    keyword = keyword[0]
                with _STORE_ACCESS_LOCK:
                    store = open_existing_project_store()
                    if store is None:
                        items = ()
                    else:
                        with store:
                            items = store.list_items()
                result = _view(items, mode, keyword, day)
                result["label"] = "SAVED LOCAL RECORDS"
                return self._send(200, result)
            except (ValueError, TypeError):
                return self._send(400, {"error": "Invalid saved-view query"})
            except sqlite3.Error:
                return self._send(503, {"error": "Local store unavailable"})
        entry = STATIC.get(self.path)
        if not entry: return self._send(404, {"error": "Not found"})
        try: data = read_workspace_file(entry[0])
        except ValueError: return self._send(500, {"error": "UI asset unavailable"})
        self._send(200, data, entry[1])
    def do_POST(self):
        if self.path not in ("/api/demo", "/api/preview", "/api/save"):
            return self._reject_post(404, "Not found")
        if not self._loopback_request(require_origin=True):
            return self._reject_post(403, "Loopback only")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                raise ValueError
            if length > MAX_BODY:
                self.close_connection = True
                return self._send(413, {"error": "Request exceeds 1 MiB"})
            body = self.rfile.read(length)
            if len(body) != length:
                return self._send(400, {"error": "Invalid request body"})
            if self.headers.get_content_type() != "application/json": raise ValueError
            payload = json.loads(body)
            forbidden = {"path", "db_path", "database_path", "database_url", "sqlite_url"}
            if not isinstance(payload, dict) or forbidden.intersection(payload): raise ValueError
            if self.path.endswith("/demo"):
                result = _view(_load_demo(), payload.get("mode", "feed"), payload.get("keyword", ""), payload.get("day")); result["label"] = "SYNTHETIC DEMO DATA - NOT REAL NEWS"
            elif self.path.endswith("/preview"):
                items = _parse_content(payload.get("content"), payload.get("format"), payload.get("collected_at")); result = _view(items, payload.get("mode", "feed"), payload.get("keyword", ""), payload.get("day")); result["label"] = "LOCAL FILE SELECTED IN BROWSER"
            else:
                items = _parse_content(payload.get("content"), payload.get("format"), payload.get("collected_at"))
                with _STORE_ACCESS_LOCK:
                    with open_project_store() as store:
                        saved_count = store.save_items(items)
                        total = store.count()
                return self._send(200, {"label": "SAVED", "saved_count": saved_count, "total": total})
            for entry in result["items"]: canonicalize_url(entry["url"])
            self._send(200, result)
        except TimeoutError: self._send(408, {"error": "Request timed out"})
        except (ValueError, TypeError, KeyError, json.JSONDecodeError, URLValidationError): self._send(400, {"error": "Invalid request or source data"})
        except sqlite3.Error: self._send(503, {"error": "Local store unavailable"})
    def _reject_post(self, status, message):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if 0 < length <= MAX_BODY:
                self.rfile.read(length)
        except (ValueError, TimeoutError):
            status, message = 408, "Request timed out"
        self.close_connection = True
        self._send(status, {"error": message})
    def log_message(self, format, *args): pass
def serve(port=8765):
    server = ThreadingHTTPServer(("127.0.0.1", port), IntelRadarUIHandler); server.daemon_threads = True
    try: server.serve_forever()
    finally: server.server_close()
def main():
    print("Intel Radar local UI: http://127.0.0.1:8765 (Ctrl+C to stop)", flush=True); serve()
if __name__ == "__main__": main()
