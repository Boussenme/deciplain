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
from integration.chat_build import closing_lines, completion_quality, describe_run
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

    def site_review(self, *, answer, previous=None, pages=None, repair_status="COMPLETED_VERIFIED"):
        """Use a real static site with controlled independent-review results; never dispatch to providers."""
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        workspace = Path(td.name)
        page = "<main><h1>Shirts</h1>" + "<p>Linen keeps you cool on hot days and dries fast after washing.</p>" * 4 + "</main>"
        for name, body in (pages or {"index.html": page}).items():
            (workspace / name).write_text(body, encoding="utf-8")
        store = SimpleNamespace(get_project=lambda pid: {"workspace_path": str(workspace), "objective": "Create ShirtTalk"},
                                get_active_global_rejection_hold=lambda pid: None, get_active_project_execution_policy=lambda pid: None,
                                record_orchestrator_event=mock.Mock(), list_tasks=lambda pid: [])
        backlog = mock.Mock()
        backlog.get.return_value = {"status": repair_status}
        backlog.enqueue.return_value = {"work_item": {"work_item_id": "repair"}}
        message = {"metadata": {"build_run": {"status": "STARTED", **(previous or {})}}, "conversation_id": "c", "message_id": "m"}
        with mock.patch("integration.last_look.run_tasks", return_value=[{"scope_paths": ["web/"]}]), \
                mock.patch("integration.last_look.set_run") as save, mock.patch("integration.last_look.WorkBacklog", return_value=backlog), \
                mock.patch("integration.last_look._ask", return_value=answer) as ask:
            result = last_look.take(None, store, "p", SimpleNamespace(permitted_capabilities=()), message)
        return result, save, ask, backlog

    @staticmethod
    def complete_review(**changes):
        pictures = [".deciplain/desktop.png", ".deciplain/phone.png"]
        return {"missing": [], "only_you": [], "points": 9.0, "scores": {"design": 9, "originality": 9, "craft": 9, "function": 9},
                "captured_screenshots": pictures, "reviewed_screenshots": pictures, "workflow_checks": ["Open an article - index.html - link and content work"],
                "tool": "antigravity", **changes}

    def test_a_high_average_cannot_hide_a_failed_category_or_open_findings(self):
        finding = {"title": "Funny shirt shows a blank tee", "what": "Use the actual printed shirt."}
        answer = self.complete_review(missing=[finding], points=8.1, scores={"design": 7, "originality": 9, "craft": 8, "function": 9})
        result, _, ask, backlog = self.site_review(answer=answer, previous={"look": {"rounds": 2, "points": 8.1, "found": [finding["title"]]}})
        self.assertEqual(ask.call_count, 1)  # the earlier average must not skip this review
        backlog.enqueue.assert_not_called()  # a repair would have no remaining independent review
        self.assertEqual(result["look"]["state"], "INCOMPLETE")
        self.assertIn(finding["title"], result["look"]["left"])
        self.assertIn("Design rated 7/10 (requires 8)", result["look"]["left"])
        self.assertEqual(completion_quality(result, {"phase": "FINISHED", "verified": True})["phase"], "QUALITY_INCOMPLETE")
        # No explicit findings is still a failed category.
        result, *_ = self.site_review(answer={**answer, "missing": []})
        self.assertEqual(result["look"]["state"], "INCOMPLETE")

    def test_a_repair_is_confirmed_again_before_a_successful_review(self):
        finding = {"title": "Funny shirt shows a blank tee", "what": "Use a real printed shirt."}
        result, saved, _, backlog = self.site_review(answer=self.complete_review(missing=[finding]))
        self.assertIsNone(result)
        self.assertIn(finding["title"], saved.call_args.kwargs["run"]["look"]["left"])
        backlog.enqueue.assert_called_once()
        pending = saved.call_args.kwargs["run"]
        result, *_ = self.site_review(answer=self.complete_review(), previous=pending)
        self.assertEqual((result["look"]["state"], result["look"]["left"]), ("DONE", []))
        self.assertEqual(completion_quality(result, {"phase": "FINISHED", "verified": True})["phase"], "FINISHED")

    def test_unavailable_review_or_inadequate_evidence_is_never_a_clean_pass(self):
        for answer in (None, self.complete_review(scores=None), self.complete_review(captured_screenshots=[]),
                       self.complete_review(reviewed_screenshots=[".deciplain/desktop.png"]), self.complete_review(workflow_checks=[])):
            result, *_ = self.site_review(answer=answer)
            self.assertEqual(result["look"]["state"], "NOT_POSSIBLE", answer)
            self.assertEqual(completion_quality(result, {"phase": "FINISHED", "verified": True})["phase"], "QUALITY_UNVERIFIED")
        result, _, _, backlog = self.site_review(answer=None, previous={"look": {"rounds": 2, "found": ["Photo missing"], "points": 8.1}})
        self.assertIn("Photo missing", result["look"]["left"])
        backlog.enqueue.assert_not_called()

    def test_saved_history_reports_the_real_quality_state(self):
        saved = {"status": "FINISHED", "look": {"rounds": 3, "state": "DONE", "points": 8.1, "found": ["Blank shirt"]},
                 "final": {"phase": "FINISHED", "done": 4, "total": 4, "verified": True}}
        state = describe_run(None, "p", saved)
        self.assertEqual((state["phase"], state["verified"], state["done"]), ("QUALITY_INCOMPLETE", False, 4))
        self.assertIn("Blank shirt", state["quality_findings"])
        saved["look"]["found"] = []
        self.assertEqual(describe_run(None, "p", saved)["phase"], "QUALITY_UNVERIFIED")
        self.assertEqual(completion_quality({}, {"phase": "FINISHED", "verified": False})["phase"], "QUALITY_UNVERIFIED")

    def test_broken_links_are_found_even_without_an_independent_review(self):
        page = "<main><h1>Shirts</h1>" + "<p>Linen keeps you cool on hot days and dries fast after washing.</p>" * 4 + '<img src="missing.png"></main>'
        result, saved, _, backlog = self.site_review(answer=None, pages={"index.html": page})
        self.assertIsNone(result)
        self.assertIn("Links or pictures lead nowhere", saved.call_args.kwargs["run"]["look"]["left"])
        backlog.enqueue.assert_called_once()

    def test_client_rendered_home_must_populate_its_root(self):
        shell = '<html><body><div id="root"></div><script src="/app.js"></script></body></html>'
        with tempfile.TemporaryDirectory() as td:
            site = Path(td)
            (site / "index.html").write_text(shell, encoding="utf-8")
            with mock.patch("integration.web_build.rendered_home", return_value=shell):
                self.assertEqual(last_look._empty_page(site, rendered=True)["title"], "The homepage stays empty in the browser")
            with mock.patch("integration.web_build.rendered_home", return_value=shell.replace('<div id="root"></div>', '<div id="root"><h1>Shirts</h1></div>')):
                self.assertIsNone(last_look._empty_page(site, rendered=True))

    def test_an_email_template_is_not_a_missing_website(self):
        self.assertFalse(last_look._site_task({"scope_paths": ["templates/message.html"]}))

    def test_static_review_checks_all_sampled_pages_not_only_the_homepage(self):
        page = "<main><h1>Shirts</h1>" + "<p>Linen keeps you cool on hot days and dries fast after washing.</p>" * 4 + "</main>"
        result, *_ = self.site_review(answer=self.complete_review(), pages={"index.html": page, "article.html": page})
        self.assertEqual(result["look"]["state"], "NOT_POSSIBLE")
        self.assertIn("The actual desktop and phone screenshots were not all captured and reviewed.", result["look"]["evidence_gaps"])


if __name__ == "__main__":
    unittest.main()
