"""Small foreground-only daily scheduler boundary for the local MVP."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone, tzinfo
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


try:
    LOCAL_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
except ZoneInfoNotFoundError:
    # Vietnam uses UTC+07:00; retain the configured zone label without tzdata.
    LOCAL_ZONE = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")
LATE_GRACE_SECONDS = 30


def next_daily_run(now: datetime, daily_time: time, zone: tzinfo = LOCAL_ZONE) -> datetime:
    """Return the next strictly future daily slot in the selected timezone."""

    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if not isinstance(daily_time, time) or daily_time.tzinfo is not None:
        raise ValueError("daily_time must be a local wall-clock time without timezone")
    local_now = now.astimezone(zone)
    candidate = datetime.combine(local_now.date(), daily_time, tzinfo=zone)
    if candidate <= local_now:
        candidate += timedelta(days=1)
    return candidate


def run_foreground(
    daily_time: time,
    refresh: Callable[[datetime], object],
    *,
    now_fn: Callable[[], datetime] = lambda: datetime.now(LOCAL_ZONE),
    sleep_fn: Callable[[float], None],
    on_error: Callable[[Exception], None] = lambda error: None,
    max_runs: int | None = None,
) -> int:
    """Wait and call refresh serially; missed slots are skipped, never replayed.

    This function runs on its caller's foreground thread. A refresh must finish
    before another can begin. Slots missed by over the grace window are skipped.
    """

    if max_runs is not None and max_runs < 0:
        raise ValueError("max_runs must be non-negative or None")
    if max_runs == 0:
        return 0
    scheduled = next_daily_run(now_fn(), daily_time)
    completed = 0
    while max_runs is None or completed < max_runs:
        current = now_fn().astimezone(LOCAL_ZONE)
        delay = (scheduled - current).total_seconds()
        if delay > 0:
            sleep_fn(delay)
        actual = now_fn().astimezone(LOCAL_ZONE)
        if actual < scheduled:
            continue
        late_seconds = (actual - scheduled).total_seconds()
        if late_seconds > LATE_GRACE_SECONDS:
            scheduled = next_daily_run(actual, daily_time)
            continue
        try:
            refresh(actual)
        except Exception as error:
            on_error(error)
        completed += 1
        if max_runs is None or completed < max_runs:
            scheduled = next_daily_run(now_fn(), daily_time)
    return completed


def create_daily_scheduler(
    daily_time: time,
    refresh: Callable[[], object],
    *,
    scheduler_factory=None,
    trigger_factory=None,
    on_error: Callable[[Exception], None] = lambda error: None,
):
    """Build, but do not start, an APScheduler blocking daily scheduler.

    The caller must explicitly start it from a foreground process. In-memory
    scheduling means a stopped process never catches up on earlier slots.
    """

    if not isinstance(daily_time, time) or daily_time.tzinfo is not None:
        raise ValueError("daily_time must be a local wall-clock time without timezone")
    if scheduler_factory is None or trigger_factory is None:
        try:
            from apscheduler.schedulers.blocking import BlockingScheduler
            from apscheduler.triggers.cron import CronTrigger
        except ImportError as error:
            raise RuntimeError(
                "Foreground scheduling requires services/api/requirements-scheduler.txt"
            ) from error
        scheduler_factory = scheduler_factory or BlockingScheduler
        trigger_factory = trigger_factory or CronTrigger

    scheduler = scheduler_factory(timezone=LOCAL_ZONE)

    def guarded_refresh():
        try:
            return refresh()
        except Exception as error:
            on_error(error)
            return None

    trigger = trigger_factory(
        hour=daily_time.hour,
        minute=daily_time.minute,
        timezone=LOCAL_ZONE,
    )
    scheduler.add_job(
        guarded_refresh,
        trigger=trigger,
        id="intel-radar-daily-refresh",
        replace_existing=True,
        coalesce=True,
        misfire_grace_time=LATE_GRACE_SECONDS,
        max_instances=1,
    )
    return scheduler
