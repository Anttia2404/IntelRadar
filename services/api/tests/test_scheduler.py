import unittest
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from intel_radar.models import NewsItem
from intel_radar.scheduler import LOCAL_ZONE, next_daily_run, run_foreground
from intel_radar.scheduler_cli import main
from intel_radar.sources.public_fetch import PUBLIC_SOURCES
from intel_radar.sources.public_update import update_public_sources
from intel_radar.store import SQLiteNewsStore


class FakeClock:
    def __init__(self, current):
        self.current = current
        self.sleeps = []
        self.late_by = 0

    def now(self):
        return self.current

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.current += timedelta(seconds=seconds + self.late_by)
        self.late_by = 0


class FakeResponse:
    status = 429
    headers = {"Retry-After": "20"}

    def close(self):
        pass


class FakeTransport:
    def __init__(self):
        self.urls = []

    def open(self, request, *, timeout):
        self.urls.append(request.full_url)
        return FakeResponse()


class SchedulerTests(unittest.TestCase):
    def test_next_daily_slot_uses_vietnam_wall_time_boundary_and_is_strictly_future(self):
        before_eight = datetime(2026, 11, 26, 0, 59, tzinfo=timezone.utc)
        exactly_eight = datetime(2026, 11, 26, 1, 0, tzinfo=timezone.utc)
        today = next_daily_run(before_eight, time(8, 0))
        tomorrow = next_daily_run(exactly_eight, time(8, 0))
        self.assertEqual(today, datetime(2026, 11, 26, 8, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))
        self.assertEqual(tomorrow, datetime(2026, 11, 27, 8, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))
        self.assertEqual(getattr(today.tzinfo, "key", today.tzname()), "Asia/Ho_Chi_Minh")
        self.assertEqual(today.utcoffset(), timedelta(hours=7))

    def test_foreground_runs_once_on_each_daily_slot(self):
        clock = FakeClock(datetime(2026, 11, 26, 7, 59, tzinfo=LOCAL_ZONE))
        runs = []
        busy = False
        def refresh(at):
            nonlocal busy
            self.assertFalse(busy)
            busy = True
            runs.append(at)
            busy = False
        completed = run_foreground(time(8, 0), refresh, now_fn=clock.now,
                                   sleep_fn=clock.sleep, max_runs=3)
        self.assertEqual(completed, 3)
        self.assertEqual([value.date().isoformat() for value in runs],
                         ["2026-11-26", "2026-11-27", "2026-11-28"])
        self.assertEqual([value.time().isoformat(timespec="minutes") for value in runs],
                         ["08:00", "08:00", "08:00"])

    def test_missed_slot_beyond_grace_is_skipped_without_catch_up(self):
        clock = FakeClock(datetime(2026, 11, 26, 7, 59, tzinfo=LOCAL_ZONE))
        clock.late_by = 300
        runs = []
        run_foreground(time(8, 0), runs.append, now_fn=clock.now,
                       sleep_fn=clock.sleep, max_runs=1)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].date().isoformat(), "2026-11-27")

    def test_refresh_exception_is_reported_and_next_attempt_waits_until_next_day(self):
        clock = FakeClock(datetime(2026, 11, 26, 7, 59, tzinfo=LOCAL_ZONE))
        runs = []
        errors = []
        def refresh(at):
            runs.append(at)
            if len(runs) == 1:
                raise RuntimeError("simulated source failure")
        run_foreground(time(8, 0), refresh, now_fn=clock.now,
                       sleep_fn=clock.sleep, on_error=errors.append, max_runs=2)
        self.assertEqual(len(errors), 1)
        self.assertEqual([run.date().isoformat() for run in runs],
                         ["2026-11-26", "2026-11-27"])

    def test_scheduled_rate_limit_does_not_open_store_or_remove_saved_records(self):
        store = SQLiteNewsStore.in_memory()
        item = NewsItem(
            title="Already saved", original_url="https://example.test/keep",
            source_id="python-blog", source_name="Python Blog",
            collected_at=datetime(2026, 11, 25, 8, 0, tzinfo=LOCAL_ZONE),
            published_at=None, source_summary="Source text",
        )
        store.save_items((item,))
        transport = FakeTransport()
        store_factory_calls = []
        def refresh(at):
            result = update_public_sources(
                ["python-blog"], collected_at=at, transport=transport,
                store_factory=lambda: store_factory_calls.append(True),
            )
            self.assertEqual(result[0].state, "failed")
        clock = FakeClock(datetime(2026, 11, 26, 7, 59, tzinfo=LOCAL_ZONE))
        run_foreground(time(8, 0), refresh, now_fn=clock.now,
                       sleep_fn=clock.sleep, max_runs=1)
        self.assertEqual(store_factory_calls, [])
        self.assertEqual(store.count(), 1)
        self.assertEqual(store.list_items()[0].original_url, item.original_url)
        self.assertEqual(transport.urls, [PUBLIC_SOURCES["python-blog"].url])
        store.close()

    def test_cli_dry_run_and_simulation_never_call_refresh(self):
        clock = FakeClock(datetime(2026, 11, 26, 0, 0, tzinfo=timezone.utc))
        outputs = []
        def forbidden(_at):
            raise AssertionError("dry-run must not refresh")
        self.assertEqual(main([], now_fn=clock.now, refresh=forbidden, output=outputs.append), 0)
        self.assertEqual(outputs[-1]["mode"], "dry-run")
        self.assertEqual(outputs[-1]["next_run"], "2026-11-26T08:00:00+07:00")
        self.assertEqual(main(["--simulate"], now_fn=clock.now, refresh=forbidden,
                              output=outputs.append), 0)
        self.assertEqual(outputs[-1]["mode"], "simulation")
        self.assertFalse(outputs[-1]["network"])
        self.assertFalse(outputs[-1]["store_write"])


if __name__ == "__main__":
    unittest.main()
