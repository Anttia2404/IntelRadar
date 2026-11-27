"""Offline parser for GitHub REST List releases response JSON.

This module never calls GitHub. Owner/repository identity is configured by the
caller, and source links are derived on github.com rather than trusted from
payload html_url values.
"""

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable
from urllib.parse import quote

from ..models import NewsItem
from .contracts import SourceAdapter


DEFAULT_MAX_PAYLOAD_BYTES = 1_048_576
DEFAULT_MAX_RELEASES = 500
_OWNER_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z")
_REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")


class GitHubReleaseParseError(ValueError):
    """Raised for an invalid or oversized release response document."""


@dataclass(frozen=True, slots=True)
class GitHubReleaseParseResult:
    items: tuple[NewsItem, ...]
    drafts_skipped: int
    prereleases_skipped: int
    invalid_releases_skipped: int


def _aware_datetime(value: str | None) -> datetime | None:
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


class GitHubReleaseAdapter:
    """Parse a local JSON payload for one configured public repository."""

    def __init__(
        self,
        owner: str,
        repo: str,
        *,
        source_id: str | None = None,
        include_prereleases: bool = False,
        max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
        max_releases: int = DEFAULT_MAX_RELEASES,
    ) -> None:
        if not isinstance(owner, str) or not _OWNER_PATTERN.fullmatch(owner):
            raise ValueError("owner must be a valid GitHub owner name")
        if (
            not isinstance(repo, str)
            or not _REPOSITORY_PATTERN.fullmatch(repo)
            or repo in {".", ".."}
        ):
            raise ValueError("repo must be a valid GitHub repository name")
        if type(include_prereleases) is not bool:
            raise ValueError("include_prereleases must be a bool")
        if source_id is not None and (not isinstance(source_id, str) or not source_id.strip()):
            raise ValueError("source_id must be a non-empty string when provided")
        if (
            isinstance(max_payload_bytes, bool)
            or not isinstance(max_payload_bytes, int)
            or max_payload_bytes <= 0
        ):
            raise ValueError("max_payload_bytes must be a positive integer")
        if (
            isinstance(max_releases, bool)
            or not isinstance(max_releases, int)
            or max_releases <= 0
        ):
            raise ValueError("max_releases must be a positive integer")

        self.owner = owner
        self.repo = repo
        self.include_prereleases = include_prereleases
        self.max_payload_bytes = max_payload_bytes
        self.max_releases = max_releases
        self.source_id = source_id if source_id is not None else f"github:{owner}/{repo}"
        self.source_name = f"GitHub: {owner}/{repo}"

    def parse(
        self,
        payload: object,
        *,
        collected_at: datetime,
    ) -> Iterable[NewsItem]:
        return self.parse_with_report(payload, collected_at=collected_at).items

    def parse_with_report(
        self,
        payload: object,
        *,
        collected_at: datetime,
    ) -> GitHubReleaseParseResult:
        """Parse bytes/text; invalid documents fail, invalid releases are counted."""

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
                raise GitHubReleaseParseError("Text payload is not valid Unicode") from error
        else:
            raise GitHubReleaseParseError("Release payload must be bytes or text")
        if payload_size > self.max_payload_bytes:
            raise GitHubReleaseParseError("Release payload exceeds the byte limit")

        try:
            document = json.loads(payload)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise GitHubReleaseParseError("Release payload is not valid JSON") from error
        if not isinstance(document, list):
            raise GitHubReleaseParseError("Release payload must be a JSON array")
        if len(document) > self.max_releases:
            raise GitHubReleaseParseError("Release payload exceeds the release count limit")

        items: list[NewsItem] = []
        drafts_skipped = 0
        prereleases_skipped = 0
        invalid_releases_skipped = 0

        for release in document:
            if not isinstance(release, dict):
                invalid_releases_skipped += 1
                continue
            draft = release.get("draft")
            prerelease = release.get("prerelease")
            if type(draft) is not bool or type(prerelease) is not bool:
                invalid_releases_skipped += 1
                continue
            if draft:
                drafts_skipped += 1
                continue
            if prerelease and not self.include_prereleases:
                prereleases_skipped += 1
                continue

            tag_name = release.get("tag_name")
            name = release.get("name")
            body = release.get("body")
            published_text = release.get("published_at")
            if (
                not isinstance(tag_name, str)
                or not tag_name
                or tag_name != tag_name.strip()
                or (name is not None and not isinstance(name, str))
                or (body is not None and not isinstance(body, str))
                or (published_text is not None and not isinstance(published_text, str))
            ):
                invalid_releases_skipped += 1
                continue

            title = name.strip() if isinstance(name, str) and name.strip() else tag_name
            source_summary = body if isinstance(body, str) and body.strip() else None
            release_url = (
                f"https://github.com/{self.owner}/{self.repo}/releases/tag/"
                f"{quote(tag_name, safe='')}"
            )
            items.append(
                NewsItem(
                    title=title,
                    original_url=release_url,
                    source_id=self.source_id,
                    source_name=self.source_name,
                    collected_at=collected_at,
                    published_at=_aware_datetime(published_text),
                    source_summary=source_summary,
                )
            )

        return GitHubReleaseParseResult(
            items=tuple(items),
            drafts_skipped=drafts_skipped,
            prereleases_skipped=prereleases_skipped,
            invalid_releases_skipped=invalid_releases_skipped,
        )
