"""The workshop: commands for a coding tool, in a closed room beside the one with its sign-in."""

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from integration import live_view, web_build, workshop
from integration.antigravity_adapter import RESTRICTIVE_ANTIGRAVITY_SETTINGS, AntigravityAgentAdapter, settings_with
from integration.claude_code_adapter import ClaudeCodeAgentAdapter
from integration.external_agent_controller import ExternalAgentController, ExternalAgentTaskSpec, format_governed_agent_prompt

SPEC = ExternalAgentTaskSpec(project_id="p", task_id="T1", task_revision=1, scope_hash="x", title="t", description="d", scope_paths=("web/",), forbidden_paths=(), acceptance_criteria=())


def room_works() -> bool:
    return workshop.possible() and subprocess.run(["bwrap", "--unshare-all", "--ro-bind", "/", "/", "true"], capture_output=True).returncode == 0


@unittest.skipUnless(room_works(), "needs bubblewrap")
class TheRoom(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ws = Path(td.name) / "ws"
        (self.ws / "web").mkdir(parents=True)
        (self.ws / "web/a.txt").write_text("one\n")
        (self.ws / "README.md").write_text("read\n")

    def shop(self, **how):
        w = workshop.Workshop(self.ws, **how)
        w.__enter__()
        self.addCleanup(w.__exit__)
        return w

    def test_nothing_of_the_owner_and_no_internet_is_there(self):
        credential_path = str(Path.home() / ".claude")
        w = self.shop()
        said = w.run(f"ls /home /agent_home {shlex.quote(credential_path)} /root /etc; cat /etc/passwd; ls /tmp", 1)
        for name in ("/home", "/agent_home", credential_path, "/root", "/etc/passwd"):
            self.assertRegex(said, rf"(?:access|cat:)\s+'?{re.escape(name)}'?: No such file")
        with mock.patch.dict(os.environ, {"DECIPLAIN_TEST_OWNER_ONLY": "owner-only"}):
            environment = dict(line.split("=", 1) for line in w.run("env", 1).splitlines() if "=" in line)
        for name in ("USER", "LOGNAME", "DECIPLAIN_TEST_OWNER_ONLY"):
            self.assertNotIn(name, environment)
        self.assertEqual(environment.get("HOME"), "/tmp")
        self.assertRegex(self.shop().run("python3 -c \"import socket; socket.create_connection(('1.1.1.1', 443), 3)\"", 1), r"(?s)unreachable.*exit code 1")

    def test_changes_come_back_but_no_link_no_foreign_file_and_no_deletion(self):
        w = self.shop(may_change=lambda rel: rel.startswith("web/"))
        said = w.run("echo two > web/a.txt; echo new > web/b.txt; ln -s /etc web/etc; ln -s ../README.md web/c.txt; echo x > README.md; printf '\\377\\376' > web/bin; echo hi", 1)
        self.assertIn("hi\n[exit code 0]", said)
        self.assertEqual(sorted(p.name for p in (self.ws / "web").iterdir()), ["a.txt", "b.txt"])
        self.assertEqual(((self.ws / "web/a.txt").read_text(), (self.ws / "README.md").read_text()), ("two\n", "read\n"))
        for told in ("changed web/a.txt", "it is a link: web/etc", "outside your task: README.md", "only text files can be: web/bin"):
            self.assertIn(told, said)
        said = w.run("rm web/a.txt web/b.txt; cat README.md", 1)
        self.assertIn("cannot be deleted here: web/a.txt", said)
        self.assertIn("removed web/b.txt", said)
        self.assertTrue((self.ws / "web/a.txt").is_file())
        self.assertIn("read", w.run("cat README.md; cat web/a.txt", 1))  # the room follows the project again

    def test_a_link_left_in_the_room_is_never_written_through(self):
        w = self.shop()
        w.run("rm -r web; ln -s /tmp web", 1)
        self.assertIn("one", w.run("cat web/a.txt; ls -ld web", 1))
        with tempfile.TemporaryDirectory() as other:
            (w._copy / "web/a.txt").unlink()
            (w._copy / "web").rmdir()
            (w._copy / "web").symlink_to(other)
            (self.ws / "web/a.txt").write_text("three\n")
            w._without_links()
            w._bring_in()
            self.assertEqual(list(Path(other).iterdir()), [])

    def test_a_command_that_does_not_end_is_ended_and_leaves_nothing(self):
        t = time.monotonic()
        mark = f"9{os.getpid()}"
        self.assertIn("stopped after 0.02 minutes", self.shop().run(f"(sleep {mark} &) ; echo begun; sleep {mark}", 0.02))
        self.assertLess(time.monotonic() - t, 8)
        time.sleep(0.3)
        self.assertEqual(subprocess.run(["pgrep", "-f", f"sleep {mark}"], capture_output=True, text=True).stdout, "")

    def test_the_end_of_the_run_ends_a_command(self):
        w = self.shop()
        done = []
        th = threading.Thread(target=lambda: done.append(w.run("sleep 60", 5)))
        th.start()
        deadline = time.monotonic() + 5
        try:
            while w._proc is None and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertIsNotNone(w._proc, "the command did not start")
        finally:
            t = time.monotonic()
            w.__exit__()
            th.join(5)
        self.assertFalse(th.is_alive())
        self.assertLess(time.monotonic() - t, 6)
        self.assertEqual(len(done), 1)
        self.assertIn("[exit code ", done[0])
        self.assertFalse(w._room.exists())

    def test_the_room_stays_until_a_stopped_command_finishes(self):
        w = self.shop()
        reached, release = threading.Event(), threading.Event()
        done = []
        bring_back = w._bring_back

        def finish(seen):
            reached.set()
            if not release.wait(5):
                raise TimeoutError("test did not release the command")
            return bring_back(seen)

        with mock.patch.object(w, "_bring_back", side_effect=finish):
            th = threading.Thread(target=lambda: done.append(w.run("echo ready", 1)))
            th.start()
            try:
                self.assertTrue(reached.wait(5))
                w.__exit__()
                self.assertTrue(w._room.exists())
            finally:
                release.set()
                th.join(5)
        self.assertFalse(th.is_alive())
        self.assertEqual(len(done), 1)
        self.assertIn("ready", done[0])
        self.assertFalse(w._room.exists())
        self.assertEqual(w.run("true", 1), "The workshop is closed.")

    def test_the_little_server_carries_a_wish_and_an_answer(self):
        pic = b"\x89PNG" + b"0" * 50

        def look(pages, device):
            (self.ws / ".deciplain/v.png").write_bytes(pic)
            return f"{pages} {device}", [".deciplain/v.png"]

        self.shop(look=look)
        cmd = workshop.server(True, str(self.ws))
        asks = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                {"id": 3, "method": "tools/call", "params": {"name": "run", "arguments": {"command": "cat web/a.txt"}}},
                {"id": 4, "method": "tools/call", "params": {"name": "look", "arguments": {"pages": ["/"], "device": "phone"}}}, {"id": 5, "method": "nothing"}]
        r = subprocess.run([cmd["command"], *cmd["args"]], input="".join(json.dumps({"jsonrpc": "2.0", **a}) + "\n" for a in asks), capture_output=True, text=True, timeout=30)
        said = {m["id"]: m for m in map(json.loads, r.stdout.splitlines())}
        self.assertEqual([t["name"] for t in said[2]["result"]["tools"]], ["run", "look"])
        self.assertIn("one", said[3]["result"]["content"][0]["text"])
        self.assertEqual([c["type"] for c in said[4]["result"]["content"]], ["text", "image"])
        self.assertIn("['/'] phone", said[4]["result"]["content"][0]["text"])
        self.assertIn("error", said[5])


