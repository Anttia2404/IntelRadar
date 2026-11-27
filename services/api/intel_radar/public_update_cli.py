"""Explicit CLI for manually refreshing fixed public sources."""

import argparse
import json
import sys
from datetime import datetime

from .cli import _parse_collected_at
from .sources.public_fetch import PUBLIC_SOURCES
from .sources.public_update import update_public_sources


def main(argv: list[str] | None = None, *, transport=None, store_factory=None) -> int:
    parser = argparse.ArgumentParser(
        description="Manually fetch selected sources from Intel Radar's fixed HTTPS allowlist."
    )
    parser.add_argument(
        "--collected-at",
        help="ISO-8601 timestamp with timezone (default: current local time with UTC offset)",
    )
    parser.add_argument(
        "--source",
        action="append",
        choices=tuple(PUBLIC_SOURCES),
        help="Allowlisted source ID; repeat to select several (default: all three)",
    )
    parser.add_argument(
        "--include-prereleases",
        action="store_true",
        help="Include GitHub prereleases; drafts remain excluded",
    )
    args = parser.parse_args(argv)
    try:
        collected_at = (
            _parse_collected_at(args.collected_at)
            if args.collected_at
            else datetime.now().astimezone()
        )
        selected = args.source or tuple(PUBLIC_SOURCES)
        kwargs = {}
        if transport is not None:
            kwargs["transport"] = transport
        if store_factory is not None:
            kwargs["store_factory"] = store_factory
        updates = update_public_sources(
            selected,
            collected_at=collected_at,
            include_prereleases=args.include_prereleases,
            **kwargs,
        )
    except (ValueError, TypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    report = {
        "results": [
            {
                "source_id": result.source_id,
                "status": result.state,
                "fetched": result.fetched_count,
                "saved": result.saved_count,
                "message": result.message,
            }
            for result in updates
        ],
        "saved_total": sum(result.saved_count for result in updates),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    failures = sum(result.state == "failed" for result in updates)
    if failures == 0:
        return 0
    if failures == len(updates):
        return 2
    return 1
