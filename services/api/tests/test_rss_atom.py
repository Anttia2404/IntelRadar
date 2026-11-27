"""Offline RSS/Atom, URL canonicalization, and safety boundary tests."""

import unittest
from datetime import datetime, timedelta, timezone

from intel_radar.sources.contracts import SourceAdapter
from intel_radar.sources.rss_atom import ATOM_NAMESPACE, FeedParseError, RSSAtomAdapter
from intel_radar.sources.url import URLValidationError, canonicalize_url


COLLECTED_AT = datetime(2026, 11, 26, 12, 0, tzinfo=timezone(timedelta(hours=7)))


def rss_feed(*items: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel><title>Fixture</title>'
        + "".join(items)
        + "</channel></rss>"
    )


def rss_item(
    title: str,
    link: str,
    *,
    pub_date: str | None = None,
    description: str | None = None,
) -> str:
    date = f"<pubDate>{pub_date}</pubDate>" if pub_date is not None else ""
    summary = (
        f"<description>{description}</description>"
        if description is not None
        else ""
    )
    return f"<item><title>{title}</title><link>{link}</link>{date}{summary}</item>"


def atom_feed(*entries: str) -> str:
    return (
        f'<feed xmlns="{ATOM_NAMESPACE}" xmlns:x="urn:fixture">'
        '<title>Fixture</title>'
        + "".join(entries)
        + "</feed>"
    )


def atom_entry(
    title: str,
    link: str,
    *,
    published: str | None = None,
    summary: str | None = None,
) -> str:
    date = f"<published>{published}</published>" if published is not None else ""
    body = f"<summary>{summary}</summary>" if summary is not None else ""
    return (
        "<entry>"
        f"<title>{title}</title>"
        f'<link rel="alternate" href="{link}" />'
        f"{date}{body}</entry>"
    )


class RSSAtomAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = RSSAtomAdapter("configured-id", "Configured Source")

    def test_is_source_adapter_and_parses_rss_bytes_in_document_order(self) -> None:
        payload = rss_feed(
            rss_item(
                "First",
                "https://EXAMPLE.test:443/story#top",
                pub_date="Thu, 26 Nov 2026 08:00:00 +0000",
            ),
            rss_item("Second", "https://example.test/second"),
        ).encode("utf-8")

        result = self.adapter.parse_with_report(payload, collected_at=COLLECTED_AT)

        self.assertIsInstance(self.adapter, SourceAdapter)
        self.assertEqual([entry.item.title for entry in result.entries], ["First", "Second"])
        self.assertEqual(result.entries[0].item.original_url, "https://EXAMPLE.test:443/story#top")
        self.assertEqual(result.entries[0].canonical_url, "https://example.test/story")
        self.assertEqual(
            result.entries[0].item.published_at,
            datetime(2026, 11, 26, 8, 0, tzinfo=timezone.utc),
        )
        self.assertIsNone(result.entries[1].item.published_at)
        self.assertEqual(result.entries[0].item.collected_at, COLLECTED_AT)

    def test_parses_atom_namespaced_text_and_timezone_in_text_payload(self) -> None:
        payload = atom_feed(
            atom_entry(
                "Atom story",
                "https://example.test/atom",
                published="2026-11-26T08:15:00+02:00",
                summary="A source summary",
            )
        )
        item = tuple(self.adapter.parse(payload, collected_at=COLLECTED_AT))[0]

        self.assertEqual(item.title, "Atom story")
        self.assertEqual(item.published_at.utcoffset(), timedelta(hours=2))
        self.assertEqual(item.source_summary, "A source summary")
        self.assertEqual(item.source_id, "configured-id")

    def test_rss_link_preserves_entity_looking_query_after_xml_unescape(self) -> None:
        xml_link = "https://example.test/search?q=1&amp;copy;=2"
        result = self.adapter.parse_with_report(
            rss_feed(rss_item("Query", xml_link)),
            collected_at=COLLECTED_AT,
        )

        self.assertEqual(
            result.entries[0].item.original_url,
            "https://example.test/search?q=1&copy;=2",
        )
        self.assertEqual(
            result.entries[0].canonical_url,
            "https://example.test/search?q=1&copy;=2",
        )
    def test_rss_summary_is_extracted_as_plain_text(self) -> None:
        result = self.adapter.parse_with_report(
            rss_feed(
                rss_item(
                    "Story",
                    "https://example.test/story",
                    description="&lt;p&gt;Read &amp; learn&lt;/p&gt;",
                )
            ),
            collected_at=COLLECTED_AT,
        )

        summary = result.entries[0].item.source_summary
        self.assertEqual(summary, "Read & learn")
        self.assertNotIn("<p>", summary)

    def test_item_with_missing_required_fields_or_unsafe_url_is_skipped(self) -> None:
        result = self.adapter.parse_with_report(
            rss_feed(
                "<item><title>No link</title></item>",
                rss_item("Credentials", "https://user:secret@example.test/a"),
                rss_item("Wrong scheme", "javascript:alert(1)"),
                rss_item("Good", "https://example.test/good"),
            ),
            collected_at=COLLECTED_AT,
        )

        self.assertEqual([entry.item.title for entry in result.entries], ["Good"])
        self.assertEqual(result.skipped_items, 3)

    def test_invalid_or_timezone_naive_published_dates_become_none(self) -> None:
        result = self.adapter.parse_with_report(
            rss_feed(
                rss_item("Bad", "https://example.test/bad", pub_date="not a date"),
                rss_item(
                    "Naive",
                    "https://example.test/naive",
                    pub_date="Thu, 26 Nov 2026 08:00:00",
                ),
            ),
            collected_at=COLLECTED_AT,
        )

        self.assertIsNone(result.entries[0].item.published_at)
        self.assertIsNone(result.entries[1].item.published_at)

    def test_first_canonical_duplicate_wins_and_counts_are_reported(self) -> None:
        result = self.adapter.parse_with_report(
            rss_feed(
                rss_item("First", "https://EXAMPLE.test:443/story#top"),
                rss_item("Duplicate", "https://example.test/story"),
                rss_item("Query one", "https://example.test/story?a=1&amp;b=2"),
                rss_item("Query order", "https://example.test/story?b=2&amp;a=1"),
                rss_item("Other scheme", "http://example.test/story"),
            ),
            collected_at=COLLECTED_AT,
        )

        self.assertEqual(
            [entry.item.title for entry in result.entries],
            ["First", "Query one", "Query order", "Other scheme"],
        )
        self.assertEqual(result.entries[0].item.original_url, "https://EXAMPLE.test:443/story#top")
        self.assertEqual(result.duplicates_removed, 1)
        self.assertEqual(result.skipped_items, 0)

    def test_malformed_document_rejects_whole_feed(self) -> None:
        with self.assertRaises(FeedParseError):
            tuple(self.adapter.parse("<rss><channel>", collected_at=COLLECTED_AT))

    def test_dtd_and_entity_declarations_are_rejected(self) -> None:
        unsafe = (
            '<!DOCTYPE rss [<!ENTITY x "expanded">]>'
            '<rss version="2.0"><channel><item><title>&x;</title></item>'
            "</channel></rss>"
        )
        with self.assertRaises(FeedParseError):
            tuple(self.adapter.parse(unsafe, collected_at=COLLECTED_AT))

    def test_external_entity_document_is_rejected_without_fetching(self) -> None:
        unsafe = (
            '<!DOCTYPE rss SYSTEM "file:///not-read">'
            '<rss version="2.0"><channel /></rss>'
        )
        with self.assertRaises(FeedParseError):
            tuple(self.adapter.parse(unsafe, collected_at=COLLECTED_AT))

    def test_feed_byte_and_item_limits_reject_the_whole_feed(self) -> None:
        small_payload_adapter = RSSAtomAdapter("id", "Source", max_payload_bytes=20)
        with self.assertRaises(FeedParseError):
            tuple(small_payload_adapter.parse(rss_feed(), collected_at=COLLECTED_AT))

        one_item_adapter = RSSAtomAdapter("id", "Source", max_items=1)
        two_items = rss_feed(
            rss_item("One", "https://example.test/1"),
            rss_item("Two", "https://example.test/2"),
        )
        with self.assertRaises(FeedParseError):
            tuple(one_item_adapter.parse(two_items, collected_at=COLLECTED_AT))

    def test_naive_collection_timestamp_is_rejected_even_for_empty_feed(self) -> None:
        with self.assertRaises(ValueError):
            tuple(
                self.adapter.parse(
                    rss_feed(), collected_at=datetime(2026, 11, 26, 12, 0)
                )
            )


class URLCanonicalizationTests(unittest.TestCase):
    def test_only_conservative_equivalences_are_canonicalized(self) -> None:
        self.assertEqual(
            canonicalize_url("HTTPS://EXAMPLE.TEST:443#part"),
            "https://example.test/",
        )
        self.assertNotEqual(
            canonicalize_url("http://example.test/story"),
            canonicalize_url("https://example.test/story"),
        )
        self.assertNotEqual(
            canonicalize_url("https://example.test/story?a=1&b=2"),
            canonicalize_url("https://example.test/story?b=2&a=1"),
        )
        self.assertNotEqual(
            canonicalize_url("https://example.test/Story"),
            canonicalize_url("https://example.test/story"),
        )
        self.assertEqual(
            canonicalize_url("https://example.test/story?"),
            "https://example.test/story?",
        )

    def test_rejects_unsafe_or_malformed_urls(self) -> None:
        for url in (
            "javascript:alert(1)",
            "ftp://example.test/file",
            "https:///missing-host",
            "https://user:secret@example.test/path",
            "https://example.test:bad/path",
            "https://example.test/%GG",
            "https://example.test/a b",
            "https://example.test" + chr(92) + "path",
        ):
            with self.subTest(url=url), self.assertRaises(URLValidationError):
                canonicalize_url(url)


if __name__ == "__main__":
    unittest.main()
