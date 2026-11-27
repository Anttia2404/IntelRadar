"""Offline RSS 2.0 and Atom 1.0 parsing with bounded, exact deduplication."""

from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Iterable
from xml.etree import ElementTree as ET
from xml.parsers import expat

from ..models import NewsItem
from .contracts import SourceAdapter
from .url import canonicalize_url


ATOM_NAMESPACE = "http://www.w3.org/2005/Atom"
DEFAULT_MAX_PAYLOAD_BYTES = 1_048_576
DEFAULT_MAX_ITEMS = 500


class FeedParseError(ValueError):
    """Raised when a feed is unsafe, malformed, unsupported, or over its limits."""


@dataclass(frozen=True, slots=True)
class FeedEntry:
    """A source record paired with its separate canonical deduplication key."""

    item: NewsItem
    canonical_url: str


@dataclass(frozen=True, slots=True)
class FeedParseResult:
    """Accepted entries and counts for invalid items and exact duplicates."""

    entries: tuple[FeedEntry, ...]
    skipped_items: int
    duplicates_removed: int


def _expanded_name(name: str) -> tuple[str, str]:
    if name.startswith("{"):
        namespace, local_name = name[1:].split("}", 1)
        return namespace, local_name
    if "}" in name:
        namespace, local_name = name.rsplit("}", 1)
        return namespace, local_name
    return "", name


def _reject_xml_feature(*_arguments: object) -> None:
    raise FeedParseError("DTD and entity declarations are not accepted")


def _preflight_xml(payload: bytes | str, max_items: int) -> str:
    stack: list[tuple[str, str]] = []
    root_kind: str | None = None
    item_count = 0
    parser = expat.ParserCreate(namespace_separator="}")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = _reject_xml_feature
    parser.EntityDeclHandler = _reject_xml_feature
    parser.ExternalEntityRefHandler = _reject_xml_feature
    parser.SkippedEntityHandler = _reject_xml_feature

    def start_element(name: str, attributes: dict[str, str]) -> None:
        nonlocal root_kind, item_count
        namespace, local_name = _expanded_name(name)
        if not stack:
            if namespace == "" and local_name == "rss" and attributes.get("version") == "2.0":
                root_kind = "rss"
            elif namespace == ATOM_NAMESPACE and local_name == "feed":
                root_kind = "atom"
            else:
                raise FeedParseError("Only RSS 2.0 and Atom 1.0 feeds are supported")
        elif (
            root_kind == "rss"
            and len(stack) == 2
            and stack[-1] == ("", "channel")
            and namespace == ""
            and local_name == "item"
        ):
            item_count += 1
        elif (
            root_kind == "atom"
            and len(stack) == 1
            and stack[-1] == (ATOM_NAMESPACE, "feed")
            and namespace == ATOM_NAMESPACE
            and local_name == "entry"
        ):
            item_count += 1
        if item_count > max_items:
            raise FeedParseError("Feed exceeds the configured item limit")
        stack.append((namespace, local_name))

    def end_element(_name: str) -> None:
        stack.pop()

    parser.StartElementHandler = start_element
    parser.EndElementHandler = end_element
    try:
        parser.Parse(payload, True)
    except FeedParseError:
        raise
    except expat.ExpatError as error:
        raise FeedParseError("Feed is not well-formed XML") from error

    if root_kind is None:
        raise FeedParseError("Feed has no supported root element")
    return root_kind


