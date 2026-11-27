"""Dry-run and explicit foreground scheduler entry point."""

import argparse
import json
import sys
from datetime import datetime, time

from .scheduler import LOCAL_ZONE, create_daily_scheduler, next_daily_run
from .sources.public_fetch import PUBLIC_SOURCES
from .sources.public_update import update_public_sources


def _parse_time(value: str) -> time:
    try:
        parsed = time.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("use HH:MM local time, for example 08:00") from error
    if parsed.tzinfo is not None or parsed.second or parsed.microsecond:
        raise argparse.ArgumentTypeError("use HH:MM local time, for example 08:00")
    return parsed


def main(argv: list[str] | None = None, *, now_fn=None, sleep_fn=None, refresh=None,
         output=None, scheduler_factory=None, trigger_factory=None) -> int:
    parser = argparse.ArgumentParser(
        description="Foreground-only daily schedule; default is a dry-run that prints the next slot."
    )
    parser.add_argument("--at", type=_parse_time, default=time(8, 0), metavar="HH:MM",
                        help="Daily time in Asia/Ho_Chi_Minh (default: 08:00)")
    parser.add_argument("--simulate", action="store_true",
                        help="Report one simulated due run using no network or store")
    parser.add_argument("--foreground", action="store_true",
                        help="Keep this terminal process running; stop with Ctrl+C")
    parser.add_argument("--live", action="store_true",
                        help="Allow real refresh from the fixed public HTTPS allowlist")
    args = parser.parse_args(argv)
    if args.simulate and (args.foreground or args.live):
        parser.error("--simulate cannot be combined with --foreground or --live")
    if args.foreground != args.live:
        parser.error("live scheduling requires both --foreground and explicit --live")

    clock = now_fn or (lambda: datetime.now(LOCAL_ZONE))
    out = output or (lambda value: print(json.dumps(value, ensure_ascii=False)))
    now = clock().astimezone(LOCAL_ZONE)
    next_run = next_daily_run(now, args.at)
    if args.simulate:
        out({"mode": "simulation", "timezone": "Asia/Ho_Chi_Minh",
             "scheduled_at": next_run.isoformat(), "network": False, "store_write": False,
             "result": "simulated; no source data fetched or saved"})
        return 0
    if not args.foreground:
        out({"mode": "dry-run", "timezone": "Asia/Ho_Chi_Minh",
             "next_run": next_run.isoformat(), "refresh_enabled": False})
        return 0
    out({"mode": "foreground", "timezone": "Asia/Ho_Chi_Minh",
         "next_run": next_run.isoformat(), "live_refresh_enabled": True,
         "message": "Press Ctrl+C to stop"})

    def live_refresh(collected_at: datetime) -> object:
        results = update_public_sources(tuple(PUBLIC_SOURCES), collected_at=collected_at)
        out({"mode": "live-refresh", "collected_at": collected_at.isoformat(),
             "results": [{"source_id": result.source_id, "status": result.state,
                          "fetched": result.fetched_count, "saved": result.saved_count,
                          "message": result.message} for result in results]})
        return results

    def do_refresh() -> object:
        return (refresh or live_refresh)(clock().astimezone(LOCAL_ZONE))

    try:
        scheduler = create_daily_scheduler(
            args.at,
            do_refresh,
            scheduler_factory=scheduler_factory,
            trigger_factory=trigger_factory,
            on_error=lambda error: out({"mode": "live-refresh", "status": "failed",
                                        "error": type(error).__name__}),
        )
        scheduler.start()
    except KeyboardInterrupt:
        out({"mode": "stopped", "message": "Stopped by Ctrl+C"})
    finally:
        if "scheduler" in locals():
            try:
                scheduler.shutdown(wait=False)
            except (RuntimeError, AttributeError):
                pass
    return 0
