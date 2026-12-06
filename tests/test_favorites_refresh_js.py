"""Runs tests/test_favorites_refresh.js («Sevimlilar» narxi yangilanadi, 2026-12-06)."""
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class FavoritesRefreshJsTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_js(self):
        out = subprocess.run(["node", str(HERE / "test_favorites_refresh.js")], capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("PASS", out.stdout)


if __name__ == "__main__":
    unittest.main()
