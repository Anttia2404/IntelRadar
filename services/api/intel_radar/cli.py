"""Offline local-file CLI for Intel Radar source records and views."""

import argparse
import json
import os
import stat
import sys
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .briefing import build_daily_briefing
from .feed import FeedResult, build_feed
from .models import NewsItem
from .sources.github_releases import GitHubReleaseAdapter
from .sources.rss_atom import ATOM_NAMESPACE, RSSAtomAdapter


MAX_LOCAL_INPUT_BYTES = 1_048_576
PROJECT_ROOT = Path(__file__).absolute().parents[3]


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    attributes = getattr(file_stat, "st_file_attributes", 0)
    return stat.S_ISLNK(file_stat.st_mode) or bool(attributes & reparse_flag)


def read_workspace_file(input_path: str, *, project_root: Path = PROJECT_ROOT) -> bytes:
    """Read one bounded regular file under root without traversing reparse points."""

    root = Path(os.path.abspath(os.fspath(project_root)))
    candidate_text = os.fspath(input_path)
    if not isinstance(candidate_text, str) or not candidate_text:
        raise ValueError("input path must be non-empty")
    candidate = Path(
        os.path.abspath(
            candidate_text
            if os.path.isabs(candidate_text)
            else os.path.join(root, candidate_text)
        )
    )
    try:
        if os.path.commonpath((str(root), str(candidate))) != str(root):
            raise ValueError("input file must be inside the project workspace")
    except ValueError as error:
        if "inside the project workspace" in str(error):
            raise
        raise ValueError("input file must be inside the project workspace") from error

    try:
        root_stat = os.lstat(root)
    except OSError as error:
        raise ValueError("project workspace is unavailable") from error
    if _is_reparse_point(root_stat) or not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("project workspace must be a real directory")

    relative_parts = Path(os.path.relpath(candidate, root)).parts
    if not relative_parts:
        raise ValueError("input path must identify a file")
    current = root
    file_stat: os.stat_result | None = None
    for index, part in enumerate(relative_parts):
        current = current / part
        try:
            current_stat = os.lstat(current)
        except OSError as error:
            raise ValueError("input file does not exist inside the project workspace") from error
        if _is_reparse_point(current_stat):
            raise ValueError("input path may not traverse a symlink or reparse point")
        is_last = index == len(relative_parts) - 1
        if not is_last and not stat.S_ISDIR(current_stat.st_mode):
            raise ValueError("input path contains a non-directory component")
        if is_last:
            file_stat = current_stat

    if file_stat is None or not stat.S_ISREG(file_stat.st_mode):
        raise ValueError("input path must be a regular file")
    if file_stat.st_size > MAX_LOCAL_INPUT_BYTES:
        raise ValueError("input file exceeds the 1 MiB size limit")
    try:
        with candidate.open("rb") as input_file:
            payload = input_file.read(MAX_LOCAL_INPUT_BYTES + 1)
    except OSError as error:
        raise ValueError("input file could not be read") from error
    if len(payload) > MAX_LOCAL_INPUT_BYTES:
        raise ValueError("input file exceeds the 1 MiB size limit")
    return payload


