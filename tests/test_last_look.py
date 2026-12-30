"""The last look at a finished project: what the coding tool is asked, what of its answer counts, and that it works on a copy only."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from integration import free_photos, last_look
from integration.antigravity_adapter import AntigravityAgentAdapter
from integration.chat_build import closing_lines
from integration.claude_code_adapter import ClaudeCodeAgentAdapter
from integration.external_agent_controller import ExternalAgentController, _put_page_pictures


class LastLookTests(unittest.TestCase):
    def test_new_pictures_the_judge_asks_for_are_named_for_the_repair(self):
        said = {"missing": [{"title": "Poor photo", "what": "x"}], "only_you": [], "pictures": ["linen shirt (white; on a line)", 7, " "]}
        answer = last_look.read_answer(json.dumps(said))
        self.assertEqual(answer["pictures"], ["linen shirt (white, on a line)"])
        order = last_look.work_order("A blog", answer["missing"], answer["pictures"], "soft light")
        self.assertEqual((free_photos.entries(order), free_photos.style(order)), ([("linen shirt", "white, on a line")], "soft light"))
        self.assertNotIn("pictures", last_look.read_answer(json.dumps({**said, "missing": []})))
        self.assertEqual(free_photos.entries(last_look.work_order("A blog", answer["missing"])), [])

    def test_an_answer_that_cannot_be_read_is_not_a_good_one(self):
        for text in ("", "All good!", "{}", '{"missing": "none"}', '{"missing": [{"title": "x"'):
            self.assertIsNone(last_look.read_answer(text), text)
        self.assertEqual(last_look.read_answer('Here: {"missing": [], "only_you": ["Add a key", " "]} Bye'), {"missing": [], "only_you": ["Add a key"]})
        many = last_look.read_answer(json.dumps({"missing": [{"title": "t" * 300, "what": "a\n b"}] * 20 + ["no"]}))
        self.assertEqual((len(many["missing"]), len(many["missing"][0]["title"]), many["missing"][0]["what"]), (last_look.MAX_POINTS, 100, "a b"))

    def test_only_tools_the_owner_allowed_and_that_are_ready_are_asked(self):
        tools = [{"tool": "antigravity", "usable_now": True, "models": ["gemini-4-neon-high", "gemini-4-neon-low"]},
                 {"tool": "codex", "usable_now": True, "models": []}, {"tool": "claude_code", "usable_now": True, "models": ["sonnet"]}]
        store = SimpleNamespace(get_active_project_execution_policy=lambda pid: {"approved_external_agents": ["antigravity", "claude_code"]},
                                get_project=lambda pid: {"workspace_path": "/x"}, list_external_agent_runs=lambda pid: [], list_tasks=lambda pid: [], record_orchestrator_event=lambda **k: None)
        asked = []

        def look(tool, question, **kw):
            asked.append((tool, kw["model"], ".deciplain/" in question(["a.png"]), ".deciplain/" in question([])))
            if tool == "antigravity":
                raise subprocess.TimeoutExpired("x", 1)
            return '{"missing": []}'

        engine = SimpleNamespace(_coding_tools_for_planning=lambda pid: tools, external_agent_controller=SimpleNamespace(look_at_a_copy=look))
        self.assertEqual(last_look._ask(engine, store, "p", None, "a shop")["tool"], "claude_code")  # the second one, as the first did not answer
        self.assertEqual(asked, [("antigravity", "gemini-4-neon-high", True, False)] * 2 + [("claude_code", "sonnet", True, False)])
        store.get_active_project_execution_policy = lambda pid: None
        self.assertIsNone(last_look._ask(engine, store, "p", None, "a shop"))
        self.assertEqual(len(asked), 3)

    def test_the_tool_works_on_a_copy_that_is_thrown_away(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "ws"
            ws.mkdir()
            (ws / "index.html").write_text("<h1>Hi</h1>")
            used = []

            def run(kind, args, *, timeout, account, asks, folder):
                used.append(folder)
                self.assertEqual((folder / "index.html").read_text(), "<h1>Hi</h1>")
                (folder / "index.html").write_text("changed")
                return subprocess.CompletedProcess(args, 0, json.dumps({"result": "seen " + asks}), "")

            ctl = ExternalAgentController.__new__(ExternalAgentController)
            ctl.account_store = None
            ctl.get_adapter = lambda kind: ClaudeCodeAgentAdapter()
            ctl.resolve_account = lambda kind: None
            ctl._run_cli_once = run
            with mock.patch("integration.external_agent_controller._put_page_pictures", return_value=["p.png"]):
                said = ctl.look_at_a_copy("claude_code", lambda pictures: str(pictures), workspace=ws, contract=SimpleNamespace(exclude_paths=None))
            self.assertTrue(said.startswith("seen ['p.png']"))
            for told in ("Commands are switched off", "do NOT start helpers", "at most 15 files", "index.html"):  # else it looks for the files with a helper and waits for ever
                self.assertIn(told, said)
            self.assertEqual((ws / "index.html").read_text(), "<h1>Hi</h1>")
            self.assertFalse(used[0].exists())
            ctl.get_adapter = lambda kind: object()
            self.assertEqual(ctl.look_at_a_copy("codex", str, workspace=ws, contract=None), "")
            ctl.get_adapter = lambda kind: ClaudeCodeAgentAdapter()
            ctl._run_cli_once = lambda *a, **k: subprocess.CompletedProcess([], 1, "", "limit reached")
            with mock.patch("integration.external_agent_controller._put_page_pictures", return_value=[]), self.assertRaisesRegex(RuntimeError, "limit reached"):
                ctl.look_at_a_copy("claude_code", str, workspace=ws, contract=SimpleNamespace(exclude_paths=None))

    def test_the_next_try_uses_another_model_and_every_failure_is_recorded(self):
        tools = [{"tool": "antigravity", "usable_now": True, "models": ["a-high", "b-high", "b-low"], "share_of_limit_left": {"a-high": 0.9, "b-high": 0.4}}]
        events, asked = [], []
        store = SimpleNamespace(list_tasks=lambda pid: [{"description": "a shop"}], get_active_project_execution_policy=lambda pid: {"approved_external_agents": ["antigravity"]},
                                get_project=lambda pid: {"workspace_path": "/x"}, list_external_agent_runs=lambda pid: [], record_orchestrator_event=lambda **k: events.append(k["payload"]))
        engine = SimpleNamespace(_coding_tools_for_planning=lambda pid: tools, external_agent_controller=SimpleNamespace(
            look_at_a_copy=lambda tool, q, **kw: asked.append(kw["model"]) or ("I like it" if len(asked) == 1 else '{"missing": []}')))
        self.assertEqual(last_look._ask(engine, store, "p", None, "a shop")["missing"], [])
        self.assertEqual((asked, [(e["model"], e["why"], e["said"]) for e in events]), (["a-high", "b-high"], [("a-high", "UNREADABLE", "I like it")]))

    def test_the_tool_that_wrote_the_work_is_asked_last_and_pages_get_points(self):
        tools = [{"tool": k, "usable_now": True, "models": ["a-high"]} for k in ("claude_code", "antigravity")]
        questions, runs = [], [{"agent_kind": "claude_code", "status": "COMPLETED", "task_id": "T1"}]
        store = SimpleNamespace(list_tasks=lambda pid: [{"task_id": "T1", "description": "a shop", "work_level": "design", "scope_paths": ["web/"]},
                                                        {"task_id": "T2", "description": "a writer", "work_level": "hard", "scope_paths": ["src/"]}], get_active_project_execution_policy=lambda pid: {"approved_external_agents": ["antigravity", "claude_code"]},
                                get_project=lambda pid: {"workspace_path": "/x"}, record_orchestrator_event=lambda **k: None,
                                list_external_agent_runs=lambda pid: runs)
        said = '{"missing": [{"title": "Flat", "what": "Bigger pictures."}], "scores": {"design": 6, "originality": 5, "craft": 7, "function": 9}}'
        engine = SimpleNamespace(_coding_tools_for_planning=lambda pid: tools, external_agent_controller=SimpleNamespace(
            look_at_a_copy=lambda tool, q, **kw: questions.append((tool, q(["a.png"]))) or said))
        answer = last_look._ask(engine, store, "p", None, "a shop", site=True)
        self.assertEqual((answer["tool"], answer["points"], [p["title"] for p in answer["missing"]]), ("antigravity", 6.7, ["Flat"]))
        self.assertIn("demanding client", questions[0][1])
        last_look._ask(engine, store, "p", None, "a tool")
        self.assertNotIn("demanding client", questions[1][1])
        runs += [{"agent_kind": "antigravity", "status": "COMPLETED", "task_id": "T2"}] * 3  # what works behind the pages does not make it the builder of the pages
        self.assertEqual([t["tool"] for t in last_look._tools(engine, store, "p")], ["antigravity", "claude_code"])
        runs.clear()
        self.assertEqual([t["tool"] for t in last_look._tools(engine, store, "p")], ["antigravity", "claude_code"])

    def test_when_the_next_round_starts(self):
        limits = [{"status": "USAGE_LIMITED", "reset_at_epoch": 5000.0}, {"status": "AVAILABLE", "reset_at_epoch": None}]
        store = SimpleNamespace(list_external_agent_availability=lambda pid: limits)
        self.assertEqual(last_look._wait_until(None, store, "p", 0, 1000.0), 1120.0)  # first a short pause
        self.assertEqual(last_look._wait_until(None, store, "p", 1, 1000.0), 5060.0)  # then until the limit is new
        limits[0]["reset_at_epoch"] = 10**9
        self.assertEqual(last_look._wait_until(None, store, "p", 1, 1000.0), 1000.0 + last_look.LONGEST_WAIT_SECONDS)

    def test_the_commands_can_only_read_and_never_pay(self):
        args, asks = ClaudeCodeAgentAdapter().look_command("Q", "sonnet")
        self.assertEqual((args[args.index("--tools") + 1], asks, args[-2:]), ("Read,Glob,Grep", "Q", ["--model", "sonnet"]))
        self.assertIn("--restricted", args)
        self.assertEqual(ClaudeCodeAgentAdapter.look_answer('{"is_error": true, "result": "limit"}'), "")
        args, asks = AntigravityAgentAdapter().look_command("Q", "gemini-4-neon-high")
        self.assertIs(json.loads(args[args.index("--settings") + 1])["useG1Credits"], False)
        self.assertEqual(json.loads(asks)["message"]["content"], "Q")
        done = '{"event":"init"}\n{"event":"result","result":{"status":"%s","response":"R"}}\n'
        self.assertEqual((AntigravityAgentAdapter.look_answer(done % "SUCCESS"), AntigravityAgentAdapter.look_answer(done % "ERROR")), ("R", ""))
        with self.assertRaises(ValueError):
            AntigravityAgentAdapter().look_command("Q", "--bad")

    def test_plain_pages_get_pictures_too(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "src/deep").mkdir(parents=True)
            for f in ("src/index.html", "src/about.html", "src/deep/index.html"):
                (Path(td) / f).write_text("x")
            with mock.patch("integration.web_build.pictures", return_value=["desktop.png"]) as made:
                self.assertEqual(_put_page_pictures(Path(td)), [".deciplain/desktop.png"])
            self.assertEqual((made.call_args.args[0], made.call_args.kwargs["pages"][:2]), (Path(td) / "src", ["/", "/about.html"]))

    def test_small_changes_get_no_last_look(self):
        message = {"metadata": {"build_run": {"status": "STARTED"}}, "conversation_id": "c", "message_id": "m"}
        with mock.patch("integration.last_look.run_tasks", return_value=[{}] * (last_look.MIN_TASKS - 1)), mock.patch("integration.last_look._ask") as ask:
            self.assertEqual(last_look.take(None, None, "p", None, message), {"status": "STARTED"})
        ask.assert_not_called()
        self.assertEqual(closing_lines({}), [])


if __name__ == "__main__":
    unittest.main()
