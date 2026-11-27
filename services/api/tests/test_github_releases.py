"""Offline tests for GitHub REST List releases response parsing."""

import json
import unittest
from datetime import datetime, timedelta, timezone

from intel_radar.sources.contracts import SourceAdapter
from intel_radar.sources.github_releases import (
    GitHubReleaseAdapter,
    GitHubReleaseParseError,
)


COLLECTED_AT = datetime(2026, 11, 26, 9, 0, tzinfo=timezone(timedelta(hours=7)))


def release(
    *,
    tag: str = "v1.0",
    name: str | None = "Release 1",
    draft: bool = False,
    prerelease: bool = False,
    published_at: str | None = "2026-11-25T18:00:00Z",
    body: str | None = "Source release notes",
    html_url: str = "https://example.invalid/not-trusted",
) -> dict[str, object]:
    return {
        "tag_name": tag,
        "name": name,
        "draft": draft,
        "prerelease": prerelease,
        "published_at": published_at,
        "body": body,
        "html_url": html_url,
        "assets": [{"name": "not-downloaded.zip"}],
    }


class GitHubReleaseAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = GitHubReleaseAdapter("octo", "radar")

    def test_adapter_contract_source_identity_and_trusted_release_url(self) -> None:
        result = self.adapter.parse_with_report(
            json.dumps([release(tag="v1/release")]).encode("utf-8"),
            collected_at=COLLECTED_AT,
        )

        self.assertIsInstance(self.adapter, SourceAdapter)
        self.assertEqual(len(result.items), 1)
        item = result.items[0]
        self.assertEqual(item.title, "Release 1")
        self.assertEqual(item.source_id, "github:octo/radar")
        self.assertEqual(item.source_name, "GitHub: octo/radar")
        self.assertEqual(
            item.original_url,
            "https://github.com/octo/radar/releases/tag/v1%2Frelease",
        )
        self.assertEqual(item.source_summary, "Source release notes")
        self.assertEqual(item.published_at, datetime(2026, 11, 25, 18, 0, tzinfo=timezone.utc))
        self.assertEqual(item.collected_at, COLLECTED_AT)

    def test_uses_tag_when_release_name_is_empty(self) -> None:
        item = tuple(
            self.adapter.parse(
                json.dumps([release(tag="v2", name="")]),
                collected_at=COLLECTED_AT,
            )
        )[0]

        self.assertEqual(item.title, "v2")

    def test_empty_payload_is_valid_and_drafts_are_always_excluded(self) -> None:
        result = self.adapter.parse_with_report(
            "[]", collected_at=COLLECTED_AT
        )
        draft_result = self.adapter.parse_with_report(
            json.dumps([release(draft=True)]),
            collected_at=COLLECTED_AT,
        )

        self.assertEqual(result.items, ())
        self.assertEqual(draft_result.items, ())
        self.assertEqual(draft_result.drafts_skipped, 1)

    def test_prereleases_are_excluded_by_default_and_opt_in_is_explicit(self) -> None:
        payload = json.dumps([release(tag="v-next", prerelease=True)])

        default_result = self.adapter.parse_with_report(
            payload, collected_at=COLLECTED_AT
        )
        opt_in_result = GitHubReleaseAdapter(
            "octo", "radar", include_prereleases=True
        ).parse_with_report(payload, collected_at=COLLECTED_AT)

        self.assertEqual(default_result.items, ())
        self.assertEqual(default_result.prereleases_skipped, 1)
        self.assertEqual(len(opt_in_result.items), 1)

    def test_invalid_releases_are_skipped_and_counted(self) -> None:
        payload = json.dumps(
            [
                {"tag_name": "missing-flags"},
                release(tag=""),
                42,
                release(tag="good", name=None, body=None, published_at=None),
            ]
        )

        result = self.adapter.parse_with_report(
            payload, collected_at=COLLECTED_AT
        )

        self.assertEqual(len(result.items), 1)
        self.assertEqual(result.items[0].title, "good")
        self.assertIsNone(result.items[0].source_summary)
        self.assertIsNone(result.items[0].published_at)
        self.assertEqual(result.invalid_releases_skipped, 3)

    def test_timezone_less_publication_date_is_not_assigned_a_timezone(self) -> None:
        item = tuple(
            self.adapter.parse(
                json.dumps([release(published_at="2026-11-25T18:00:00")]),
                collected_at=COLLECTED_AT,
            )
        )[0]

        self.assertIsNone(item.published_at)

    def test_rejects_bad_json_wrong_shape_oversize_and_excess_count(self) -> None:
        with self.assertRaises(GitHubReleaseParseError):
            self.adapter.parse("{", collected_at=COLLECTED_AT)
        with self.assertRaises(GitHubReleaseParseError):
            self.adapter.parse('{"tag_name":"v1"}', collected_at=COLLECTED_AT)
        with self.assertRaises(GitHubReleaseParseError):
            GitHubReleaseAdapter(
                "octo", "radar", max_payload_bytes=2
            ).parse("[] ", collected_at=COLLECTED_AT)
        with self.assertRaises(GitHubReleaseParseError):
            GitHubReleaseAdapter(
                "octo", "radar", max_releases=1
            ).parse("[{},{}]", collected_at=COLLECTED_AT)

    def test_rejects_invalid_owner_or_repository_configuration(self) -> None:
        with self.assertRaises(ValueError):
            GitHubReleaseAdapter("octo/other", "radar")
        with self.assertRaises(ValueError):
            GitHubReleaseAdapter("octo", "../radar")


if __name__ == "__main__":
    unittest.main()
