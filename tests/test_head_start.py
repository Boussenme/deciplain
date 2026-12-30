"""30 Dec 2026: the second coding tool waited 14 minutes for the pages and then worked 52. It now begins at the same time (integration/head_start.py)."""

from __future__ import annotations

import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from integration import head_start, live_view
from integration.external_agent_controller import format_governed_agent_prompt
from tests import test_intelligent_execution as routed
from tests._coding_agents import runs_coding_agents

A, B, C, GOOD = routed.A, routed.B, routed.C, routed.GOOD


class FilesTests(unittest.TestCase):
    TASK = {"task_id": "W3-engine", "task_revision": 1, "scope_hash": "s"}

    def test_only_for_the_very_same_task(self):
        with tempfile.TemporaryDirectory() as td:
            head_start.keep(Path(td), self.TASK, {"a.py": "1"}, finished=True, run_id="r")
            self.assertIsNone(head_start.take(Path(td), {**self.TASK, "task_revision": 2}))
            self.assertIsNone(head_start.take(Path(td), {**self.TASK, "scope_hash": "other"}))
            self.assertEqual(head_start.take(Path(td), self.TASK)["files"], {"a.py": "1"})
            head_start.forget(Path(td), "W3-engine")
            head_start.forget(Path(td), "W3-engine")
            self.assertIsNone(head_start.take(Path(td), self.TASK))

    def test_the_site_keeps_its_own_files(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "README.md").write_text("the site")
            (Path(td) / "same.txt").write_text("same")
            self.assertEqual(head_start.beside_the_site({"README.md": "mine", "same.txt": "same", "src/a.py": "1"}, Path(td)),
                             ({"same.txt": "same", "src/a.py": "1"}, ["README.md"]))
            began = {"README.md": hashlib.sha256(b"the site").hexdigest()}  # nobody else has changed it since
            self.assertEqual(head_start.beside_the_site({"README.md": "mine"}, Path(td), began), ({"README.md": "mine"}, []))
        note = head_start.connect_note(2, finished=False, left_out=["README.md"])
        self.assertIn("README.md", note)
        self.assertIn("cut off", note)

    def test_the_designers_lines_are_not_passed_on(self):
        order = head_start.order_for_information("Build a blog.\nCompare with: https://a.example\nPhotos: shirt (white)\nPhoto style: warm\nShared files: web/content/*.json")
        self.assertEqual(order, "Build a blog.\nShared files: web/content/*.json")