class _PlainTextExtractor(HTMLParser):
    """Extract text from HTML-like summaries instead of retaining markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_text(element: ET.Element | None) -> str | None:
    if element is None:
        return None
    source_text = "".join(element.itertext()).strip()
    if not source_text:
        return None
    extractor = _PlainTextExtractor()
    extractor.feed(source_text)
    extractor.close()
    text = " ".join("".join(extractor.parts).split())
    return text or None


def _child_text(
    parent: ET.Element,
    local_name: str,
    namespace: str,
) -> str | None:
    for child in parent:
        child_namespace, child_local = _expanded_name(child.tag)
        if child_namespace == namespace and child_local == local_name:
            return _plain_text(child)
    return None


def _child_xml_text(
    parent: ET.Element,
    local_name: str,
    namespace: str,
) -> str | None:
    """Read XML character data without interpreting it as HTML entities."""

    for child in parent:
        child_namespace, child_local = _expanded_name(child.tag)
        if child_namespace == namespace and child_local == local_name:
            value = "".join(child.itertext()).strip()
            return value or None
    return None

def _aware_rss_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _aware_atom_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(normalized)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


class RSSAtomAdapter:
    """Parse caller-provided RSS/Atom documents; this adapter never fetches."""

    def __init__(
        self,
        source_id: str,
        source_name: str,
        *,
        max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
        max_items: int = DEFAULT_MAX_ITEMS,
    ) -> None:
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_id must be explicitly configured")
        if not isinstance(source_name, str) or not source_name.strip():
            raise ValueError("source_name must be explicitly configured")
        if isinstance(max_payload_bytes, bool) or not isinstance(max_payload_bytes, int) or max_payload_bytes <= 0:
            raise ValueError("max_payload_bytes must be a positive integer")
        if isinstance(max_items, bool) or not isinstance(max_items, int) or max_items <= 0:
            raise ValueError("max_items must be a positive integer")
        self.source_id = source_id
        self.source_name = source_name
        self.max_payload_bytes = max_payload_bytes
        self.max_items = max_items

    def parse(
        self,
        payload: object,
        *,
        collected_at: datetime,
    ) -> Iterable[NewsItem]:
        """Implement SourceAdapter and return first-seen unique source records."""

        result = self.parse_with_report(payload, collected_at=collected_at)
        return tuple(entry.item for entry in result.entries)

    def parse_with_report(
        self,
        payload: object,
        *,
        collected_at: datetime,
    ) -> FeedParseResult:
        """Parse bytes/text and retain canonical keys plus skip/dedup counts.

        Malformed/unsafe/unsupported/over-limit documents reject the whole feed.
        Items with missing or invalid required fields or URLs are skipped and
        counted. Invalid or timezone-naive publication dates become None.
        Among canonical duplicates, the first item in document order wins.
        """

        if (
            not isinstance(collected_at, datetime)
            or collected_at.tzinfo is None
            or collected_at.utcoffset() is None
        ):
            raise ValueError("collected_at must be timezone-aware")
        if isinstance(payload, bytes):
            payload_size = len(payload)
        elif isinstance(payload, str):
            try:
                payload_size = len(payload.encode("utf-8"))
            except UnicodeEncodeError as error:
                raise FeedParseError("Text payload is not valid Unicode") from error
        else:
            raise FeedParseError("Feed payload must be bytes or text")
        if payload_size > self.max_payload_bytes:
            raise FeedParseError("Feed exceeds the configured byte limit")

        root_kind = _preflight_xml(payload, self.max_items)
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as error:
            raise FeedParseError("Feed is not well-formed XML") from error

        if root_kind == "rss":
            channel = next(
                (
                    child
                    for child in root
                    if _expanded_name(child.tag) == ("", "channel")
                ),
                None,
            )
            if channel is None:
                raise FeedParseError("RSS 2.0 feed is missing its channel")
            source_items = [
                child
                for child in channel
                if _expanded_name(child.tag) == ("", "item")
            ]
            item_namespace = ""
            date_names = ("pubDate",)
            summary_names = ("description",)
        else:
            source_items = [
                child
                for child in root
                if _expanded_name(child.tag) == (ATOM_NAMESPACE, "entry")
            ]
            item_namespace = ATOM_NAMESPACE
            date_names = ("published",)
            summary_names = ("summary", "content")

        entries: list[FeedEntry] = []
        seen: set[str] = set()
        skipped_items = 0
        duplicates_removed = 0

        for source_item in source_items:
            try:
                title = _child_text(source_item, "title", item_namespace)
                original_url = self._item_url(source_item, root_kind)
                if not title or not original_url:
                    raise ValueError("item is missing a required title or URL")
                canonical_url = canonicalize_url(original_url)
                published_at = self._published_at(
                    source_item, item_namespace, root_kind, date_names
                )
                source_summary = self._summary(
                    source_item, item_namespace, summary_names
                )
                item = NewsItem(
                    title=title,
                    original_url=original_url,
                    source_id=self.source_id,
                    source_name=self.source_name,
                    collected_at=collected_at,
                    published_at=published_at,
                    source_summary=source_summary,
                )
            except (TypeError, ValueError):
                skipped_items += 1
                continue

            if canonical_url in seen:
                duplicates_removed += 1
                continue
            seen.add(canonical_url)
            entries.append(FeedEntry(item=item, canonical_url=canonical_url))

        return FeedParseResult(
            entries=tuple(entries),
            skipped_items=skipped_items,
            duplicates_removed=duplicates_removed,
        )

    @staticmethod
    def _item_url(source_item: ET.Element, root_kind: str) -> str | None:
        if root_kind == "rss":
            link = _child_xml_text(source_item, "link", "")
            return link.strip() if link else None

        for child in source_item:
            namespace, local_name = _expanded_name(child.tag)
            if namespace != ATOM_NAMESPACE or local_name != "link":
                continue
            if child.attrib.get("rel", "alternate") != "alternate":
                continue
            href = child.attrib.get("href")
            if href and href.strip():
                return href.strip()
            return None
        return None

    @staticmethod
    def _published_at(
        source_item: ET.Element,
        namespace: str,
        root_kind: str,
        date_names: tuple[str, ...],
    ) -> datetime | None:
        for name in date_names:
            value = _child_text(source_item, name, namespace)
            if value:
                if root_kind == "rss":
                    return _aware_rss_date(value)
                return _aware_atom_date(value)
        return None

    @staticmethod
    def _summary(
        source_item: ET.Element,
        namespace: str,
        summary_names: tuple[str, ...],
    ) -> str | None:
        for name in summary_names:
            summary = _child_text(source_item, name, namespace)
            if summary:
                return summary
        return None
