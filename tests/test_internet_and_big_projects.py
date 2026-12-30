"""30 Dec 2026: a finished website was too big for planning its own repair, and the work stopped with a message that blamed the computer.
A lost internet connection had to be repaired by hand, too. Both must go on by themselves."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import time
import types
import unittest
from pathlib import Path
from typing import Any, Dict
from unittest import mock

from backend import tray_work
from integration import internet, project_overview
from integration.chat_build import describe_run
from integration.deciplain_home import contract_path
from integration.external_agent_controller import ExternalAgentStatus, detect_operational_unavailability_in_text
from integration.local_execution_service import LocalExecutionService, ServiceConfig
from integration.project_verifier import ProjectVerificationContract
from integration.workflow_engine import LunaSolWorkflowEngine
from tests import test_chat_to_finished as chat_tests
from tests import test_phase3b_automatic_handoff as tool_tests
from tests._coding_agents import runs_coding_agents


def _file(path: str, text: str, role: str = "workspace") -> Dict[str, Any]:
    return {"path": path, "content": text, "bytes": len(text), "context_role": role}


def _bytes(items: Any) -> int:
    return len(json.dumps(items, sort_keys=True).encode("utf-8"))


class OverviewTests(unittest.TestCase):
    def test_a_small_project_is_sent_as_it_is(self):
        files = [_file("a.py", "x = 1"), _file("b.py", "y = 2")]
        self.assertIs(project_overview.fit(files, room=5000), files)

    def test_a_website_is_listed_by_name_with_the_most_telling_texts(self):
        files = [_file(f"app/part{i}/view.tsx", "x" * 9000) for i in range(70)] + [_file("README.md", "A blog about shirts."), _file("package.json", "{}")]
        shown = project_overview.fit(files, room=20000)
        self.assertLessEqual(_bytes(shown), 20000)
        self.assertEqual({i["path"] for i in shown}, {i["path"] for i in files})
        by_path = {i["path"]: i for i in shown}
        self.assertEqual(by_path["README.md"]["content"], "A blog about shirts.")
        self.assertIn("package.json", [p for p, i in by_path.items() if "content" in i])
        self.assertTrue(any("content" not in i for i in shown))

    def test_thousands_of_files_still_fit(self):
        for files in ([_file(f"src/p{i % 40}/deep/f{i}.ts", "x" * 50) for i in range(6000)], [_file(f"f{i}.ts", "x" * 50) for i in range(6000)]):
            shown = project_overview.fit(files, room=20000)
            self.assertLessEqual(_bytes(shown), 20000)
            self.assertTrue(shown)

    def test_context_the_owner_named_keeps_its_whole_text(self):
        rules = _file("docs/rules.md", "r" * 8000, "read_only_context")
        shown = project_overview.fit([rules, *[_file(f"p{i}.md", "x" * 4000) for i in range(30)]], room=15000)
        self.assertIn(rules, shown)
        self.assertLessEqual(_bytes(shown), 15000)


class InternetLookTests(unittest.TestCase):
    PLACES = (("one.example", 443), ("two.example", 443))

    def setUp(self):
        patched = mock.patch.object(internet, "getproxies", return_value={})
        patched.start()
        self.addCleanup(patched.stop)

    def look(self, connect, **kw):
        return internet.is_there(self.PLACES, connect=connect, **kw)

    def test_one_answer_is_enough_and_none_means_gone(self):
        def only_two(place, timeout):
            if place[0] == "one.example":
                raise socket.gaierror("no such name")
            return mock.Mock()

        def nothing(place, timeout):
            raise OSError("unreachable")

        self.assertTrue(self.look(only_two))
        self.assertFalse(self.look(nothing))

    def test_a_look_that_hangs_counts_as_gone(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def hangs(place, timeout):
            release.wait(20)
            raise OSError("late")

        start = time.monotonic()
        self.assertFalse(self.look(hangs, wait=0.2))
        self.assertLess(time.monotonic() - start, 5)

    def test_behind_a_proxy_nothing_is_tried(self):
        with mock.patch.object(internet, "getproxies", return_value={"https": "http://proxy.example:3128"}):
            self.assertTrue(self.look(mock.Mock(side_effect=AssertionError("must not connect"))))

    def test_the_words_of_a_broken_connection(self):
        for text in ("API Error: Connection error.", "getaddrinfo ENOTFOUND api.example.com", "TypeError: fetch failed", "connect ECONNREFUSED 1.2.3.4:443",
                     "Unable to connect to API", "stream disconnected before completion", "Temporary failure in name resolution"):
            self.assertTrue(internet.sounds_like_a_broken_connection(text), text)
            self.assertTrue(detect_operational_unavailability_in_text(text), text)
        for text in ("", "3 tests failed", "Invalid API key", "5-hour usage limit reached"):
            self.assertFalse(internet.sounds_like_a_broken_connection(text), text)


@runs_coding_agents
class ToolCutOffTests(unittest.TestCase):
    """The coding tool was at work when the connection went away."""

    setUp = tool_tests.Phase3BAutomaticHandoffTests.setUp
    tearDown = tool_tests.Phase3BAutomaticHandoffTests.tearDown
    _issue_grant = tool_tests.Phase3BAutomaticHandoffTests._issue_grant
    _make_controller = tool_tests.Phase3BAutomaticHandoffTests._make_controller
    _make_engine = tool_tests.Phase3BAutomaticHandoffTests._make_engine

    def engine(self, tools=("codex", "claude_code")):
        engine = self._make_engine(ctl=self._make_controller(), fallback_order=tools, include_t3=False, auto_probe_after_reset=True)
        engine.ensure_validated_plan(project_id="p3b_test", contract=self.contract)
        self._issue_grant(agents=list(tools), max_runs=8)
        return engine

    def step(self, engine):
        return engine.execute_single_step(project_id="p3b_test", workspace_dir=self.ws, contract=self.contract)

    def tool(self, kind="codex"):
        return (self.store.get_external_agent_availability("p3b_test", kind) or {}).get("status")

    def test_the_same_tool_goes_on_with_its_files_when_the_internet_is_back(self):
        tool = Path(self.mock_codex)
        tool.write_text(tool.read_text(encoding="utf-8").replace(
            '"# SOLVED_BY_CODEX\\n"\n        "def add_positive',
            '("# HAD_PARTIAL\\n" if "PARTIAL_BEFORE" in (cwd / "app/mod_a.py").read_text() else "") + ("# SAME_TALK\\n" if is_resume else "") +\n        "def add_positive'),
            encoding="utf-8")
        self.assertIn("HAD_PARTIAL", tool.read_text(encoding="utf-8"))
        engine = self.engine()
        there = [False]
        engine.internet_is_there = lambda: there[0]
        os.environ["MOCK_CODEX_MODE"] = "http_503_partial_mod_a"
        cut = self.step(engine)
        self.assertEqual((cut["action"], cut["agent_kind"]), ("WAITING_FOR_INTERNET", "codex"))
        self.assertNotEqual(self.tool(), "UNAVAILABLE")
        self.assertEqual([r["agent_kind"] for r in self.store.list_external_agent_runs("p3b_test")], ["codex"])  # nobody else was sent into the dead line

        there[0] = True
        os.environ["MOCK_CODEX_MODE"] = "solve_auto"
        done = self.step(engine)
        self.assertEqual((done["action"], done["task_id"], done["execution_backend"]), ("TASK_COMPLETED", "T1", "external:codex"))
        written = (self.ws / "app/mod_a.py").read_text(encoding="utf-8")
        self.assertIn("# HAD_PARTIAL", written)
        self.assertIn("# SAME_TALK", written)  # it remembers what it had read and planned

    def test_the_computer_going_off_keeps_what_was_written(self):
        """Deciplain's own helper folder in the copy was taken for something forbidden, and everything written so far was thrown away."""
        engine = self.engine()
        copy = self.state_dir / "external_agent_staging" / "extrun_off" / "workspace"
        copy.parent.mkdir(parents=True)
        shutil.copytree(self.ws, copy)
        (copy / "app/mod_a.py").write_text("# half finished\n", encoding="utf-8")
        (copy / ".deciplain/guides").mkdir(parents=True)
        (copy / ".deciplain/guides/design.md").write_text("a guide", encoding="utf-8")
        engine.store.update_task_state("p3b_test", "T1", "IN_PROGRESS")
        head = subprocess.run(["git", "-C", str(self.ws), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        engine.store.create_external_agent_run(run_id="extrun_off", project_id="p3b_test", task_id="T1", task_revision=1, agent_kind="codex", grant_id=None,
                                               status="RUNNING", resume_session_id=None, git_head_before=head, command_argv=[], staging_dir_path=str(copy))
        engine.store.recover_on_restart("p3b_test")
        kept = engine.store.list_external_agent_handoffs("p3b_test")
        self.assertEqual([h["partial_files"] for h in kept], [{"app/mod_a.py": "# half finished\n"}])

    def test_an_outage_of_the_only_tool_is_a_pause_and_not_the_end(self):
        self.fake_now[0] = time.time()  # the records carry the real time
        engine = self.engine(("codex",))
        os.environ["MOCK_CODEX_MODE"] = "http_503_partial_mod_a"
        self.assertEqual(self.step(engine)["status"], "EXTERNAL_AGENT_UNAVAILABLE_PAUSED")
        self.assertEqual(self.tool(), "UNAVAILABLE")
        again_at = engine.next_try_after_tool_outage("p3b_test")
        self.assertAlmostEqual(again_at, time.time() + 300, delta=30)
        self.assertEqual(self.step(engine)["status"], "EXTERNAL_AGENT_UNAVAILABLE_PAUSED")  # the other task, which needs the same tool
        waiting = self.step(engine)
        self.assertEqual((waiting["action"], waiting["next_try_at_epoch"]), ("WAITING_FOR_PROVIDER", again_at))

        self.fake_now[0] = again_at + 1
        os.environ["MOCK_CODEX_MODE"] = "solve_auto"
        self.assertEqual(self.step(engine)["action"], "TASK_COMPLETED")
        self.assertEqual(self.tool(), "AVAILABLE")

    def test_a_missing_sign_in_waits_for_the_owner(self):
        engine = self.engine(("codex",))
        for reason, comes_back in (("codex reported operational unavailability: HTTP 503", True),
                                   ("codex reported operational unavailability: please sign in again", False),
                                   ("codex reported operational unavailability: token_expired", False), ("codex crashed", False)):
            self.store.upsert_external_agent_availability(project_id="p3b_test", agent_kind="codex", status="UNAVAILABLE", reason=reason)
            av = self.store.get_external_agent_availability("p3b_test", "codex")
            self.assertEqual(engine._tool_outage_over_at("p3b_test", av) is not None, comes_back, reason)

    def test_without_the_internet_a_tool_that_says_not_signed_in_is_not_believed(self):
        engine = self.engine(("codex",))
        there = [False]
        engine.internet_is_there = lambda: there[0]
        os.environ["MOCK_CODEX_AUTH_BROKEN"] = "1"
        self.assertEqual(self.step(engine)["action"], "WAITING_FOR_INTERNET")
        self.assertNotEqual(self.tool(), "UNAVAILABLE")
        there[0] = True
        del os.environ["MOCK_CODEX_AUTH_BROKEN"]
        self.assertEqual(self.step(engine)["action"], "TASK_COMPLETED")

        run = types.SimpleNamespace(status=ExternalAgentStatus.FAILED, error_message="error: authentication failed or timed out", agent_kind="codex")
        self.assertTrue(engine._internet_cut_it_off("p3b_test", "T2", run))  # it is signed in after all
        os.environ["MOCK_CODEX_AUTH_BROKEN"] = "1"
        self.assertFalse(engine._internet_cut_it_off("p3b_test", "T2", run))

    def test_words_alone_are_believed_a_few_times_only(self):
        engine = self.engine()
        run = types.SimpleNamespace(status=ExternalAgentStatus.FAILED, error_message="API Error: Connection error.")
        self.assertTrue(engine._internet_cut_it_off("p3b_test", "T1", run))
        cuts = [{"task_id": "T1", "reason": "INTERNET_CUT"}] * 6
        with mock.patch.object(engine.store, "list_external_agent_handoffs", return_value=cuts):
            self.assertFalse(engine._internet_cut_it_off("p3b_test", "T1", run))
            self.assertTrue(engine._internet_cut_it_off("p3b_test", "T2", run))
        run.error_message = "tests failed"
        self.assertFalse(engine._internet_cut_it_off("p3b_test", "T1", run))


class ServiceTests(unittest.TestCase):
    setUp = chat_tests.ChatToFinishedTests.setUp
    answer = chat_tests.ChatToFinishedTests.answer
    store = chat_tests.ChatToFinishedTests.store
    chat = chat_tests.ChatToFinishedTests.chat
    say = chat_tests.ChatToFinishedTests.say
    work = chat_tests.ChatToFinishedTests.work

    def service(self):
        """The background service of the project, after the first message (that one writes the rules of the project)."""
        entry, store = self.rt.registry.open_project_store("mine")
        svc = LocalExecutionService(
            config=ServiceConfig(project_id="mine", state_dir=entry.state_dir, workspace_dir=entry.workspace_path, mode="live",
                                 require_valid_authorization=True, install_signal_handlers=False),
            store=store, engine=self.rt.build_engine(entry, store), boundary=self.rt.operator_boundary,
            contract=ProjectVerificationContract.from_json_file(contract_path(entry.workspace_path)))
        self.addCleanup(svc.shutdown)
        return svc, store

    def look(self, store, running=True):
        mid = store.list_messages_with_metadata_key("mine", "build_run")[-1]["message_id"]
        worker = {"service_running": running, "latest_worker": store.get_latest_service_worker("mine")}
        return describe_run(store, "mine", store.get_conversation_message(mid)["metadata"]["build_run"], worker=worker)

    def test_the_work_waits_for_the_internet_and_goes_on_by_itself(self):
        self.say("mine", self.chat("mine"), chat_tests.ASK)
        svc, store = self.service()
        there = [False]
        svc.internet_is_there = lambda: there[0]
        calls = len(self.transport.calls)
        for _ in range(4):
            self.assertTrue(svc.run_single_cycle()["should_wait"])
        self.assertEqual(len(self.transport.calls), calls)  # nothing was tried, so nothing was used up
        self.assertEqual(self.look(store)["phase"], "WAITING_INTERNET")
        events = [e["event_type"] for e in store.list_service_events(project_id="mine")]
        self.assertEqual(events.count("WAITING_FOR_INTERNET"), 1)

        there[0] = True
        for _ in range(12):
            if svc.run_single_cycle()["cycle_state"] == "COMPLETED_VERIFIED":
                break
        self.assertEqual(self.look(store)["phase"], "FINISHED")

    def test_without_work_nobody_looks(self):
        self.say("mine", self.chat("mine"), chat_tests.ASK)
        svc, _ = self.service()
        svc.internet_is_there = mock.Mock(side_effect=AssertionError("must not look"))
        svc.store.project_completion_blockers = lambda pid: []
        with mock.patch("integration.local_execution_service.open_runs", return_value=[]):
            self.assertFalse(svc._no_internet())

    def test_a_fault_of_its_own_is_said_as_such(self):
        self.say("mine", self.chat("mine"), chat_tests.ASK)
        svc, store = self.service()
        with mock.patch.object(svc, "run_single_cycle", side_effect=ValueError("too big")), self.assertRaises(ValueError):
            svc.run_forever()
        worker = store.get_latest_service_worker("mine")
        self.assertIn("too big", worker["last_error"])
        self.assertIn("SERVICE_FAILED", [e["event_type"] for e in store.list_service_events(project_id="mine")])
        state = self.look(store, running=False)
        self.assertEqual((state["phase"], state["reason"]), ("NOT_RUNNING", "OWN_ERROR"))

    def test_a_change_in_a_project_far_bigger_than_the_room_is_planned(self):
        self.say("mine", self.chat("mine"), chat_tests.ASK)
        self.work("mine")
        folder = self.rt.registry.resolve_project("mine").workspace_path
        for i in range(60):
            (folder / f"src/page_{i}.py").write_text(f"# page {i}\n" + "x = 1\n" * 1500, encoding="utf-8")
        contract = ProjectVerificationContract.from_json_file(contract_path(folder))
        context = LunaSolWorkflowEngine._collect_luna_planning_context(folder, contract)
        self.assertLessEqual(_bytes(context), 31000)
        self.assertIn("src/page_59.py", json.dumps(context))

        self.architect = "[[BUILD_HERE]]\nIt also counts lines."
        cid = self.store("mine").list_messages_with_metadata_key("mine", "build_run")[-1]["conversation_id"]
        self.say("mine", cid, "now add a line counter")
        plans = [c for c in self.transport.calls if c["turn_type"] == "plan"]
        self.work("mine")
        self.assertGreater(len([c for c in self.transport.calls if c["turn_type"] == "plan"]), len(plans))
        self.assertEqual(self.look(self.store("mine"))["phase"], "FINISHED")


class TrayTests(unittest.TestCase):
    def test_the_tray_knows_the_state(self):
        self.assertIn("no_internet", Path(tray_work.__file__).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
