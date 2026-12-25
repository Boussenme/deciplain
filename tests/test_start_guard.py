"""The Windows shortcuts' starter: a failed start is never silent, and its reason is kept in start.log."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import doctor, start_guard

ROOT = Path(__file__).resolve().parent.parent


class StartGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "Deciplain"
        self.log = self.folder / start_guard.LOG_FILENAME
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.shown = []

    def _run(self, launch, argv=()):
        return start_guard.main(list(argv), launch=launch, show=self.shown.append)

    def test_a_failure_while_loading_is_shown_and_saved(self):
        def broken(_argv):
            raise ImportError("DLL load failed while importing _rust")

        self.assertEqual(self._run(broken), 1)
        self.assertEqual(len(self.shown), 1)
        self.assertIn("could not start", self.shown[0])
        self.assertIn(str(self.log), self.shown[0])
        self.assertIn("DLL load failed while importing _rust", self.log.read_text(encoding="utf-8"))

    def test_a_good_start_shows_nothing_and_passes_the_arguments_on(self):
        seen = []
        self.assertEqual(self._run(lambda a: seen.append(a) or 0, ["--window", "browser"]), 0)
        self.assertEqual((seen, self.shown), ([["--window", "browser"]], []))
        text = self.log.read_text(encoding="utf-8")
        self.assertIn((ROOT / "VERSION").read_text(encoding="utf-8").strip(), text)
        self.assertIn("exit code 0", text)

    def test_the_launchers_own_error_is_saved_without_a_second_message(self):
        def failing(_argv):
            print("port in use", file=sys.stderr)
            return 1

        before = sys.stderr
        with mock.patch.object(sys, "stderr", None):  # as under pythonw.exe
            self.assertEqual(self._run(failing), 1)
        self.assertIs(sys.stderr, before)
        self.assertEqual(self.shown, [])
        self.assertIn("port in use", self.log.read_text(encoding="utf-8"))

    def test_the_log_stays_small_and_an_unwritable_place_does_not_stop_the_start(self):
        self.folder.mkdir()
        self.log.write_text("x" * (start_guard.MAX_LOG_BYTES + 1), encoding="utf-8")
        self._run(lambda _a: 0)
        self.assertLess(self.log.stat().st_size, 2000)
        with mock.patch.object(start_guard, "open_log", return_value=(None, None)):
            self.assertEqual(self._run(lambda _a: 0), 0)

    def test_starting_needs_only_the_standard_library(self):
        code = ("import sys; import backend.start_guard; "
                "print([m for m in sys.modules if m.startswith(('backend.', 'integration', 'fastapi', 'cryptography')) "
                "and m != 'backend.start_guard'])")
        out = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "[]", out.stderr)

    def test_every_shortcut_uses_the_guard(self):
        iss = (ROOT / "packaging/windows/deciplain.iss").read_text(encoding="utf-8")
        self.assertIn('#define Launch "-I -X utf8 -m backend.start_guard"', iss)
        lines = [ln for ln in iss.splitlines() if re.search(r'Filename: "\{app\}\\runtime\\pythonw\.exe"', ln)]
        self.assertEqual(len(lines), 3)
        self.assertTrue(all('Parameters: "{#Launch}"' in ln for ln in lines))

    def test_diagnostics_do_not_ask_for_a_linux_sandbox_elsewhere(self):
        for value in ("win32", "darwin"):
            with mock.patch.object(sys, "platform", value):
                self.assertNotIn("bubblewrap", str(doctor._sandbox_status()))


if __name__ == "__main__":
    unittest.main()
