"""Explicit, opt-in HTTPS fetching for a fixed allowlist of public sources.

No URL is accepted from callers. Each invocation makes at most one request per
selected source, never follows redirects, and requires the caller to provide
the collection timestamp. Importing this module performs no network activity.
"""

import math
import socket
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from email.message import Message
from types import MappingProxyType
from typing import Iterable, Mapping, Protocol
from urllib.parse import urlsplit

from ..feed import FeedResult, build_feed
from ..models import NewsItem
from .github_releases import GitHubReleaseAdapter
from .rss_atom import RSSAtomAdapter


MAX_RESPONSE_BYTES = 1_048_576
DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_TIMEOUT_SECONDS = 10.0
READ_CHUNK_BYTES = 64 * 1024
REQUEST_HEADERS = MappingProxyType(
    {
        "Accept": "application/rss+xml, application/atom+xml, application/vnd.github+json",
        "User-Agent": "IntelRadar-public-source-reader/1.0",
    }
)


@dataclass(frozen=True, slots=True)
class PublicSource:
    source_id: str
    url: str
    format: str
    source_name: str
    owner: str | None = None
    repo: str | None = None


PUBLIC_SOURCES: Mapping[str, PublicSource] = MappingProxyType(
    {
        "python-blog": PublicSource(
            source_id="python-blog",
            url="https://blog.python.org/rss.xml",
            format="rss-atom",
            source_name="Python Blog",
        ),
        "github-blog-changelog": PublicSource(
            source_id="github-blog-changelog",
            url="https://github.blog/changelog/feed/",
            format="rss-atom",
            source_name="GitHub Changelog",
        ),
        "fastapi-releases": PublicSource(
            source_id="fastapi-releases",
            url="https://api.github.com/repos/fastapi/fastapi/releases?per_page=3",
            format="github-releases",
            source_name="GitHub: fastapi/fastapi",
            owner="fastapi",
            repo="fastapi",
        ),
    }
)


