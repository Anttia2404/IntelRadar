import shutil
import subprocess
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
TEST_FILE = PROJECT_ROOT / "services" / "api" / "tests" / "watchlist_ui.test.js"


class BrowserWatchlistLogicTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is not available")
    def test_node_watchlist_logic(self):
        result = subprocess.run(
            [shutil.which("node"), str(TEST_FILE)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("5/5 watchlist checks passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