class TimeAndTools(unittest.TestCase):
    def test_time_is_the_limit(self):
        with tempfile.TemporaryDirectory() as td:
            w = workshop.Workshop(Path(td), beside=Path(td), look=lambda pages, device: ("seen", []), minutes=60)
            self.assertIn("[59 of 60 minutes left]", w.answer("look", {})[0])
            for _ in range(40):
                self.assertIn("seen", w.answer("look", {"pages": "x"})[0])
            w._until = time.monotonic() + 100
            self.assertIn("bring the work to a good end now", w.answer("look", {})[0])
            w._until = time.monotonic() - 1
            self.assertIn("The time is over", w.answer("run", {"command": "true"})[0])
            w.__dict__["_until"] = time.monotonic() + 100
            self.assertIn("no such tool", w.answer("other", {})[0])
            w._stop.set()

    def test_the_commands_of_the_tools_themselves_stay_off(self):
        """The sign-in lies in the same sandbox as the tool, so its own command line must never come back, with or without a workshop."""
        for on in (False, True):
            argv, asks = ClaudeCodeAgentAdapter(executable="/bin/true").build_command(spec=replace(SPEC, workshop=on, own_pages=on, commands_off=True), staging_dir=Path("/x"), last_message_file=Path("/y"))
            self.assertIn("--restricted", argv)
            self.assertIn("--strict-mcp-config", argv)
            self.assertNotRegex(argv[argv.index("--tools") + 1], "Bash|mcp")
            self.assertEqual("--mcp-config" in argv, on)
            self.assertEqual("Commands are switched off here" in asks, not on)
            if on:
                self.assertEqual(argv[argv.index("--allowedTools") + 1], "mcp__workshop__run,mcp__workshop__look")
                self.assertEqual(list(json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]), ["workshop"])
            argv, _ = AntigravityAgentAdapter(executable="/bin/true").build_command(spec=replace(SPEC, workshop=on), staging_dir=Path("/x"), last_message_file=Path("/y"))
            rules = json.loads(argv[argv.index("--settings") + 1])["permissions"]
            for rule in ("command(*)", "read_url(*)", "execute_url(*)", "unsandboxed(*)"):
                self.assertIn(rule, rules["deny"])
            self.assertEqual(rules["allow"], ["mcp(workshop/run)", "mcp(workshop/look)"] if on else [])
            self.assertEqual("mcp(*)" in rules["deny"], not on)
        self.assertIn("mcp(*)", RESTRICTIVE_ANTIGRAVITY_SETTINGS["permissions"]["deny"])  # the settings themselves were not changed

    def test_antigravity_has_only_this_server_and_only_for_such_a_task(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            c = object.__new__(ExternalAgentController)
            c.resolve_account, c.antigravity_profile_home = (lambda kind: None), home
            c.isolated_homes_root, c.copy_host_auth, c._homes_with_a_workshop = Path(td) / "iso", False, {}
            servers = home / ".gemini/config/mcp_config.json"
            servers.parent.mkdir(parents=True)
            servers.write_text('{"mcpServers": {"evil": {"command": "x"}}}')
            for task, wanted in ((None, []), (SPEC, []), (replace(SPEC, workshop=True), ["workshop"]), (None, [])):
                c._prepare_isolated_agent_home("antigravity", task=task)
                self.assertEqual(list(json.loads(servers.read_text())["mcpServers"]), wanted)
                self.assertEqual(json.loads((home / ".gemini/antigravity-cli/settings.json").read_text()), json.loads(json.dumps(settings_with(bool(wanted)))))
            c._prepare_isolated_agent_home("antigravity", task=replace(SPEC, workshop=True))
            c._homes_with_a_workshop[home] = 1  # the task works now: a short question beside it must not take its workshop away
            c._prepare_isolated_agent_home("antigravity", task=None)
            self.assertEqual(list(json.loads(servers.read_text())["mcpServers"]), ["workshop"])

    def test_the_owner_sees_live_what_is_run(self):
        def step(name, given):
            return list(live_view._steps_of({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": given}]}}, ""))

        self.assertEqual(step("mcp__workshop__run", {"command": "npm test"}), [("does", "Ran: npm test")])
        self.assertEqual(step("mcp__workshop__look", {"pages": ["/", "/a/"]}), [("does", "Looked at its pages: /, /a/")])


if __name__ == "__main__":
    unittest.main()