def _parse_collected_at(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError as error:
        raise ValueError("collected-at must be an ISO-8601 datetime with timezone") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("collected-at must include a timezone, for example +07:00")
    return parsed


def _parse_timezone(value: str) -> tzinfo:
    if value in {"UTC", "Z"}:
        return timezone.utc
    if len(value) == 6 and value[0] in {"+", "-"} and value[3] == ":":
        try:
            hours = int(value[1:3])
            minutes = int(value[4:6])
        except ValueError as error:
            raise ValueError("timezone offset must use +HH:MM or -HH:MM") from error
        if hours > 23 or minutes > 59:
            raise ValueError("timezone offset is outside the supported range")
        offset = timedelta(hours=hours, minutes=minutes)
        if value[0] == "-":
            offset = -offset
        return timezone(offset, name=value)
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError(
            f"timezone {value!r} is unavailable locally; use UTC, an offset such as +07:00, "
            "or an installed IANA timezone"
        ) from error


def _serialize_item(item: NewsItem, canonical_url: str | None = None) -> dict[str, object]:
    return {
        "title": item.title,
        "source_id": item.source_id,
        "source_name": item.source_name,
        "original_url": item.original_url,
        "canonical_url": canonical_url,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "collected_at": item.collected_at.isoformat(),
        "source_summary": item.source_summary,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Parse source files already present inside this workspace; no network access."
    )
    parser.add_argument("--input", required=True, help="Input file path under the project workspace")
    parser.add_argument(
        "--format",
        required=True,
        choices=("rss", "atom", "github-releases"),
        help="Explicit input format",
    )
    parser.add_argument(
        "--mode",
        choices=("feed", "watchlist", "briefing"),
        default="feed",
    )
    parser.add_argument("--collected-at", required=True, help="ISO-8601 timestamp with timezone")
    parser.add_argument("--source-id", help="Required for RSS/Atom")
    parser.add_argument("--source-name", help="Required for RSS/Atom")
    parser.add_argument("--owner", help="Required for github-releases")
    parser.add_argument("--repo", help="Required for github-releases")
    parser.add_argument(
        "--include-prereleases",
        action="store_true",
        help="Include GitHub prereleases; drafts are always excluded",
    )
    parser.add_argument("--keyword", action="append", default=[], help="Watchlist keyword; repeatable")
    parser.add_argument("--day", help="Local briefing day, YYYY-MM-DD")
    parser.add_argument("--timezone", help="Briefing timezone: UTC, offset, or installed IANA name")
    return parser


def _load_items(args: argparse.Namespace, payload: bytes, collected_at: datetime) -> tuple[NewsItem, ...]:
    if args.format in {"rss", "atom"}:
        if not args.source_id or not args.source_name:
            raise ValueError("--source-id and --source-name are required for RSS/Atom")
        adapter = RSSAtomAdapter(args.source_id, args.source_name)
    else:
        if not args.owner or not args.repo:
            raise ValueError("--owner and --repo are required for github-releases")
        adapter = GitHubReleaseAdapter(
            args.owner,
            args.repo,
            include_prereleases=args.include_prereleases,
        )
    items = tuple(adapter.parse(payload, collected_at=collected_at))
    if args.format in {"rss", "atom"}:
        root = ET.fromstring(payload)
        expected_root = "rss" if args.format == "rss" else "{" + ATOM_NAMESPACE + "}feed"
        if root.tag != expected_root:
            raise ValueError(f"input XML root does not match --format {args.format}")
    return items


def _render(args: argparse.Namespace, feed: FeedResult) -> dict[str, object]:
    if args.mode == "feed":
        return {
            "mode": "feed",
            "items": [
                _serialize_item(entry.item, entry.canonical_url)
                for entry in feed.entries
            ],
            "duplicates_removed": feed.duplicates_removed,
            "invalid_urls_skipped": feed.invalid_urls_skipped,
        }
    if args.mode == "watchlist":
        from .watchlist import filter_by_keywords

        matches = filter_by_keywords(feed.items, args.keyword)
        return {
            "mode": "watchlist",
            "keywords": args.keyword,
            "items": [_serialize_item(item) for item in matches],
        }

    try:
        briefing_day = date.fromisoformat(args.day)
    except ValueError as error:
        raise ValueError("--day must use YYYY-MM-DD") from error
    zone = _parse_timezone(args.timezone)
    briefing = build_daily_briefing(
        feed.items,
        day=briefing_day,
        timezone=zone,
    )
    return {
        "mode": "briefing",
        "day": briefing.day.isoformat(),
        "timezone": briefing.timezone_name,
        "entries": [
            {
                "title": entry.title,
                "source_id": entry.source_id,
                "source_name": entry.source_name,
                "original_url": entry.original_url,
                "published_at": entry.published_at.isoformat() if entry.published_at else None,
                "collected_at": entry.collected_at.isoformat(),
                "source_summary": entry.source_summary,
            }
            for entry in briefing.entries
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.mode == "watchlist" and not args.keyword:
            raise ValueError("watchlist mode requires at least one --keyword")
        if args.mode == "briefing" and (not args.day or not args.timezone):
            raise ValueError("briefing mode requires --day and --timezone")
        if args.format in {"rss", "atom"} and (not args.source_id or not args.source_name):
            raise ValueError("--source-id and --source-name are required for RSS/Atom")
        if args.format == "github-releases" and (not args.owner or not args.repo):
            raise ValueError("--owner and --repo are required for github-releases")
        if args.include_prereleases and args.format != "github-releases":
            raise ValueError("--include-prereleases is only valid for github-releases")

        collected_at = _parse_collected_at(args.collected_at)
        payload = read_workspace_file(args.input)
        items = _load_items(args, payload, collected_at)
        output = _render(args, build_feed(items))
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError) as error:
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
        print(f"error: {error}", file=sys.stderr)
        return 2