@runs_coding_agents
class HeadStartTests(unittest.TestCase):
    """T1 makes the pages (Claude Code). T3 needs T1 and is for Antigravity. T2 stands alone."""

    PID = routed.RoutedExecutionTests.PID
    setUp = routed.RoutedExecutionTests.setUp
    tearDown = routed.RoutedExecutionTests.tearDown
    set_env, plan, controller, engine, grant = (getattr(routed.RoutedExecutionTests, n) for n in ("set_env", "plan", "controller", "engine", "grant"))
    step, runs, decisions = (getattr(routed.RoutedExecutionTests, n) for n in ("step", "runs", "decisions"))

    def ready(self, *, second="antigravity", first_level="design", second_level="hard", agy=("write:c", "no_change"), claude=("write_with_folder:a",)):
        self.plan(claude_code={A: list(claude), B: ["write:b"], C: ["write:c"]}, antigravity={C: list(agy), B: ["write:b"]})
        eng = self.engine({"T1": "claude_code", "T2": "claude_code", "T3": second}, levels={"T1": first_level, "T3": second_level},
                          more_scope={"T1": ["app/pages/", "app/index.html"]})
        self.grant(["antigravity", "claude_code"])
        self.specs = []
        run_task = self.ctl.run_task

        def seen(**kw):
            self.specs.append(kw["spec"])
            return run_task(**kw)

        self.ctl.run_task = seen
        return eng

    def finish(self, eng):
        out = [self.step(eng) for _ in range(3)]
        self.assertEqual([r["action"] for r in out], ["TASK_COMPLETED"] * 3, out)
        for path, key in ((A, "a"), (B, "b"), (C, "c")):
            self.assertEqual((self.ws / path).read_text(encoding="utf-8"), GOOD[key])

    def test_the_second_tool_begins_with_the_first_and_finishes_on_the_real_pages(self):
        eng = self.ready()
        self.finish(eng)
        runs = self.runs("T3")
        self.assertEqual([(r["agent_kind"], r["continuation_mode"], r["status"]) for r in runs],
                         [("antigravity", "HEAD_START", "COMPLETED"), ("antigravity", "NATIVE_SESSION_RESUME", "COMPLETED")])
        self.assertEqual(runs[0]["session_id"], runs[1]["session_id"])
        self.assertLess(runs[0]["started_at_utc"], self.runs("T2")[0]["started_at_utc"])
        first, second = [s for s in self.specs if s.task_id == "T3"]
        self.assertIn("YOU HAVE A HEAD START", format_governed_agent_prompt(first))
        self.assertIn("Implement app/mod_a.py.", first.description)
        self.assertNotIn("YOU HAVE A HEAD START", format_governed_agent_prompt(second))
        self.assertIn("make one thing of both", second.previous_feedback)
        self.assertEqual(list(second.files_to_correct), [C])  # its second run changed nothing, so the file came from the first one
        self.assertIsNone(head_start.take(self.store.db_path.parent, self.store.get_task(self.PID, "T3")))

    def test_nothing_reaches_the_project_before_its_turn(self):
        eng = self.ready()
        before = (self.ws / C).read_text(encoding="utf-8")
        self.assertEqual(self.step(eng)["task_id"], "T1")
        eng._head_starts[(self.PID, "T3")].join(60)
        self.assertEqual((self.ws / C).read_text(encoding="utf-8"), before)
        self.assertEqual(self.store.get_task(self.PID, "T3")["status"], "PENDING")

    def test_who_gets_none(self):
        for how in ({"second": "claude_code"}, {"first_level": "normal"}, {"second_level": "design"}):
            with self.subTest(how):
                self.tearDown()
                self.setUp()
                self.finish(self.ready(**how))
                self.assertNotIn("HEAD_START", [r["continuation_mode"] for r in self.runs("T3")])

    def test_a_head_start_that_fails_costs_only_its_time(self):
        for how in (("no_change", "write:c"), ("crash", "write:c"), ("quota_after:c", "no_change"), ("out_of_scope:c", "write:c")):
            with self.subTest(how):
                self.tearDown()
                self.setUp()
                eng = self.ready(agy=how if how[0].startswith("quota_after") else (how[0],))
                if not how[0].startswith("quota_after"):  # nothing was kept, so the task is new for its tool
                    self.step(eng)
                    eng._head_starts[(self.PID, "T3")].join(60)
                    self.plan(claude_code={B: ["write:b"]}, antigravity={C: ["write:c"]})
                    self.assertEqual([self.step(eng)["action"] for _ in range(2)], ["TASK_COMPLETED"] * 2)
                    self.assertIsNone(self.runs("T3")[-1]["resume_session_id"])
                else:
                    self.finish(eng)
                self.assertEqual((self.ws / C).read_text(encoding="utf-8"), GOOD["c"])

    def test_even_when_it_cannot_be_started(self):
        eng = self.ready()
        with mock.patch.object(eng, "_whole_picture", side_effect=[RuntimeError("no")]):
            self.assertIsNone(eng._give_a_head_start(self.PID, self.store.get_task(self.PID, "T1"), self.contract, self.ws, tool="claude_code", sol_task_ctx={}))
        self.assertIn("HEAD_START_FAILED", [e["event_type"] for e in self.store.list_orchestrator_events(self.PID)])

    def test_closing_deciplain_ends_it_and_turning_the_computer_off_loses_nothing(self):
        eng = self.ready(agy=("hang",))
        t1 = self.store.get_task(self.PID, "T1")
        self.assertEqual(eng._give_a_head_start(self.PID, t1, self.contract, self.ws, tool="claude_code", sol_task_ctx={}), "T3")
        thread = eng._head_starts[(self.PID, "T3")]
        for _ in range(300):
            if self.ctl.list_active_run_ids():
                break
            time.sleep(0.05)
        now = live_view.describe_now(self.store, self.PID, self.store.list_tasks(self.PID), {})
        self.assertEqual((now["also"]["who"], now["also"]["title"]), ("Antigravity", "Implement app/mod_c.py"))
        self.assertIsNone(eng._give_a_head_start(self.PID, t1, self.contract, self.ws, tool="claude_code", sol_task_ctx={}))  # one at a time

        # The computer goes off: the records still say RUNNING, and what was written lies in the copy.
        run = self.runs("T3")[0]
        (Path(run["staging_dir_path"]) / C).write_text(GOOD["c"], encoding="utf-8")
        with mock.patch.object(head_start, "left_in", wraps=head_start.left_in) as read:
            self.store.recover_on_restart(self.PID)
            self.assertEqual(read.call_count, 1)
        saved = head_start.take(self.store.db_path.parent, self.store.get_task(self.PID, "T3"))
        self.assertEqual((saved["files"], saved["finished"]), ({C: GOOD["c"]}, False))
        self.assertEqual(self.store.get_task(self.PID, "T3")["status"], "PENDING")  # no turn before the pages are there
        self.assertEqual(self.store.list_external_agent_handoffs(self.PID), [])

        for rid in self.ctl.list_active_run_ids():
            self.ctl.cancel_run(rid, reason="service_shutdown:test")
        thread.join(30)
        self.assertFalse(thread.is_alive())

    def test_its_files_are_given_again_when_the_computer_goes_off_while_it_connects_them(self):
        eng = self.ready()
        self.step(eng)
        eng._head_starts[(self.PID, "T3")].join(60)
        task, began = self.store.get_task(self.PID, "T3"), self.runs("T3")
        for status, again in (("CRASHED", True), ("CANCELLED", True), ("COMPLETED", False)):
            runs = [*began, {"continuation_mode": "NATIVE_SESSION_RESUME", "status": status}]
            with mock.patch.object(self.store, "list_external_agent_runs", return_value=runs):
                self.assertEqual(list(eng._take_the_head_start(self.PID, task, self.ws)[0]), [C] if again else [], status)


if __name__ == "__main__":
    unittest.main()
