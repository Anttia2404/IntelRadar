"""Offline tests for the fixed public-source HTTPS fetch layer."""

import unittest
from datetime import datetime, timedelta, timezone
from email.message import Message

from intel_radar.feed import FeedResult
from intel_radar.sources.public_fetch import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RESPONSE_BYTES,
    PUBLIC_SOURCES,
    PublicSourceFetchError,
    fetch_public_feed,
    fetch_public_source,
)


COLLECTED_AT = datetime(2026, 11, 26, 9, 0, tzinfo=timezone(timedelta(hours=7)))


class FakeResponse:
    def __init__(
        self,
        body: bytes = b"",
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status = status
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value
        self.body = body
        self.position = 0
        self.read_requests: list[int] = []
        self.closed = False

    def read(self, amount: int = -1) -> bytes:
        self.read_requests.append(amount)
        if amount < 0:
            amount = len(self.body) - self.position
        start = self.position
        self.position = min(len(self.body), self.position + amount)
        return self.body[start : self.position]

    def close(self) -> None:
        self.closed = True


class FakeHTTPTransport:
    def __init__(self, *responses: FakeResponse, error: Exception | None = None) -> None:
        self.responses = list(responses)
        self.error = error
        self.requests: list[tuple[str, float, dict[str, str]]] = []

    def open(self, request, *, timeout: float) -> FakeResponse:
        self.requests.append(
            (
                request.full_url,
                timeout,
                {key.lower(): value for key, value in request.header_items()},
            )
        )
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("unexpected additional HTTP request")
        return self.responses.pop(0)


RSS_RESPONSE = (
    b'<rss version="2.0"><channel><item><title>Python item</title>'
    b"<link>https://example.test/python</link>"
    b"<pubDate>Thu, 26 Nov 2026 02:00:00 +0000</pubDate>"
    b"</item></channel></rss>"
)
GITHUB_RESPONSE = (
    b'[{"tag_name":"v1.2","name":"FastAPI 1.2","draft":false,'
    b'"prerelease":false,"published_at":"2026-11-26T02:00:00Z",'
    b'"body":"Release notes","html_url":"https://attacker.invalid/release"}]'
)


class PublicFetchTests(unittest.TestCase):
    def test_allowlist_contains_only_the_three_fixed_https_sources(self) -> None:
        self.assertEqual(
            {key: value.url for key, value in PUBLIC_SOURCES.items()},
            {
                "python-blog": "https://blog.python.org/rss.xml",
                "github-blog-changelog": "https://github.blog/changelog/feed/",
                "fastapi-releases": "https://api.github.com/repos/fastapi/fastapi/releases?per_page=3",
            },
        )
        with self.assertRaises(TypeError):
            PUBLIC_SOURCES["arbitrary"] = PUBLIC_SOURCES["python-blog"]

    def test_rss_fetch_is_one_manual_request_with_no_user_credentials(self) -> None:
        response = FakeResponse(RSS_RESPONSE)
        transport = FakeHTTPTransport(response)

        items = fetch_public_source(
            "python-blog",
            collected_at=COLLECTED_AT,
            transport=transport,
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_id, "python-blog")
        self.assertEqual(transport.requests[0][0], PUBLIC_SOURCES["python-blog"].url)
        self.assertEqual(transport.requests[0][1], DEFAULT_TIMEOUT_SECONDS)
        headers = transport.requests[0][2]
        self.assertIn("user-agent", headers)
        self.assertNotIn("authorization", headers)
        self.assertNotIn("cookie", headers)
        self.assertTrue(response.closed)
        self.assertEqual(len(transport.requests), 1)

    def test_github_fetch_uses_configured_repository_release_links(self) -> None:
        transport = FakeHTTPTransport(FakeResponse(GITHUB_RESPONSE))

        items = fetch_public_source(
            "fastapi-releases",
            collected_at=COLLECTED_AT,
            transport=transport,
        )

        self.assertEqual(
            items[0].original_url,
            "https://github.com/fastapi/fastapi/releases/tag/v1.2",
        )
        self.assertEqual(items[0].source_summary, "Release notes")
        self.assertEqual(transport.requests[0][0], PUBLIC_SOURCES["fastapi-releases"].url)

    def test_fetch_public_feed_connects_selected_sources_to_aggregator(self) -> None:
        transport = FakeHTTPTransport(
            FakeResponse(RSS_RESPONSE),
            FakeResponse(GITHUB_RESPONSE),
        )

        result = fetch_public_feed(
            ["python-blog", "fastapi-releases"],
            collected_at=COLLECTED_AT,
            transport=transport,
        )

        self.assertIsInstance(result, FeedResult)
        self.assertEqual(len(transport.requests), 2)
        self.assertEqual(
            [entry.item.source_id for entry in result.entries],
            ["python-blog", "fastapi-releases"],
        )

    def test_invalid_caller_options_fail_before_any_request(self) -> None:
        transport = FakeHTTPTransport()

        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            fetch_public_source(
                "python-blog",
                collected_at=datetime(2026, 11, 26, 9, 0),
                transport=transport,
            )
        with self.assertRaisesRegex(ValueError, "include_prereleases must be a bool"):
            fetch_public_source(
                "fastapi-releases",
                collected_at=COLLECTED_AT,
                transport=transport,
                include_prereleases=1,
            )

        self.assertEqual(transport.requests, [])
    def test_unknown_or_duplicate_ids_fail_before_any_request(self) -> None:
        transport = FakeHTTPTransport()

        with self.assertRaises(ValueError):
            fetch_public_source(
                "https://user-selected.example/rss",
                collected_at=COLLECTED_AT,
                transport=transport,
            )
        with self.assertRaises(ValueError):
            fetch_public_feed(
                ["python-blog", "python-blog"],
                collected_at=COLLECTED_AT,
                transport=transport,
            )
        with self.assertRaises(ValueError):
            fetch_public_feed(
                ["python-blog", "arbitrary"],
                collected_at=COLLECTED_AT,
                transport=transport,
            )
        self.assertEqual(transport.requests, [])

    def test_declared_and_streamed_response_size_limits(self) -> None:
        declared = FakeResponse(
            headers={"Content-Length": str(MAX_RESPONSE_BYTES + 1)}
        )
        declared_transport = FakeHTTPTransport(declared)
        with self.assertRaisesRegex(PublicSourceFetchError, "byte limit"):
            fetch_public_source(
                "python-blog",
                collected_at=COLLECTED_AT,
                transport=declared_transport,
            )
        self.assertEqual(declared.read_requests, [])
        self.assertTrue(declared.closed)

        streamed = FakeResponse(b"x" * (MAX_RESPONSE_BYTES + 100))
        streamed_transport = FakeHTTPTransport(streamed)
        with self.assertRaisesRegex(PublicSourceFetchError, "byte limit"):
            fetch_public_source(
                "python-blog",
                collected_at=COLLECTED_AT,
                transport=streamed_transport,
            )
        self.assertLessEqual(sum(streamed.read_requests), MAX_RESPONSE_BYTES + 1)
        self.assertTrue(streamed.closed)

    def test_redirect_is_reported_and_never_followed(self) -> None:
        response = FakeResponse(status=302, headers={"Location": "https://elsewhere.invalid"})
        transport = FakeHTTPTransport(response)

        with self.assertRaisesRegex(PublicSourceFetchError, "redirect refused"):
            fetch_public_source(
                "python-blog",
                collected_at=COLLECTED_AT,
                transport=transport,
            )

        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(response.read_requests, [])
        self.assertTrue(response.closed)

    def test_throttle_status_and_retry_after_are_visible(self) -> None:
        response = FakeResponse(
            status=429,
            headers={"Retry-After": "17"},
        )
        with self.assertRaisesRegex(PublicSourceFetchError, "HTTP 429.*Retry-After=17"):
            fetch_public_source(
                "python-blog",
                collected_at=COLLECTED_AT,
                transport=FakeHTTPTransport(response),
            )

    def test_github_rate_limit_status_is_visible(self) -> None:
        response = FakeResponse(
            status=403,
            headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "123"},
        )
        with self.assertRaisesRegex(PublicSourceFetchError, "GitHub rate limited"):
            fetch_public_source(
                "fastapi-releases",
                collected_at=COLLECTED_AT,
                transport=FakeHTTPTransport(response),
            )

    def test_timeout_and_other_http_statuses_are_visible(self) -> None:
        with self.assertRaisesRegex(PublicSourceFetchError, "timed out"):
            fetch_public_source(
                "python-blog",
                collected_at=COLLECTED_AT,
                transport=FakeHTTPTransport(error=TimeoutError()),
            )
        with self.assertRaisesRegex(PublicSourceFetchError, "HTTP status 503"):
            fetch_public_source(
                "python-blog",
                collected_at=COLLECTED_AT,
                transport=FakeHTTPTransport(FakeResponse(status=503)),
            )

    def test_timeout_is_short_and_bounded(self) -> None:
        transport = FakeHTTPTransport(FakeResponse(RSS_RESPONSE))
        fetch_public_source(
            "python-blog",
            collected_at=COLLECTED_AT,
            transport=transport,
            timeout=2.5,
        )
        self.assertEqual(transport.requests[0][1], 2.5)
        with self.assertRaises(ValueError):
            fetch_public_source(
                "python-blog",
                collected_at=COLLECTED_AT,
                transport=FakeHTTPTransport(),
                timeout=11,
            )


if __name__ == "__main__":
    unittest.main()
