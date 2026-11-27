"""Offline subprocess smoke tests for the repository-local CLI."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENTRY_POINT = PROJECT_ROOT / "services" / "api" / "run_intel_radar.py"


def run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(ENTRY_POINT), *arguments],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


class CLISmokeTests(unittest.TestCase):
    def common_rss_arguments(self) -> tuple[str, ...]:
        return (
            "--input",
            "services/api/tests/fixtures/sample.rss",
            "--format",
            "rss",
            "--source-id",
            "fixture-rss",
            "--source-name",
            "Fixture RSS",
            "--collected-at",
            "2026-11-26T09:00:00+07:00",
        )

    def test_feed_command_prints_utf8_json_without_writing_data(self) -> None:
        result = run_cli(*self.common_rss_arguments(), "--mode", "feed")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Café Radar 🛰️", result.stdout)
        data = json.loads(result.stdout)
        self.assertEqual(data["items"][0]["source_name"], "Fixture RSS")
        self.assertEqual(
            data["items"][0]["original_url"],
            "https://example.test/cafe?topic=ai",
        )
        self.assertTrue(data["items"][0]["canonical_url"].startswith("https://"))
        self.assertFalse((PROJECT_ROOT / "intel-radar-output.json").exists())

    def test_atom_cli_reads_local_namespaced_fixture(self) -> None:
        result = run_cli(
            "--input",
            "services/api/tests/fixtures/sample.atom",
            "--format",
            "atom",
            "--source-id",
            "fixture-atom",
            "--source-name",
            "Fixture Atom",
            "--collected-at",
            "2026-11-26T09:00:00+07:00",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["items"][0]["title"], "Atom Café Radar")
        self.assertEqual(data["items"][0]["source_id"], "fixture-atom")
    def test_watchlist_and_briefing_modes_use_local_fixture(self) -> None:
        watched = run_cli(
            *self.common_rss_arguments(),
            "--mode",
            "watchlist",
            "--keyword",
            "CAFÉ",
        )
        briefing = run_cli(
            *self.common_rss_arguments(),
            "--mode",
            "briefing",
            "--day",
            "2026-11-26",
            "--timezone",
            "+07:00",
        )

        self.assertEqual(watched.returncode, 0, watched.stderr)
        self.assertEqual(len(json.loads(watched.stdout)["items"]), 1)
        self.assertEqual(briefing.returncode, 0, briefing.stderr)
        self.assertEqual(len(json.loads(briefing.stdout)["entries"]), 1)

    def test_declared_xml_format_must_match_document_root(self) -> None:
        arguments = list(self.common_rss_arguments())
        arguments[arguments.index("--format") + 1] = "atom"

        result = run_cli(*arguments)

        self.assertEqual(result.returncode, 2)
        self.assertIn("does not match --format atom", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_github_json_cli_uses_configured_repository(self) -> None:
        result = run_cli(
            "--input",
            "services/api/tests/fixtures/github_releases.json",
            "--format",
            "github-releases",
            "--owner",
            "octo",
            "--repo",
            "radar",
            "--collected-at",
            "2026-11-26T09:00:00+07:00",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        item = json.loads(result.stdout)["items"][0]
        self.assertEqual(
            item["original_url"],
            "https://github.com/octo/radar/releases/tag/v1.0",
        )

    def test_path_outside_workspace_fails_with_clear_error(self) -> None:
        result = run_cli(
            "--input",
            "../README.md",
            "--format",
            "rss",
            "--source-id",
            "x",
            "--source-name",
            "y",
            "--collected-at",
            "2026-11-26T09:00:00Z",
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("inside the project workspace", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
