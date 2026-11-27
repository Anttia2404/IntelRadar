import unittest
from datetime import datetime, time, timezone

from intel_radar.scheduler import LOCAL_ZONE, create_daily_scheduler
from intel_radar.scheduler_cli import main


class FakeScheduler:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.jobs = []
        self.started = False
        self.stopped = False

    def add_job(self, callback, **kwargs):
        self.jobs.append((callback, kwargs))

    def start(self):
        self.started = True
        self.jobs[0][0]()

    def shutdown(self, wait=False):
        self.stopped = True


class APSchedulerAdapterTests(unittest.TestCase):
    def test_dry_run_never_constructs_or_starts_scheduler(self):
        outputs = []
        def forbidden(**kwargs):
            raise AssertionError("dry-run must not construct scheduler")
        now = lambda: datetime(2026, 11, 26, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(main([], now_fn=now, scheduler_factory=forbidden,
                              output=outputs.append), 0)
        self.assertEqual(outputs[0]["mode"], "dry-run")

    def test_adapter_configures_single_coalesced_foreground_job_and_reports_errors(self):
        errors = []
        made = {}
        def factory(**kwargs):
            made["scheduler"] = FakeScheduler(**kwargs)
            return made["scheduler"]
        def trigger_factory(**kwargs):
            made["trigger"] = kwargs
            return "daily-trigger"
        scheduler = create_daily_scheduler(
            time(8, 15), lambda: (_ for _ in ()).throw(ValueError("private detail")),
            scheduler_factory=factory, trigger_factory=trigger_factory,
            on_error=errors.append,
        )
        self.assertEqual(scheduler.kwargs, {"timezone": LOCAL_ZONE})
        self.assertEqual(made["trigger"], {"hour": 8, "minute": 15, "timezone": LOCAL_ZONE})
        callback, job = scheduler.jobs[0]
        self.assertEqual(job["id"], "intel-radar-daily-refresh")
        self.assertTrue(job["replace_existing"])
        self.assertTrue(job["coalesce"])
        self.assertEqual(job["max_instances"], 1)
        self.assertEqual(job["misfire_grace_time"], 30)
        self.assertIsNone(callback())
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ValueError)

    def test_explicit_live_cli_starts_then_stops_scheduler_and_passes_local_timestamp(self):
        now = lambda: datetime(2026, 11, 26, 1, 0, tzinfo=timezone.utc)
        runs = []
        outputs = []
        scheduler = FakeScheduler()
        result = main(["--foreground", "--live", "--at", "08:00"], now_fn=now,
                      refresh=runs.append, output=outputs.append,
                      scheduler_factory=lambda **kwargs: scheduler,
                      trigger_factory=lambda **kwargs: kwargs)
        self.assertEqual(result, 0)
        self.assertTrue(scheduler.started)
        self.assertTrue(scheduler.stopped)
        self.assertEqual(runs[0].isoformat(), "2026-11-26T08:00:00+07:00")
        self.assertEqual(outputs[0]["mode"], "foreground")
        self.assertFalse(outputs[-1].get("mode") == "stopped")


if __name__ == "__main__":
    unittest.main()
