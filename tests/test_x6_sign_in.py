"""Step X6: connected-account sign-in windows on Windows and macOS.

Windows: the sign-in runner shares a new console window with the CLI (no pseudo-terminal there); macOS: Terminal runs
a private one-time `.command` file and the runner keeps its pseudo-terminal. Only the link-and-code sign-in is offered
there; the browser sign-in stays Linux-only. The window tests run on the hosted Windows and macOS machines; the rest
everywhere. No real CLI is signed in to: stand-in commands play the CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

from integration import sign_in_runner as sr

RUNNER = Path(sr.__file__).resolve()

_CLI = textwrap.dedent('''
    import os, sys, time
    mode = sys.argv[1]
    home = os.environ.get("CODEX_HOME", "")
    open(os.path.join(sys.argv[2], "env.txt"), "w").write(home + "|" + os.environ.get("OPENAI_API_KEY", "<unset>"))
    if mode == "sign-in":
        open(os.path.join(home, "auth.json"), "w").write("{}")
        sys.exit(0)
    if mode == "fail":
        sys.exit(1)
    time.sleep(120)
''')


def _wait(path: Path, within: float = 60.0) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if path.exists() and path.stat().st_size > 0:
            return True
        time.sleep(0.1)
    return False


class EnvPrefixTests(unittest.TestCase):
    def test_the_env_prefix_is_applied_without_the_env_program(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "k", "Anthropic_Api_Key": "k2", "KEEP": "1"}):
            env, cmd = sr.split_env_prefix(["env", "-u", "OPENAI_API_KEY", "-u", "ANTHROPIC_API_KEY",
                                            "CODEX_HOME=C:\\p\\a=b", "codex", "login", "X=1"])
        self.assertEqual(cmd, ["codex", "login", "X=1"])  # assignments after the program are its own arguments
        self.assertNotIn("OPENAI_API_KEY", env)
        self.assertFalse(any(k.upper() == "ANTHROPIC_API_KEY" for k in env))
        self.assertEqual(env["CODEX_HOME"], "C:\\p\\a=b")
        self.assertEqual(env["KEEP"], "1")
        env2, cmd2 = sr.split_env_prefix(["codex", "login"])
        self.assertEqual(cmd2, ["codex", "login"])


class ConsoleRunTests(unittest.TestCase):
    """run_console, the Windows way of running the CLI (no pseudo-terminal); it works the same anywhere."""

    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory()
        self.base = Path(self.td.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        (self.base / "cli.py").write_text(_CLI, encoding="utf-8")

    def tearDown(self) -> None:
        self.td.cleanup()

    def _cmd(self, mode: str) -> list:
        return ["env", "-u", "OPENAI_API_KEY", f"CODEX_HOME={self.home}", sys.executable, "-I",
                str(self.base / "cli.py"), mode, str(self.base)]

    def _run(self, mode: str, **kw) -> dict:
        args = {"cancel_file": str(self.base / "r.cancel"), "timeout": 60.0,
                "saved_patterns": [str(self.home / "auth.json")], "linger": 20.0, **kw}
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "must-not-pass"}):
            return sr.run_console(self._cmd(mode), **args)

    def test_a_sign_in_that_saves_and_ends(self) -> None:
        res = self._run("sign-in")
        self.assertEqual(res["reason"], "FINISHED")
        self.assertEqual(res["exit_code"], 0)
        self.assertTrue(res["saved"])
        self.assertEqual((self.base / "env.txt").read_text(), f"{self.home}|<unset>")

    def test_a_failed_sign_in(self) -> None:
        res = self._run("fail")
        self.assertEqual(res["reason"], "FAILED")
        self.assertFalse(res["saved"])

    def test_cancel_in_deciplain_stops_the_cli(self) -> None:
        (self.base / "r.cancel").write_text("", encoding="utf-8")
        t0 = time.monotonic()
        res = self._run("wait")
        self.assertEqual(res["reason"], "CANCELLED_IN_APP")
        self.assertLess(time.monotonic() - t0, 30)

    def test_the_time_limit_stops_the_cli(self) -> None:
        res = self._run("wait", timeout=1.0)
        self.assertEqual(res["reason"], "TIMED_OUT")

    def test_a_missing_cli_is_not_started(self) -> None:
        res = sr.run_console([str(self.base / "no-such-cli")], cancel_file=str(self.base / "c"), timeout=5,
                             saved_patterns=[], linger=1)
        self.assertEqual(res["reason"], "NOT_STARTED")


@unittest.skipUnless(os.name == "nt", "the runner takes the console path on Windows only")
class WindowsRunnerTests(unittest.TestCase):
    """The whole runner on Windows: Deciplain's own lock check sees it, the result file says how it ended."""

    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory()
        self.base = Path(self.td.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        (self.base / "cli.py").write_text(_CLI, encoding="utf-8")
        self.run_path = self.base / "attempt.json"
        self.lock = self.base / "account.lock"

    def tearDown(self) -> None:
        for _ in range(20):
            try:
                self.td.cleanup()
                break
            except OSError:
                time.sleep(0.25)

    def _runner(self, mode: str) -> list:
        return [sys.executable, "-I", str(RUNNER), "--run", str(self.run_path), "--lock", str(self.lock),
                "--timeout", "60", "--saved", str(self.home / "auth.json"), "--",
                "env", f"CODEX_HOME={self.home}", sys.executable, "-I", str(self.base / "cli.py"), mode,
                str(self.base)]

    def test_a_sign_in_ends_with_its_result_and_releases_the_lock(self) -> None:
        from backend.platform_support.locks import try_flock

        res = subprocess.run(self._runner("sign-in"), capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        doc = json.loads(self.run_path.read_text(encoding="utf-8"))
        self.assertEqual((doc["state"], doc["reason"], doc["saved"]), ("ENDED", "FINISHED", True))
        held = try_flock(self.lock, exclusive=True)
        self.assertIsNotNone(held, "the account lock outlived the sign-in")
        held.release()

    def test_a_held_account_lock_means_busy(self) -> None:
        from backend.platform_support.locks import try_flock

        held = try_flock(self.lock, exclusive=True)
        try:
            res = subprocess.run(self._runner("sign-in"), capture_output=True, text=True, timeout=120)
        finally:
            held.release()
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        self.assertEqual(json.loads(self.run_path.read_text(encoding="utf-8"))["reason"], "BUSY")
        self.assertFalse((self.home / "auth.json").exists(), "the CLI ran although the account was busy")

    def test_while_it_runs_deciplain_sees_it_alive(self) -> None:
        from backend.platform_support.locks import try_flock

        p = subprocess.Popen(self._runner("wait"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        try:
            self.assertTrue(_wait(self.base / "env.txt"), "the stand-in CLI never started")
            self.assertIsNone(try_flock(Path(str(self.run_path) + ".alive"), exclusive=True))
            self.assertIsNone(try_flock(self.lock, exclusive=True))
            Path(str(self.run_path) + ".cancel").write_text("", encoding="utf-8")
            p.wait(timeout=60)
            self.assertEqual(json.loads(self.run_path.read_text(encoding="utf-8"))["reason"], "CANCELLED_IN_APP")
        finally:
            if p.poll() is None:
                p.kill()

    def test_the_browser_sign_in_is_refused_here(self) -> None:
        argv = self._runner("sign-in")
        argv[argv.index("--"):argv.index("--")] = ["--headless", "--browser-host", "auth.openai.com"]
        res = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        self.assertEqual(json.loads(self.run_path.read_text(encoding="utf-8"))["reason"], "BROWSER_UNAVAILABLE")
        self.assertFalse((self.home / "auth.json").exists())


class SignInWindowTests(unittest.TestCase):
    def test_methods_per_system(self) -> None:
        from backend.account_service import sign_in_methods

        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(sign_in_methods("codex"), ("browser", "code"))
        for value in ("win32", "darwin"):
            with mock.patch.object(sys, "platform", value):
                for kind in ("codex", "claude_code", "antigravity"):
                    self.assertEqual(sign_in_methods(kind), ("code",))

    def test_macos_runs_a_private_one_time_command_file(self) -> None:
        from backend.platform_support import desktop

        inner = ["/App/python3", "-I", "/App/runner.py", "--", "env", "CODEX_HOME=/a b/$(x)", "codex", "login"]
        real_exists, real_isdir = os.path.exists, os.path.isdir
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch("os.path.exists", side_effect=lambda p: p == "/usr/bin/open" or real_exists(p)), \
                mock.patch("os.path.isdir", side_effect=lambda p: p.endswith("Terminal.app") or real_isdir(p)):
            argv = desktop.terminal_argv(inner, "Sign in to Codex for Deciplain")
            self.assertTrue(desktop.terminal_returns_at_once())
        try:
            self.assertEqual(argv[:3], ["/usr/bin/open", "-a", "Terminal"])
            script = Path(argv[3])
            if os.name != "nt":
                self.assertEqual(script.stat().st_mode & 0o777, 0o700)
                self.assertEqual(script.parent.stat().st_mode & 0o777, 0o700)
            text = script.read_text(encoding="utf-8")
            self.assertIn("exec /App/python3 -I /App/runner.py -- env 'CODEX_HOME=/a b/$(x)' codex login", text)
            self.assertIn('rm -rf -- "$(dirname -- "$0")"', text)
        finally:
            shutil.rmtree(Path(argv[3]).parent, ignore_errors=True)

    def test_windows_runs_the_runner_in_a_new_console(self) -> None:
        from backend.platform_support import desktop

        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(desktop.terminal_argv(["py", "-I", "r.py"], "t"), ["py", "-I", "r.py"])
            self.assertEqual(desktop.terminal_popen_kwargs(), {"creationflags": 0x10 | 0x200})
            self.assertFalse(desktop.terminal_returns_at_once())

    @unittest.skipUnless(os.name == "nt", "a real Windows console window")
    def test_a_real_console_window_runs_the_command(self) -> None:
        from backend.account_service import _default_terminal_launcher
        from backend.platform_support import desktop

        with tempfile.TemporaryDirectory() as td:
            marker = Path(td) / "ran.txt"
            code = f"import time; open({str(marker)!r}, 'w').write('ran'); time.sleep(3)"
            pid = _default_terminal_launcher(desktop.terminal_argv([sys.executable, "-I", "-c", code], "t"))
            self.assertGreater(pid, 0)
            self.assertTrue(_wait(marker, 30), "the console window did not run the command")
            time.sleep(3.5)

    @unittest.skipUnless(sys.platform == "darwin", "a real Terminal window")
    def test_a_real_terminal_window_runs_the_command(self) -> None:
        from backend.account_service import _default_terminal_launcher
        from backend.platform_support import desktop

        with tempfile.TemporaryDirectory() as td:
            marker = Path(td).resolve() / "ran.txt"
            argv = desktop.terminal_argv([sys.executable, "-I", "-c", f"open({str(marker)!r}, 'w').write('ran')"],
                                         "Deciplain test")
            if argv is None:
                self.skipTest("Terminal is not installed here")
            try:
                _default_terminal_launcher(argv)
            except RuntimeError as exc:
                self.fail(f"Terminal could not be opened: {exc}")
            self.assertTrue(_wait(marker, 60), "Terminal did not run the command")
            for _ in range(50):  # the one-time file removes itself
                if not Path(argv[3]).exists():
                    break
                time.sleep(0.1)
            self.assertFalse(Path(argv[3]).exists())


if __name__ == "__main__":
    unittest.main()