class PublicSourceFetchError(RuntimeError):
    """Visible status, throttle, timeout, or transport error for an allowlisted source."""

    def __init__(
        self,
        source_id: str,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        self.source_id = source_id
        self.status_code = status_code
        super().__init__(f"{source_id}: {message}")


class ResponseLike(Protocol):
    status: int
    headers: Mapping[str, str]

    def read(self, amount: int = -1) -> bytes: ...

    def close(self) -> None: ...


class HTTPTransport(Protocol):
    def open(
        self,
        request: urllib.request.Request,
        *,
        timeout: float,
    ) -> ResponseLike: ...


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        request: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> None:
        return None


class UrllibHTTPTransport:
    """Verified TLS transport with redirects and ambient proxies disabled."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
            _NoRedirectHandler(),
        )

    def open(
        self,
        request: urllib.request.Request,
        *,
        timeout: float,
    ) -> ResponseLike:
        try:
            return self._opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as response:
            # HTTPError is a response object; the caller reports its status and
            # closes it without reading a potentially untrusted error body.
            return response  # type: ignore[return-value]
        except (TimeoutError, socket.timeout) as error:
            raise PublicSourceFetchError(
                "selected-source",
                "request timed out",
            ) from error
        except urllib.error.URLError as error:
            if isinstance(error.reason, (TimeoutError, socket.timeout)):
                message = "request timed out"
            else:
                message = "HTTPS connection failed"
            raise PublicSourceFetchError("selected-source", message) from error
        except OSError as error:
            raise PublicSourceFetchError(
                "selected-source",
                "HTTPS transport failed",
            ) from error


def _header(headers: Mapping[str, str], name: str) -> str | None:
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return str(value)
    return None


def _safe_header(value: str | None) -> str | None:
    if value is None:
        return None
    visible = "".join(character for character in value if 32 <= ord(character) < 127)
    return visible[:80]


def _error_for_status(
    source_id: str,
    status: int,
    headers: Mapping[str, str],
) -> PublicSourceFetchError:
    retry_after = _safe_header(_header(headers, "Retry-After"))
    remaining = _safe_header(_header(headers, "X-RateLimit-Remaining"))
    if status == 429:
        detail = "rate limited (HTTP 429)"
    elif status == 403 and remaining == "0":
        detail = "GitHub rate limited (HTTP 403, remaining=0)"
    elif status == 403:
        detail = "access forbidden (HTTP 403)"
    elif 300 <= status < 400:
        detail = f"redirect refused (HTTP {status})"
    else:
        detail = f"HTTP status {status}"
    if retry_after:
        detail += f"; Retry-After={retry_after}"
    return PublicSourceFetchError(source_id, detail, status_code=status)


def _read_bounded(
    response: ResponseLike,
    *,
    source_id: str,
) -> bytes:
    content_length = _header(response.headers, "Content-Length")
    if content_length is not None:
        try:
            declared_size = int(content_length)
        except ValueError as error:
            raise PublicSourceFetchError(
                source_id,
                "invalid Content-Length header",
            ) from error
        if declared_size < 0:
            raise PublicSourceFetchError(source_id, "invalid Content-Length header")
        if declared_size > MAX_RESPONSE_BYTES:
            raise PublicSourceFetchError(
                source_id,
                f"response exceeds {MAX_RESPONSE_BYTES} byte limit",
            )

    chunks: list[bytes] = []
    total = 0
    try:
        while total <= MAX_RESPONSE_BYTES:
            requested = min(READ_CHUNK_BYTES, MAX_RESPONSE_BYTES + 1 - total)
            chunk = response.read(requested)
            if not isinstance(chunk, bytes):
                raise PublicSourceFetchError(source_id, "response body was not bytes")
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES:
                raise PublicSourceFetchError(
                    source_id,
                    f"response exceeds {MAX_RESPONSE_BYTES} byte limit",
                )
    except (TimeoutError, socket.timeout) as error:
        raise PublicSourceFetchError(source_id, "response read timed out") from error
    except OSError as error:
        raise PublicSourceFetchError(source_id, "response read failed") from error
    return b"".join(chunks)


def _request_payload(
    source: PublicSource,
    *,
    transport: HTTPTransport,
    timeout: float,
) -> bytes:
    parts = urlsplit(source.url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise RuntimeError("configured public source is not a safe HTTPS URL")
    request = urllib.request.Request(
        source.url,
        headers=dict(REQUEST_HEADERS),
        method="GET",
    )
    try:
        response = transport.open(request, timeout=timeout)
    except PublicSourceFetchError as error:
        if error.source_id == "selected-source":
            raise PublicSourceFetchError(source.source_id, str(error).split(": ", 1)[-1]) from error
        raise
    except (TimeoutError, socket.timeout) as error:
        raise PublicSourceFetchError(source.source_id, "request timed out") from error
    except OSError as error:
        raise PublicSourceFetchError(source.source_id, "HTTPS connection failed") from error

    try:
        status = getattr(response, "status", None)
        if status is None and hasattr(response, "getcode"):
            status = response.getcode()  # type: ignore[attr-defined]
        if not isinstance(status, int):
            raise PublicSourceFetchError(source.source_id, "response has no HTTP status")
        if status != 200:
            raise _error_for_status(source.source_id, status, response.headers)
        return _read_bounded(response, source_id=source.source_id)
    finally:
        try:
            response.close()
        except OSError:
            pass


def fetch_public_source(
    source_id: str,
    *,
    collected_at: datetime,
    transport: HTTPTransport | None = None,
    include_prereleases: bool = False,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[NewsItem, ...]:
    """Fetch one explicitly selected allowlisted source with exactly one GET.

    The function has no scheduler or retry. Callers must opt in by invoking it.
    """

    if source_id not in PUBLIC_SOURCES:
        raise ValueError("source_id is not in the fixed public-source allowlist")
    if (
        not isinstance(collected_at, datetime)
        or collected_at.tzinfo is None
        or collected_at.utcoffset() is None
    ):
        raise ValueError("collected_at must be timezone-aware")
    if type(include_prereleases) is not bool:
        raise ValueError("include_prereleases must be a bool")
    if not math.isfinite(timeout) or timeout <= 0 or timeout > MAX_TIMEOUT_SECONDS:
        raise ValueError(f"timeout must be greater than zero and at most {MAX_TIMEOUT_SECONDS:g}s")
    source = PUBLIC_SOURCES[source_id]
    selected_transport = transport if transport is not None else UrllibHTTPTransport()
    payload = _request_payload(
        source,
        transport=selected_transport,
        timeout=timeout,
    )

    if source.format == "github-releases":
        assert source.owner is not None and source.repo is not None
        adapter = GitHubReleaseAdapter(
            source.owner,
            source.repo,
            source_id=source.source_id,
            include_prereleases=include_prereleases,
            max_payload_bytes=MAX_RESPONSE_BYTES,
        )
    else:
        adapter = RSSAtomAdapter(
            source.source_id,
            source.source_name,
            max_payload_bytes=MAX_RESPONSE_BYTES,
        )
    try:
        return tuple(adapter.parse(payload, collected_at=collected_at))
    except ValueError as error:
        raise PublicSourceFetchError(
            source_id,
            f"source payload could not be parsed: {error}",
        ) from error


def fetch_public_feed(
    source_ids: Iterable[str],
    *,
    collected_at: datetime,
    transport: HTTPTransport | None = None,
    include_prereleases: bool = False,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> FeedResult:
    """Fetch selected allowlisted sources once each and aggregate their records."""

    if isinstance(source_ids, str):
        selected_ids = (source_ids,)
    else:
        selected_ids = tuple(source_ids)
    if len(set(selected_ids)) != len(selected_ids):
        raise ValueError("source_ids must not contain duplicates")
    unknown = [source_id for source_id in selected_ids if source_id not in PUBLIC_SOURCES]
    if unknown:
        raise ValueError("source_ids contain an entry outside the fixed allowlist")

    items: list[NewsItem] = []
    for source_id in selected_ids:
        items.extend(
            fetch_public_source(
                source_id,
                collected_at=collected_at,
                transport=transport,
                include_prereleases=include_prereleases,
                timeout=timeout,
            )
        )
    return build_feed(items)
