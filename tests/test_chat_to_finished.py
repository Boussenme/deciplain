"""One chat message to a finished result: the Guide always hands work over, the Architect decides where it belongs, the work
starts by itself and says when it is finished. Offline, with scripted models."""
import dataclasses
import json
import shutil
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest import mock

from fastapi.testclient import TestClient

from backend.orchestrator_api import get_active_orchestrator_runtime, set_active_orchestrator_runtime
from backend.platform_support import desktop
from integration import live_view
from integration.deciplain_home import contract_path
from integration.chat_build import (
    describe_run, files_of,
    MarkFilter, asks_for_work, build_objective, find_work_request, open_costs, possible_request, split_decision,
)
from integration.live_floodgate_transport import build_workflow_prompts
from integration.local_execution_service import LocalExecutionService, ServiceConfig
from integration.outage_retry import _epoch as next_time, next_try_at
from integration.project_store import ProjectStateStore
from integration.project_verifier import ProjectVerificationContract
from integration.work_backlog import MAX_OBJECTIVE_CHARS, WorkBacklog
from integration.workflow_engine import WorkflowTransportResponse
from test_phase4f_option_a_simplification import _get_step_up
from test_luna_sol_role_orchestration import _make_sample_workspace, _make_test_env, _open_authenticated_client, _RecordingRoleTransport

ASK = "can you build me a word counter, something powerful"
DESIGN = "A small tool that counts words.\n\n- counts normal and empty text"
PLAN = {"project_analysis": "ok", "tasks": [{
    "task_id": "T1", "title": "Write the word counter", "description": "Count words, with tests.", "assigned_role": "sol", "dependencies": [],
    "scope_paths": ["src/word_counter.py", "tests/test_word_counter.py"], "prerequisites": [], "requires_human_approval": False,
    "approval_gate_type": None}]}
CODE = '''### FILE: src/word_counter.py
```python
def count_words(text):
    return len(text.split())
```

### FILE: tests/test_word_counter.py
```python
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from word_counter import count_words


class T(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(count_words("one two  three"), 3)
```
'''


ASKS = ("[[ASK]]\nYou want a word counter.\n\n[[QUESTION: Which language? | English (recommended) = most of your texts | French | Other]]\n"
        "- [[QUESTION: What may it cost? | Nothing | A little = better words]]\n")


class RequestRules(unittest.TestCase):
    def test_questions_are_read_also_when_a_model_writes_them_untidily(self):
        text, d = split_decision("Fine.\n1. **[[QUESTION: Which **colour**?\n- Blue - calm\n- Red – loud\n- Something else]]**\n[[QUESTION: Free words?]]")
        self.assertEqual((text, d["kind"]), ("Fine.", "ask"))
        self.assertEqual(d["questions"], [
            {"text": "Which colour?", "choices": [{"label": "Blue", "hint": "calm"}, {"label": "Red", "hint": "loud"}]},
            {"text": "Free words?", "choices": []}])
        text, d = split_decision("[[ASK]]\n[[QUESTION: One? | a | b")  # cut off
        self.assertEqual((d["kind"], [c["label"] for c in d["questions"][0]["choices"]]), ("ask", ["a", "b"]))
        self.assertTrue(text)
        self.assertEqual(split_decision("[[ASK]]\nWhich one do you want?"), ("Which one do you want?", {"kind": "answer", "title": ""}))
        self.assertEqual(split_decision("[[BUILD_HERE]]\nI build.\n[[QUESTION: a? | b | c]]", may_ask=False), ("I build.", {"kind": "here", "title": ""}))

    def test_what_counts_as_a_request_for_work(self):
        for text in (
            ASK, "can you build me website fast food somthing powerful with menu", "hi, i want an app to track my expenses",
            "I want to build a small game", "please add a dark mode", "Implement and verify a complex feature", "ok now fix the menu button",
            "hey guide, make me a portfolio website please", "make website", "write a to-do list app", "add a comparison page",
            "Fix the bug in the login page. What caused it?",
            # written quickly, with mistakes, the way people chat
            "can you do website for me?", "i want website for fast food", "i need app to track my money", "do me a website for a fast food",
            "i want you do a blog about coffee", "bulid me a website", "i want to creat a blog about fast food", "new project: fast food blog",
            "can we make a website for fast food?", "i want it more modern", "i would like to have a shop online", "put my phone number in the page",
        ):
            self.assertTrue(asks_for_work(text), text)
        for text in (
            "hi", "how do I build a website?", "make a plan for my shop website", "what does this project do?", "Can I make it faster?",
            "don't build anything yet, explain the options", "Analyze the architecture deeply", "Design a reliable implementation plan",
            "should we add a cache?", "write a summary of the project", "just explain how you would build it", "do you make websites?",
            "I want to know if you can build websites", "What tasks are waiting?", "Stop everything, I reject this plan", "make sure you understand",
            "> build me an app\nwhat do you think of this?",
            "i like the website", "i need to test the app", "i want to know how the app works", "i want to see the website",
            "i want to talk about my website", "can you do a review of the app", "i made a website yesterday",
        ):
            self.assertFalse(asks_for_work(text), text)

    def test_a_short_go_means_the_earlier_words(self):
        def said(role, text, **meta):
            return {"sender_role": role, "content_text": text, "metadata": meta}

        asked = [said("owner", "build me an expense tracker"), said("luna", "It needs…")]
        self.assertEqual(find_work_request("i want to do it for me do it?", asked)["text"], "build me an expense tracker\ni want to do it for me do it?")
        self.assertEqual(find_work_request("yes", asked)["kind"], "go")
        self.assertIsNone(find_work_request("yes", [said("owner", "what is this"), said("luna", "A tool")]))
        self.assertIsNone(find_work_request("ok", [asked[0], said("sol", "design", build_run={"status": "STARTED"})]))  # thanks, not a new order
        self.assertIsNone(find_work_request("do it", asked, work_is_running=True))
        self.assertIsNone(find_work_request("do it", []))
        # a real chat of 26 Dec 2026, in the owner's words
        blog = ("i want to build project about fast food to do do like affilaiete blog and i want the best website possible use your "
                "powerfull things")
        just_do_it = "just do it i don't know detail just think harder and you must know what i want that's all"
        chat = [said("owner", "hi"), said("luna", "Hi!"), said("owner", blog), said("luna", "Which niche?")]
        self.assertEqual(find_work_request(blog, chat[:2]), {"kind": "request", "text": blog})
        self.assertEqual(find_work_request(just_do_it, chat)["text"], f"{blog}\n{just_do_it}")
        self.assertEqual(find_work_request("can you do it?", [*chat, said("owner", just_do_it), said("luna", "Yes.")])["text"],
                         f"{blog}\n{just_do_it}\ncan you do it?")
        for go in ("up to you", "i don't know, you choose", "use the best way and finish it", "you must know what i want"):
            self.assertEqual(find_work_request(go, chat)["text"], f"{blog}\n{go}")
        for no in ("what do you choose?", "do it later", "do it but explain first, don't change anything"):
            self.assertIsNone(find_work_request(no, chat), no)
        talk = [said("owner", "old topic"), said("owner", "my shop needs more colour"), said("owner", "go ahead with that please my friend")]
        self.assertEqual(find_work_request("do it", talk)["text"], "my shop needs more colour\ngo ahead with that please my friend")
        self.assertIsNone(find_work_request("up to you", [said("owner", "what is this"), said("luna", "A tool")]))
        polite = "can you build me a website for a fast food? make it look good"
        self.assertEqual(find_work_request(polite, asked), {"kind": "request", "text": polite})  # "make it" is no "go" here
        self.assertEqual(find_work_request("do it", [said("owner", polite)])["text"], polite)
        question = [asked[0], said("sol", "Which currency?", work_request={}, architect_decision={"kind": "answer"})]
        self.assertEqual(find_work_request("euros and dollars", question)["kind"], "reply")
        self.assertIsNone(find_work_request("why do you ask?", question))

    def test_a_message_the_rules_cannot_place_is_left_to_the_models(self):
        for text in ("the button is broken", "it's not working on my phone", "je veux un site pour mon restaurant",
                     "i don't like the design do somthing better", "use green instead of red"):
            self.assertIsNone(find_work_request(text), text)
            self.assertEqual(possible_request(text), {"kind": "possible", "text": text})
        for text in ("what is broken here", "why is it so slow?", "comment faire un site ?", "don't change the button", "not now, maybe tomorrow",
                     "look at the notes file", "read the README and follow it", "can you explain this project", "i like the website", "ok thanks",
                     "stop everything"):
            self.assertIsNone(possible_request(text), text)

    def test_a_change_after_the_work_is_finished_stands_on_its_own(self):
        done = [{"sender_role": "owner", "content_text": "build me a blog", "metadata": {}},
                {"sender_role": "sol", "content_text": "design", "metadata": {"build_run": {"status": "FINISHED"}}}]
        for text in ("make it look better", "i don't like the colors change them", "the menu is not working on phone fix it"):
            self.assertEqual(find_work_request(text, done)["text"], text)
            self.assertEqual(find_work_request(text)["text"], text)

    def test_marks_are_hidden_wherever_they_stand_and_other_text_is_not(self):
        def stream(text):
            f = MarkFilter()
            return "".join(f.feed(c) for c in text), f.handed_over

        self.assertEqual(stream("Sure [1]!\n[[ESCALATE_TO_SOL: x]] more"), ("Sure [1]!\n", True))
        self.assertEqual(stream("[[BUILD_NEW: Shop]]\nHello [a](b) [[x]]"), ("Hello [a](b) [[x]]", False))
        self.assertEqual(split_decision("**[[BUILD_NEW: Shop]]**\nHello"), ("Hello", {"kind": "new", "title": "Shop"}))
        self.assertEqual(split_decision("Hello [[x]]"), ("Hello [[x]]", None))

    def test_the_owner_s_words_are_never_shortened_for_the_design(self):
        text = build_objective(ASK, "x" * 50_000)
        self.assertTrue(text.startswith(ASK) and len(text) <= MAX_OBJECTIVE_CHARS)

    def test_prompts_only_grow_and_say_what_this_turn_is(self):
        def prompt(role, turn, **payload):
            return build_workflow_prompts(role=role, turn_type=turn, task_id=None, prompt_payload=payload)[0]

        self.assertIn("THIS TURN STARTS WORK", prompt("sol", "conversation", owner_work_request="x"))
        self.assertNotIn("THIS TURN STARTS WORK", prompt("sol", "conversation"))
        self.assertTrue(prompt("luna", "conversation", owner_work_request="x").startswith(prompt("luna", "conversation")))
        self.assertIn("PLAN ONLY WHAT THE OBJECTIVE ASKS FOR", prompt("sol", "plan"))


class ChatToFinishedTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.addCleanup(set_active_orchestrator_runtime, get_active_orchestrator_runtime())
        self.tmp = Path(td.name)
        self.node: Optional[object] = None  # most tests: a computer without Node.js, where packages are never offered
        patched = mock.patch("backend.chat_build_start.find_node", lambda: self.node)
        patched.start()
        self.addCleanup(patched.stop)
        self.guide = "[[ESCALATE_TO_SOL: The owner wants a word counter. Sol designs it.]]"
        self.architect = f"[[BUILD_HERE]]\n{DESIGN}"
        self.assessment = ""
        self.down, self.down_status = False, 402
        self.down_models: set = set()
        self.transport = _RecordingRoleTransport(self.answer)
        self.folder = _make_sample_workspace(self.tmp)
        env = _make_test_env(self.tmp, self.folder, self.transport, with_tasks=False)
        self.rt = env["rt"]
        self.spawned: List[Any] = []
        self.rt.worker_spawner = lambda cmd, cwd: self.spawned.append(cmd) or 4242
        self.client, self.headers = _open_authenticated_client(self.rt)
        self.rt.registry.create_isolated_workspace(project_id="mine", label="Mine")

    def answer(self, **kw: Any) -> WorkflowTransportResponse:
        turn = kw["turn_type"]
        if turn == "conversation" and kw["model"].model_id in self.down_models:
            text = ""
        elif turn == "conversation":
            text = self.guide if kw["role"] == "luna" else self.architect
            for part in (text[:9], text[9:]):
                if kw["on_text_delta"]:
                    kw["on_text_delta"](part)
        elif turn == "plan":
            text = json.dumps(PLAN)
        elif turn == "recovery_probe":
            text = "I am here."
        elif turn == "post_execution_eval":
            text = self.assessment or json.dumps({"evaluated_task_id": kw["task_id"], "outcome_assessment": "passed", "next_step_decision": "complete_project",
                               "recommended_next_task_id": None, "summary": "Works.", "owner_message": "Works."})
        elif turn == "sol_review":
            text = json.dumps({"approved": True, "summary": "ok", "blockers": [], "next_action": "promote", "owner_question": None})
        else:
            text = CODE
        if self.down and kw["role"] == "sol" or kw["model"].model_id in self.down_models:
            return WorkflowTransportResponse(
                model_id=kw["model"].model_id, attempt_id=f"a{len(self.transport.calls)}", http_status=self.down_status, completed=False, response_text="",
                error_message=f"HTTP {self.down_status}: no answer", response_origin="SIMULATED_OFFLINE_FIXTURE", source_reference="offline",
                is_live_paid_call=False)
        return WorkflowTransportResponse(
            model_id=kw["model"].model_id, attempt_id=f"a{len(self.transport.calls)}", http_status=200, completed=True, response_text=text,
            response_origin="SIMULATED_OFFLINE_FIXTURE", source_reference="offline", provider_request_id=None, is_live_paid_call=False)

    def store(self, pid: str) -> ProjectStateStore:
        return self.rt.registry.open_project_store(pid)[1]

    def chat(self, pid: str) -> str:
        r = self.client.post(f"/api/orchestrator/projects/{pid}/conversations", json={"title": "c"}, headers=self.headers)
        return r.json()["conversation"]["conversation_id"]

    def say(self, pid: str, cid: str, text: str) -> Dict[str, Any]:
        r = self.client.post(f"/api/orchestrator/projects/{pid}/conversations/{cid}/messages", json={"content": text}, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def run_of(self, body: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return body["reply_message"]["metadata"].get("build_run")

    def state(self, pid: str, mid: str) -> Dict[str, Any]:
        return self.client.get(f"/api/orchestrator/projects/{pid}/build-runs/{mid}", headers=self.headers).json()["state"]

    def work(self, pid: str, cycles: int = 12) -> None:
        entry, store = self.rt.registry.open_project_store(pid)
        svc = LocalExecutionService(
            config=ServiceConfig(project_id=pid, state_dir=entry.state_dir, workspace_dir=entry.workspace_path, mode="live",
                                 require_valid_authorization=True, install_signal_handlers=False),
            store=store, engine=self.rt.build_engine(entry, store), boundary=self.rt.operator_boundary,
            contract=ProjectVerificationContract.from_json_file(contract_path(entry.workspace_path)))
        try:
            for _ in range(cycles):
                if svc.run_single_cycle()["cycle_state"] == "COMPLETED_VERIFIED":
                    break
        finally:
            svc.shutdown()

    def test_one_message_is_enough_until_the_finished_message(self):
        cid = self.chat("mine")
        body = self.say("mine", cid, ASK)
        reply = body["reply_message"]
        self.assertEqual((reply["sender_role"], reply["content_text"]), ("sol", DESIGN))
        self.assertEqual(reply["metadata"]["handoff_evidence"]["handoff_brief"], "The owner wants a word counter. Architect designs it.")
        self.assertEqual(self.run_of(body)["status"], "STARTED")
        self.assertTrue(body["worker_wakeup"]["started"])
        self.assertEqual(len(self.spawned), 1)
        self.assertTrue(self.store("mine").get_project("mine")["objective"].startswith(ASK))
        self.assertEqual(self.state("mine", reply["message_id"])["phase"], "PLANNING")

        self.guide, guide, calls = "You are welcome.", self.guide, len(self.transport.calls)
        self.say("mine", cid, "ok thanks")  # only a word of thanks
        self.assertEqual((len(self.transport.calls), len(self.spawned)), (calls + 1, 1))

        self.guide = guide
        self.work("mine")
        entry = self.rt.registry.resolve_project("mine")
        self.assertTrue((entry.workspace_path / "src/word_counter.py").is_file())
        messages = self.store("mine").list_conversation_messages(cid)
        state = self.state("mine", reply["message_id"])
        self.assertEqual((state["phase"], state["tests_passed"]), ("FINISHED", 1))
        closing = [m for m in messages if m["metadata"].get("finished_run_of") == reply["message_id"]]
        self.assertEqual(len(closing), 1)
        for part in ("**Finished.**", "1 test passed", "Write the word counter", "`src/word_counter.py`", str(entry.workspace_path)):
            self.assertIn(part, closing[0]["content_text"])

        self.architect = "[[BUILD_HERE]]\nIt also counts lines."
        again = self.say("mine", cid, "now add a line counter")
        self.assertEqual(self.run_of(again)["status"], "STARTED")
        self.assertEqual([i["approval"]["provenance"] for i in WorkBacklog(self.store("mine")).list("mine")], ["OWNER_CHAT_MESSAGE"])

    def finished_project(self):
        cid = self.chat("mine")
        self.say("mine", cid, ASK)
        self.work("mine")
        return cid, self.rt.registry.resolve_project("mine").workspace_path, self.store("mine")

    def empty(self, folder: Path, *, keep: tuple = ()) -> None:
        for p in list(folder.iterdir()):
            if p.name not in keep:
                shutil.rmtree(p) if p.is_dir() else p.unlink()

    def test_an_emptied_folder_starts_from_the_beginning_in_the_same_project(self):
        cid, folder, store = self.finished_project()
        self.assertEqual({t["status"] for t in store.list_tasks("mine")}, {"COMPLETED"})
        old_ids = {t["task_id"] for t in store.list_tasks("mine")}
        for how, new_chat, mark in (("emptied", True, "[[BUILD_HERE]]"), ("deleted", False, "[[BUILD_NEW: Shirts]]"), ("rules_kept", False, "")):
            with self.subTest(how):
                self.architect = f"{mark}\n{DESIGN}"
                before = len(store.list_conversation_messages(cid))
                shutil.rmtree(folder) if how == "deleted" else self.empty(folder, keep=("verification_contract.json",) if how == "rules_kept" else ())
                talk = self.chat("mine") if new_chat else cid
                spawned = len(self.spawned)
                body = self.say("mine", talk, ASK)
                self.assertEqual(self.run_of(body)["status"], "STARTED")  # no question, no "Allow and start"
                self.assertEqual(self.run_of(body)["project_id"], "mine")
                self.assertEqual(len(self.spawned), spawned + 1)
                self.assertTrue(contract_path(folder).is_file())
                self.assertEqual({t["status"] for t in store.list_tasks("mine") if t["task_id"] in old_ids}, {"SUPERSEDED"})
                asked = json.dumps([c["prompt_payload"] for c in self.transport.calls if c["turn_type"] == "conversation" and c["role"] == "sol"][-1])
                self.assertIn("begin from nothing", asked)
                self.work("mine")
                self.assertTrue((folder / "src/word_counter.py").is_file())
                self.assertEqual(self.state("mine", body["reply_message"]["message_id"])["phase"], "FINISHED")
                self.assertGreaterEqual(len(store.list_conversation_messages(cid)), before)  # the old chat is still there
                old_ids = {t["task_id"] for t in store.list_tasks("mine")}
        events = [e["event_type"] for e in store.list_orchestrator_events("mine", limit=900)]
        self.assertEqual(events.count("PROJECT_STARTED_OVER"), 3)

    def test_the_project_folder_holds_only_the_project(self):
        cid, folder, store = self.finished_project()
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["src", "tests"])
        # a project from before: its rules move to Deciplain's own place, and the permission stays as it is
        kept, policy = contract_path(folder), store.get_active_project_execution_policy("mine")["policy_id"]
        (folder / kept.name).write_bytes(kept.read_bytes())
        kept.unlink()
        self.assertEqual(contract_path(folder).parent, folder)
        self.guide = "It counts words."
        self.say("mine", cid, "what does this project do?")
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["src", "tests"])
        self.assertEqual((contract_path(folder), store.get_active_project_execution_policy("mine")["policy_id"]), (kept, policy))
        # a file of that name in the project never replaces the rules
        (folder / kept.name).write_text('{"allowed_write_paths": ["/"]}')
        self.assertEqual(contract_path(folder), kept)

    def test_only_the_lost_rules_file_is_put_back(self):
        cid, folder, store = self.finished_project()
        self.guide = "It counts words."
        self.say("mine", cid, "what does this project do?")  # the valid rules are remembered here
        rules = contract_path(folder)
        kept = rules.read_bytes()
        rules.unlink()
        self.say("mine", cid, "what does this project do?")
        self.assertEqual(rules.read_bytes(), kept)
        self.assertEqual({t["status"] for t in store.list_tasks("mine")}, {"COMPLETED"})

    def test_changed_rules_and_a_paused_permission_are_never_replaced(self):
        cid, folder, store = self.finished_project()
        rules = contract_path(folder)
        kept = rules.read_bytes()
        rules.write_bytes(kept + b"\n")
        r = self.client.post(f"/api/orchestrator/projects/mine/conversations/{cid}/messages", json={"content": ASK}, headers=self.headers)
        self.assertNotEqual(r.status_code, 200)
        self.assertEqual(rules.read_bytes(), kept + b"\n")
        rules.write_bytes(kept)
        policy = store.get_active_project_execution_policy("mine")
        store.update_project_execution_policy_status(policy["policy_id"], "PAUSED")
        self.empty(folder)
        self.client.post(f"/api/orchestrator/projects/mine/conversations/{cid}/messages", json={"content": ASK}, headers=self.headers)
        self.assertEqual(list(folder.iterdir()), [])
        self.assertEqual({t["status"] for t in store.list_tasks("mine")}, {"COMPLETED"})

    def test_an_old_stop_does_not_hold_up_a_new_order(self):
        cid, folder, store = self.finished_project()
        store.set_operator_run_state("mine", "STOPPED")
        self.empty(folder)
        spawned = len(self.spawned)
        body = self.say("mine", cid, ASK)
        self.assertTrue(body["worker_wakeup"]["started"])
        self.assertEqual(len(self.spawned), spawned + 1)
        store.set_operator_run_state("mine", "STOPPED")  # now there is open work: the stop counts
        self.architect = "[[BUILD_HERE]]\nIt also counts lines."
        self.assertFalse(self.say("mine", cid, "now add a line counter")["worker_wakeup"]["started"])
        self.assertEqual(store.get_project("mine")["operator_run_state"], "STOPPED")

    def test_a_folder_that_is_not_really_empty_or_is_in_use_is_left_alone(self):
        from backend.start_over import look_at_the_folder

        cid, folder, store = self.finished_project()
        entry = self.rt.registry.resolve_project("mine")
        look = lambda: look_at_the_folder(self.rt, entry, store, actor="owner")  # noqa: E731
        done = lambda: {t["status"] for t in store.list_tasks("mine")} == {"COMPLETED"}  # noqa: E731
        self.assertIsNone(look())
        kept = self.tmp / "kept"
        shutil.move(folder, kept)
        folder.mkdir()
        (folder / "photos").mkdir()
        (folder / "photos/holiday.jpg").write_bytes(b"x")  # a file of the owner: not empty; without a copy of the rules nothing is done
        (Path(entry.state_dir) / "rules_copy.json").unlink()
        self.assertIsNone(look())
        shutil.rmtree(folder / "photos")
        with mock.patch("backend.start_over.os.walk", side_effect=PermissionError("no access")):
            self.assertIsNone(look())
        busy = {"service_running": True, "latest_worker": {"current_task_id": "T1", "status": "RUNNING"}}
        with mock.patch("backend.start_over.inspect_local_service_status", return_value=busy):
            self.assertIsNone(look())
        with mock.patch.object(type(store), "get_active_global_rejection_hold", return_value={"hold_id": "h"}):
            self.assertIsNone(look())
        self.assertEqual((list(folder.iterdir()), done()), ([], True))
        folder.rmdir()
        with mock.patch("backend.start_over.Path.home", return_value=self.tmp / "elsewhere"), \
                mock.patch("backend.start_over.Path.iterdir", return_value=iter(())):
            self.assertIsNone(look())  # an empty place outside the home folder: maybe a disk that is not connected
        self.assertFalse(folder.exists())
        self.assertEqual(look(), "EMPTIED")
        self.assertFalse(done())

    def answers_of_the_last_look(self, *answers: Any) -> List[str]:
        """The last look gives these answers, one after the other. None: no tool could look."""
        left, seen = list(answers), []

        def ask(engine, store, pid, contract, request, **_kw):
            seen.append(request)
            run = store.list_messages_with_metadata_key(pid, "build_run")[-1]
            self.phases.append(self.state(pid, run["message_id"])["phase"])
            said = left.pop(0)
            return said() if callable(said) else said

        self.phases: List[str] = []
        for name, value in (("_ask", ask), ("MIN_TASKS", 1)):
            p = mock.patch(f"integration.last_look.{name}", value)
            p.start()
            self.addCleanup(p.stop)
        return seen

    def test_what_the_last_look_finds_is_built_before_finished(self):
        missing = {"missing": [{"title": "The search is missing", "what": "Add it to the first page."}], "only_you": ["Add your affiliate tag"], "tool": "claude_code"}
        seen = self.answers_of_the_last_look(missing, {"missing": [], "only_you": ["Add your affiliate tag"], "tool": "claude_code"})
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        self.work("mine", 20)
        self.assertEqual((len(seen), self.phases), (2, ["LAST_LOOK", "LAST_LOOK"]))
        self.assertTrue(seen[0].startswith(ASK))
        state = self.state("mine", mid)
        self.assertEqual((state["phase"], state["done"], state["total"]), ("FINISHED", 2, 2))
        item = WorkBacklog(self.store("mine")).list("mine")[0]
        self.assertEqual((item["status"], item["approval"]["provenance"]), ("COMPLETED_VERIFIED", "LAST_LOOK_AT_OWNER_REQUEST"))
        self.assertIn("The search is missing: Add it to the first page.", item["objective_text"])
        plan = [c["prompt_payload"] for c in self.transport.calls if c["turn_type"] == "plan"][-1]
        self.assertIn("not by the owner", json.dumps(plan))
        closing = [m["content_text"] for m in self.store("mine").list_conversation_messages(cid) if m["metadata"].get("finished_run_of")]
        self.assertEqual(len(closing), 1)
        for part in ("It found 1 thing to finish, and it was built too.", "**Only you can do this**\n- Add your affiliate tag"):
            self.assertIn(part, closing[0])

    def cut_off(self, *, started_seconds_ago: float = 60) -> Any:
        """A started run whose background service is gone."""
        from backend import keep_going

        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        self.spawned.clear()
        with mock.patch.object(keep_going, "JUST_STARTED_SECONDS", -started_seconds_ago):
            self.assertIn(self.state("mine", mid)["phase"], ("PLANNING", "NOT_RUNNING"))
        return keep_going

    def test_work_that_was_cut_off_goes_on_by_itself_but_not_without_end(self):
        keep_going = self.cut_off()
        self.assertEqual((keep_going.look_once(self.rt), self.spawned), ([], []))  # only just started
        with mock.patch.object(keep_going, "JUST_STARTED_SECONDS", -1):
            for _ in range(6):
                keep_going.look_once(self.rt)
        self.assertEqual(len(self.spawned), keep_going.MAX_TRIES)

    def test_stopped_paused_and_finished_work_is_never_started_again(self):
        keep_going = self.cut_off()
        store = self.store("mine")
        with mock.patch.object(keep_going, "JUST_STARTED_SECONDS", -1):
            for state in ("STOPPED", "PAUSED"):
                store.set_operator_run_state("mine", state)
                self.assertEqual(keep_going.look_once(self.rt), [], state)
            store.set_operator_run_state("mine", "RUNNING")
            self.work("mine")
            self.assertEqual((keep_going.look_once(self.rt), self.spawned), ([], []))

    def test_a_look_that_failed_is_tried_again_before_anything_is_called_finished(self):
        """29 Dec 2026: one failed look, and an empty website was called finished."""
        seen = self.answers_of_the_last_look(None, None, {"missing": [], "only_you": [], "tool": "antigravity"})
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        looking = mock.patch("integration.last_look.has_coding_tools", lambda *_a: True)
        looking.start()
        self.addCleanup(looking.stop)
        self.work("mine", 6)
        closing = lambda: [m["content_text"] for m in self.store("mine").list_conversation_messages(cid) if m["metadata"].get("finished_run_of")]  # noqa: E731
        self.assertEqual((len(seen), closing()), (1, []))
        run = self.store("mine").get_conversation_message(mid)["metadata"]["build_run"]
        self.assertEqual((run["status"], run["look"]["state"], run["look"]["tries"]), ("STARTED", "WAITING", 1))
        self.work("mine", 3)
        self.assertEqual(len(seen), 1)  # not before its time
        for _ in range(2):  # its time has come
            run = self.store("mine").get_conversation_message(mid)["metadata"]["build_run"]
            self.store("mine").update_conversation_message(mid, metadata_update={"build_run": {**run, "look": {**run["look"], "retry_at": 0}}})
            self.work("mine", 2)
        self.assertEqual(len(seen), 3)
        self.assertEqual(len(closing()), 1)
        self.assertIn("**Finished.**", closing()[0])

    def test_without_any_coding_tool_nobody_waits_for_a_look(self):
        seen = self.answers_of_the_last_look(None)
        cid = self.chat("mine")
        self.say("mine", cid, ASK)
        with mock.patch("integration.last_look.has_coding_tools", return_value=False):
            self.work("mine")
        self.assertEqual(len(seen), 1)
        self.assertIn("**Built, but verification is incomplete.**", self.store("mine").list_conversation_messages(cid)[-1]["content_text"])

    def test_saved_completion_findings_appear_in_chat_and_status(self):
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        store = self.store("mine")
        run = store.get_conversation_message(mid)["metadata"]["build_run"]
        historical = {**run, "status": "FINISHED", "look": {"state": "DONE", "points": 8.1, "left": ["The shirt is blank"]},
                      "final": {"phase": "FINISHED", "verified": True, "done": 4, "total": 4, "tasks": []}}
        store.update_conversation_message(mid, metadata_update={"build_run": historical})
        result = self.client.get(f"/api/orchestrator/projects/mine/conversations/{cid}/messages", headers=self.headers)
        message = next(message for message in result.json()["messages"] if message["message_id"] == mid)
        final = message["metadata"]["build_run"]["final"]
        self.assertEqual(self.state("mine", mid), final)
        self.assertEqual((final["phase"], final["verified"]), ("QUALITY_INCOMPLETE", False))
        self.assertIn("The shirt is blank", final["quality_findings"])
        self.assertEqual(store.get_conversation_message(mid)["metadata"]["build_run"], historical)

    def test_recover_saved_build_uses_review_findings_and_respects_the_cost_hold(self):
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        self.work("mine")
        store = self.store("mine")
        files = Path(self.rt.registry.resolve_project("mine").workspace_path) / "src" / "word_counter.py"
        original = files.read_bytes()
        completed = store.get_conversation_message(mid)["metadata"]["build_run"]
        store.update_conversation_message(mid, metadata_update={
            "build_run": {**completed, "look": {"state": "INCOMPLETE", "left": ["Count hyphenated words consistently"]}},
        })
        request = "Architect, fix the remaining issues from the latest build in this project. Use the saved files and the final review findings. Check the fixes before finishing."
        url = f"/api/orchestrator/projects/mine/conversations/{cid}/messages"
        data = {"content": request, "recover_build_of": mid}
        calls = len(self.transport.calls)
        self.assertEqual(self.state("mine", mid)["phase"], "QUALITY_INCOMPLETE")
        self.assertEqual(len(self.transport.calls), calls)
        stale = self.client.post(url, headers=self.headers, json={**data, "recover_build_of": "other_build"})
        self.assertEqual((stale.status_code, len(self.transport.calls)), (409, calls))
        with self.rt.reserve_build_recovery("mine", cid):
            duplicate = self.client.post(url, headers=self.headers, json=data)
            self.assertEqual((duplicate.status_code, len(self.transport.calls)), (409, calls))
        active = self.rt.register_active_generation(project_id="mine", conversation_id=cid, stream_id="dummy", message_id="dummy")
        try:
            in_flight = self.client.post(url, headers=self.headers, json=data)
            self.assertEqual((in_flight.status_code, len(self.transport.calls)), (409, calls))
            self.assertFalse(active.cancel_event.is_set())
        finally:
            self.rt.unregister_active_generation(active)
        cost = store.record_external_outcome(
            project_id="mine", task_id=None, role="sol", model_id="m", attempt_id="recovery-cost", outcome_status="UNRESOLVED_LIABILITY",
            details={"dispatched_to_network": True, "turn_type": "plan"},
        )
        blocked = self.client.post(url, headers=self.headers, json=data)
        self.assertEqual((blocked.status_code, len(self.transport.calls)), (409, calls))
        self.assertIn("earlier request may have been charged", blocked.json()["detail"])
        self.assertEqual(open_costs(store, "mine"), [cost])
        settle_url = "/api/orchestrator/projects/mine/ask-models-again"
        with mock.patch("backend.orchestrator_api.try_blocked_models_again") as probe:
            step = _get_step_up(self.client, self.headers, "ask_models_again", "mine")
            pending = self.client.post(settle_url, headers=self.headers, json={"step_up": step, "reconcile_only": True})
            self.assertEqual((pending.status_code, pending.json()["open_costs"]), (200, [cost]))
            step = _get_step_up(self.client, self.headers, "ask_models_again", f"mine:{cost}")
            checked = self.client.post(settle_url, headers=self.headers, json={"step_up": step, "reconcile_only": True, "checked_requests": [cost]})
            self.assertEqual((checked.status_code, checked.json()["open_costs"]), (200, []))
            probe.assert_not_called()

        architect = self.architect
        self.architect = f"[[BUILD_NEW: Another project]]\n{DESIGN}"
        misplaced = self.client.post(url, headers=self.headers, json=data)
        self.assertEqual(self.run_of(misplaced.json())["status"], "NOT_STARTED")
        self.assertEqual(self.run_of(misplaced.json())["project_id"], "mine")
        self.architect = architect
        result = self.client.post(url, headers=self.headers, json=data)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.run_of(result.json())["project_id"], "mine")
        self.assertEqual(self.run_of(result.json())["status"], "STARTED")
        sent = self.transport.calls[-1]["prompt_payload"]
        self.assertEqual(sent["owner_work_request"], request)
        self.assertEqual(sent["build_recovery_context"]["source_message_id"], mid)
        self.assertEqual(sent["build_recovery_context"]["review_findings"], ["Count hyphenated words consistently"])
        self.assertEqual(files.read_bytes(), original)
        retry = self.client.post(url, headers=self.headers, json=data)
        self.assertEqual(retry.status_code, 409)

    def test_an_empty_website_is_never_finished_also_when_no_tool_can_look(self):
        self.answers_of_the_last_look(None, None, None)
        point = {"title": "The website is still an empty page", "what": "The first page only shows: \"Content will follow\"."}
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        workspace = Path(self.rt.registry.resolve_project("mine").workspace_path)
        (workspace / "index.html").write_text("<h1>Content will follow</h1>", encoding="utf-8")
        with mock.patch("integration.last_look.PAUSES_SECONDS", ()):
            self.work("mine", 30)
        items = WorkBacklog(self.store("mine")).list("mine")
        self.assertEqual(len(items), 2)  # twice it was ordered to build the pages
        self.assertIn(point["title"], items[0]["objective_text"])
        said = self.store("mine").list_conversation_messages(cid)[-1]["content_text"]
        self.assertIn("**Built, but not everything is right yet.**", said)
        self.assertIn("- The website is still an empty page", said)
        self.assertEqual(self.state("mine", mid)["phase"], "QUALITY_INCOMPLETE")

    def test_what_a_later_review_finds_belongs_to_the_same_run(self):
        from integration.joint_review import PROVENANCE, order_corrections

        self.answers_of_the_last_look({"missing": [], "only_you": [], "tool": "claude_code"})
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        self.work("mine", 1)
        store = self.store("mine")
        tid = store.list_tasks("mine")[0]["task_id"]
        order_corrections(store, "mine", review_artifact_id="art_x", faults=[{"task_id": tid, "title": "Counter", "what": "Zero words are not counted."}])
        self.assertNotEqual(self.state("mine", mid)["phase"], "FINISHED")
        self.work("mine", 20)
        state = self.state("mine", mid)
        self.assertEqual((state["phase"], state["done"], state["total"]), ("FINISHED", 2, 2))
        (item,) = WorkBacklog(store).list("mine")
        self.assertEqual((item["status"], item["approval"]["provenance"]), ("COMPLETED_VERIFIED", PROVENANCE))
        plan = [c["prompt_payload"] for c in self.transport.calls if c["turn_type"] == "plan"][-1]
        self.assertIn("Written by the review of finished tasks, not by the owner", json.dumps(plan))
        closing = [m for m in store.list_conversation_messages(cid) if m["metadata"].get("finished_run_of")]
        self.assertEqual(len(closing), 1)
        self.assertNotIn("Not done yet", closing[0]["content_text"])

    def test_the_last_look_ends_after_two_times_and_never_holds_up_the_end(self):
        point = {"missing": [{"title": "Broken menu", "what": "Fix it."}], "only_you": [], "tool": "antigravity"}

        def breaks():
            raise RuntimeError("x")

        for answers, looks, phase, said in (
            ((point, point), 2, "QUALITY_INCOMPLETE", "- Broken menu"),
            ((None,), 1, "QUALITY_UNVERIFIED", "No coding tool could complete the independent review."),
            ((breaks,), 1, "QUALITY_UNVERIFIED", "The independent review could not be completed."),
        ):
            with self.subTest(said), mock.patch("integration.last_look.PAUSES_SECONDS", ()):
                seen = self.answers_of_the_last_look(*answers)
                pid = f"p{looks}{len(said)}"
                self.rt.registry.create_isolated_workspace(project_id=pid, label=pid)
                cid = self.chat(pid)
                mid = self.say(pid, cid, ASK)["reply_message"]["message_id"]
                self.work(pid, 30)
                self.assertEqual(len(seen), looks)
                self.assertIn(said, self.store(pid).list_conversation_messages(cid)[-1]["content_text"])
                self.assertEqual(self.state(pid, mid)["phase"], phase)
                self.assertEqual(self.store(pid).get_project(pid)["status"], "COMPLETED_VERIFIED")

    def test_points_that_cannot_be_planned_are_said_and_the_project_is_finished(self):
        self.answers_of_the_last_look({"missing": [{"title": "Broken menu", "what": "Fix it."}], "only_you": [], "tool": "claude_code"})
        cid = self.chat("mine")
        self.say("mine", cid, ASK)
        first, answer = [True], self.answer

        def handler(**kw):
            r = answer(**kw)
            if kw["turn_type"] in ("plan", "plan_correction"):
                if not first:
                    return dataclasses.replace(r, response_text="no list")
                first.clear()
            return r

        self.transport._handler = handler
        self.work("mine", 20)
        text = self.store("mine").list_conversation_messages(cid)[-1]["content_text"]
        self.assertIn("**Not done yet.**", text)
        self.assertIn("- Broken menu", text)
        self.assertEqual(self.store("mine").project_completion_blockers("mine"), [])

    def test_a_stop_during_the_last_look_counts(self):
        def stopped():
            self.store("mine").set_operator_run_state("mine", "STOPPED")
            return {"missing": [{"title": "x", "what": "y"}], "only_you": [], "tool": "claude_code"}

        self.answers_of_the_last_look(stopped, {"missing": [], "only_you": [], "tool": "claude_code"})
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        self.work("mine", 6)
        self.assertEqual(WorkBacklog(self.store("mine")).list("mine"), [])
        self.assertFalse([m for m in self.store("mine").list_conversation_messages(cid) if m["metadata"].get("finished_run_of")])
        self.store("mine").set_operator_run_state("mine", "RUNNING")
        self.work("mine", 6)
        self.assertEqual(self.state("mine", mid)["phase"], "FINISHED")

    def test_the_guide_never_keeps_a_request_to_itself(self):
        for guide in ("I am sorry, this project cannot do that.", "This is about counting.\n[[ESCALATE_TO_SOL: Count words."):
            self.guide = guide
            body = self.say("mine", self.chat("mine"), ASK)
            self.assertEqual(body["reply_message"]["content_text"], DESIGN)
            shown = "".join(e["payload"].get("delta_text", "") for e in self.store("mine").list_orchestrator_events("mine", limit=900)
                            if e["message_id"] == body["reply_message"]["message_id"])
            self.assertEqual(shown, DESIGN)

    def test_the_guide_s_questions_are_not_passed_to_the_owner(self):
        """The chat of 26 Dec 2026 in a project with rules of its own: one message is enough, and that project stays as it is."""
        cid = self.chat("proj_orch")
        self.guide = "Exciting idea! To get moving, it would help to know:\n1. Niche focus?\n2. Affiliate model?"
        self.architect = f"[[BUILD_NEW: Fast food blog]]\n{DESIGN}"
        body = self.say("proj_orch", cid, "i want to build project about fast food to do do like affilaiete blog and i want the best website")
        self.assertNotIn("Niche focus", body["reply_message"]["content_text"])
        self.assertEqual((self.run_of(body)["status"], self.run_of(body)["project_id"]), ("MOVED", "fast_food_blog"))
        self.assertFalse(self.store("proj_orch").list_tasks("proj_orch"))
        self.work("fast_food_blog")
        said = [m["content_text"] for c in self.store("fast_food_blog").list_conversations("fast_food_blog")
                for m in self.store("fast_food_blog").list_conversation_messages(c["conversation_id"])]
        self.assertIn("**Finished.**", said[-1])

    def test_a_handover_after_an_introduction_still_reaches_the_architect(self):
        self.guide = "Good question. [[ESCALATE_TO_SOL: Check the speed.]]"
        self.architect = "It is fast enough."
        body = self.say("mine", self.chat("mine"), "Is it fast enough, what is your opinion?")
        self.assertEqual(body["reply_message"]["content_text"], "It is fast enough.")
        self.assertIsNone(self.run_of(body))
        self.assertEqual(self.spawned, [])

    def test_a_possible_request_starts_only_when_both_models_say_so(self):
        text = "je veux un compteur de mots pour mes textes"
        self.guide = "Bien sûr ! De quelle langue parle-t-on ?"  # the Guide does not hand over: nothing starts
        cid = self.chat("mine")
        body = self.say("mine", cid, text)
        self.assertEqual((body["reply_message"]["content_text"], self.run_of(body)), (self.guide, None))
        self.guide = "[[ESCALATE_TO_SOL: The owner wants a word counter.]]"
        for architect in (DESIGN, f"[[ANSWER]]\n{DESIGN}"):  # no mark, or not a request
            self.architect = architect
            self.assertIsNone(self.run_of(self.say("mine", cid, text)))
        self.assertEqual(self.spawned, [])
        self.architect = f"[[BUILD_HERE]]\n{DESIGN}"
        self.assertIsNone(self.run_of(self.say("mine", cid, "what is a word counter?")))  # a question, whatever the models say
        self.assertEqual(self.run_of(self.say("mine", self.chat("mine"), text))["status"], "STARTED")
        self.work("mine")
        self.assertIn("**Finished.**", self.store("mine").list_conversation_messages(self.store("mine").list_conversations("mine")[0]["conversation_id"])[-1]["content_text"])

    def test_something_else_gets_a_project_of_its_own(self):
        self.architect = f"[[BUILD_NEW: Word Counter]]\n{DESIGN}"
        cid = self.chat("proj_orch")
        before = sorted(p.name for p in self.folder.rglob("*"))
        run = self.run_of(self.say("proj_orch", cid, ASK))
        self.assertEqual((run["status"], run["project_id"], run["project_label"]), ("MOVED", "word_counter", "Word Counter"))
        self.assertEqual(sorted(p.name for p in self.folder.rglob("*")), before)
        self.assertTrue(self.rt.registry.resolve_project("proj_orch").read_only_workspace)
        messages = self.store("word_counter").list_conversation_messages(run["conversation_id"])
        self.assertEqual([m["content_text"] for m in messages], [ASK, DESIGN])
        self.assertEqual(messages[1]["metadata"]["build_run"]["status"], "STARTED")
        self.assertEqual(len(self.spawned), 1)
        self.assertEqual(self.run_of(self.say("proj_orch", cid, "build me a word counter with colours"))["project_id"], "word_counter_2")

    def test_the_owner_s_own_folder_is_never_opened_without_them(self):
        for architect in (self.architect, DESIGN):  # with the mark, and without it
            self.architect = architect
            body = self.say("proj_orch", self.chat("proj_orch"), ASK)
            self.assertEqual(self.run_of(body)["status"], "NEEDS_PERMISSION")
        self.assertFalse(contract_path(self.folder).exists())
        self.assertEqual((self.spawned, WorkBacklog(self.store("proj_orch")).list("proj_orch")), ([], []))

    def test_nothing_starts_from_a_question_or_an_answer(self):
        cid = self.chat("mine")
        for text in ("what does this project do?", "How would you build a word counter?"):
            self.guide = "It counts words."
            self.assertIsNone(self.run_of(self.say("mine", cid, text)))
        self.guide, self.architect = "[[ESCALATE_TO_SOL: x]]", "[[ANSWER]]\nWhich language should it count?"
        body = self.say("mine", cid, ASK)
        self.assertEqual(body["reply_message"]["content_text"], "Which language should it count?")
        self.assertIsNone(self.run_of(body))
        self.assertEqual(self.spawned, [])
        self.architect = f"[[BUILD_HERE]]\n{DESIGN}"
        self.assertEqual(self.run_of(self.say("mine", cid, "english and french"))["status"], "STARTED")

    def again(self, cid: str, mid: str, what: str = "regenerate", **body: Any) -> Dict[str, Any]:
        r = self.client.post(f"/api/orchestrator/projects/mine/conversations/{cid}/messages/{mid}/{what}",
                             json={"async_stream": False, **body}, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_a_new_answer_to_a_request_starts_the_work_once(self):
        """26 Dec 2026: the model failed, the owner chose another one and pressed Regenerate. That answer has to start the work."""
        cid = self.chat("mine")
        self.down, self.down_status = True, 503
        failed = self.say("mine", cid, ASK)
        self.assertIsNone(self.run_of(failed))
        self.down = False
        body = self.again(cid, failed["reply_message"]["message_id"])
        self.assertEqual(self.run_of(body)["status"], "STARTED")
        third = self.again(cid, body["reply_message"]["message_id"])  # once is enough
        edited = self.again(cid, body["owner_message"]["message_id"], "edit-resubmit", content=ASK + " in colour")
        self.assertEqual((self.run_of(third), self.run_of(edited), len(self.spawned)), (None, None, 1))

        other = self.chat("mine")
        self.guide = "It counts words."
        question = self.say("mine", other, "what does this project do?")
        self.assertIsNone(self.run_of(self.again(other, question["reply_message"]["message_id"])))

    def answers(self, cid: str, mid: str, *answers: Dict[str, Any]) -> Any:
        return self.client.post(f"/api/orchestrator/projects/mine/conversations/{cid}/messages",
                                json={"answers": {"message_id": mid, "answers": list(answers)}}, headers=self.headers)

    def test_questions_are_cards_and_the_answers_start_the_work(self):
        self.architect = ASKS
        cid = self.chat("mine")
        body = self.say("mine", cid, ASK)
        reply = body["reply_message"]
        self.assertEqual(reply["content_text"], "You want a word counter.")
        shown = "".join(e["payload"].get("delta_text", "") for e in self.store("mine").list_orchestrator_events("mine", limit=900)
                        if e["message_id"] == reply["message_id"])
        self.assertEqual(shown.strip("- \n"), "You want a word counter.")
        questions = reply["metadata"]["architect_decision"]["questions"]
        self.assertEqual([q["text"] for q in questions], ["Which language?", "What may it cost?"])
        self.assertEqual(questions[0]["choices"], [{"label": "English", "hint": "most of your texts"}, {"label": "French", "hint": ""}])
        self.assertEqual((self.run_of(body), self.spawned), (None, []))

        mid = reply["message_id"]
        self.assertEqual(self.answers(cid, "cmsg_other", {"choice": 0}).status_code, 404)
        self.assertEqual(self.answers(cid, mid, {"choice": 7}).status_code, 422)
        self.assertEqual((self.answers(cid, mid, *[{"choice": 0}] * 5).status_code, self.spawned), (422, []))
        calls = len(self.transport.calls)
        r = self.answers(cid, mid, {"choice": 1}, {"text": "nothing, don't make it cost money"})  # asks again: ignored
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["owner_message"]["content_text"],
                         "My answers:\n\nWhich language?\n→ French\n\nWhat may it cost?\n→ nothing, don't make it cost money")
        self.assertEqual((self.run_of(body)["status"], len(self.spawned)), ("STARTED", 1))
        self.assertEqual([c["role"] for c in self.transport.calls[calls:]], ["sol"])  # the Architect asked, the Architect reads it
        objective = self.store("mine").get_project("mine")["objective"]
        self.assertTrue(objective.startswith(ASK))
        self.assertIn("→ French", objective)
        self.assertEqual(self.answers(cid, mid, {"choice": 0}).status_code, 409)

    def test_questions_can_be_left_to_the_architect_or_answered_by_typing(self):
        for reply in ("french, and it must be free", "you choose", "ok"):
            self.architect = ASKS
            cid = self.chat("mine")
            self.say("mine", cid, ASK)
            self.architect = f"[[BUILD_HERE]]\n{DESIGN}"
            body = self.say("mine", cid, reply)
            self.assertEqual(self.run_of(body)["status"], "STARTED", reply)
            self.assertTrue(body["reply_message"]["metadata"]["work_request"]["text"].startswith(ASK), reply)
        self.architect = ASKS
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        body = self.answers(cid, mid).json()
        self.assertIn("→ You choose. (You recommended: English)", body["owner_message"]["content_text"])
        self.assertEqual(self.run_of(body)["status"], "STARTED")

    def rules_of(self, pid):
        return json.loads(contract_path(self.rt.registry.resolve_project(pid).workspace_path).read_text())

    def test_a_new_project_may_use_the_internet_without_a_question(self):
        self.node = object()
        body = self.say("mine", self.chat("mine"), ASK)
        self.assertEqual(self.run_of(body)["status"], "STARTED", body)
        self.assertNotIn("questions", body["reply_message"]["metadata"]["architect_decision"])
        place = next(c for c in reversed(self.transport.calls) if c["role"] == "sol")["prompt_payload"]["build_place"]
        self.assertIn("It has the internet", place["new_project"])
        self.assertIn("runs the build", place["tests"])
        self.assertEqual(place["allowed_files"][0], "web/")
        rules = self.rules_of("mine")
        self.assertEqual((rules["permitted_capabilities"], rules["allowed_write_paths"][0]), (["network", "packages"], "web/"))

    def test_the_architects_own_questions_are_the_only_ones(self):
        self.node = object()
        self.architect = ASKS
        body = self.say("mine", self.chat("mine"), ASK)
        self.assertEqual([q["text"] for q in body["reply_message"]["metadata"]["architect_decision"]["questions"]], ["Which language?", "What may it cost?"])

    def test_without_node_js_a_project_is_made_of_plain_files(self):
        body = self.say("mine", self.chat("mine"), ASK)
        self.assertEqual(self.run_of(body)["status"], "STARTED")
        place = next(c for c in reversed(self.transport.calls) if c["role"] == "sol")["prompt_payload"]["build_place"]
        self.assertIn("No packages", place["new_project"])
        self.assertNotIn("permitted_capabilities", self.rules_of("mine"))

    def test_open_it_in_the_chat_needs_no_model(self):
        from backend import open_project
        self.addCleanup(open_project.stop_all)
        ws = Path(self.rt.registry.resolve_project("mine").workspace_path)
        (ws / "site").mkdir()
        (ws / "site" / "index.html").write_text("<h1>Shirts</h1>")
        cid, calls = self.chat("mine"), len(self.transport.calls)
        with mock.patch.object(open_project, "show") as show:
            result = self.client.get("/api/orchestrator/projects/mine/open", headers=self.headers)
            self.assertEqual(result.json(), {"preview": True, "control": False})
            show.assert_not_called()  # Finding the button never starts a preview.
        with mock.patch.object(desktop, "open_page", return_value=True) as opened:
            body = self.say("mine", cid, "can you open it please?")
            pressed = self.client.post("/api/orchestrator/projects/mine/open", headers=self.headers).json()
        self.assertEqual((pressed["kind"], pressed["opened"]), ("page", True))
        self.assertEqual(opened.call_count, 2)
        self.assertIn(pressed["url"], body["reply_message"]["content_text"])
        self.assertEqual((len(self.transport.calls), self.spawned, body["reply_message"]["status"]), (calls, [], "COMPLETED"))
        self.assertEqual([m["sender_role"] for m in self.store("mine").list_conversation_messages(cid, project_id="mine")], ["owner", "luna"])
        self.assertIn(self.client.post("/api/orchestrator/projects/mine/open").status_code, (401, 403))  # not from another page
        with TestClient(self.client.app, base_url=str(self.client.base_url)) as stranger:
            self.assertIn(stranger.get("/api/orchestrator/projects/mine/open").status_code, (401, 403))
        # a project without pages: its folder; in the chat the Guide answers as before
        (ws / "site" / "index.html").unlink()
        self.assertEqual(self.client.get("/api/orchestrator/projects/mine/open", headers=self.headers).json(), {"preview": False, "control": False})
        with mock.patch.object(desktop, "open_folder", return_value=True):
            self.assertEqual(self.client.post("/api/orchestrator/projects/mine/open", headers=self.headers).json()["kind"], "folder")
        self.guide = "There is nothing to open."
        self.assertEqual(self.say("mine", cid, "open it")["reply_message"]["content_text"], "There is nothing to open.")
        (ws / "web").mkdir()
        (ws / "web" / "package.json").write_text('{"scripts":{"control":"node control.mjs"}}', encoding="utf-8")
        (ws / "web" / "control.mjs").write_text("", encoding="utf-8")
        self.assertEqual(self.client.get("/api/orchestrator/projects/mine/open", headers=self.headers).json(), {"preview": True, "control": True})

    def test_words_the_model_wrote_never_stop_the_project(self):
        """Choices are the model's words: only what the owner typed may count as a rejection."""
        self.architect = "[[ASK]]\n[[QUESTION: Really? | I reject this approach, stop everything = x | Yes = y]]"
        cid = self.chat("mine")
        body = self.say("mine", cid, ASK)
        self.architect = f"[[BUILD_HERE]]\n{DESIGN}"
        body = self.answers(cid, body["reply_message"]["message_id"], {"choice": 0}).json()
        self.assertIsNone(self.store("mine").get_active_global_rejection_hold("mine"))
        self.assertEqual(self.run_of(body)["status"], "STARTED")

    def test_a_second_request_never_replaces_one_that_is_being_planned(self):
        cid = self.chat("mine")
        self.say("mine", cid, ASK)
        self.say("mine", cid, "add a page with statistics")
        self.assertTrue(self.store("mine").get_project("mine")["objective"].startswith(ASK))
        self.assertEqual(len(WorkBacklog(self.store("mine")).list("mine")), 1)

    def test_an_assessment_that_cannot_be_read_does_not_stop_the_work(self):
        self.assessment = "Looks fine to me, go on!"
        cid = self.chat("mine")
        self.say("mine", cid, ASK)
        self.work("mine")
        self.assertIn("**Finished.**", self.store("mine").list_conversation_messages(cid)[-1]["content_text"])

    def test_a_model_that_failed_is_asked_again_when_the_owner_goes_on(self):
        store, cid = self.store("mine"), self.chat("mine")
        run = self.run_of(self.say("mine", cid, ASK))
        self.down = True
        self.work("mine", cycles=3)
        mid = store.list_messages_with_metadata_key("mine", "build_run")[-1]["message_id"]
        self.assertEqual((run["status"], self.state("mine", mid)["phase"]), ("STARTED", "NO_MODEL"))
        actions = store.get_active_project_execution_policy("mine")["approved_actions"]

        def ask_again(*checked, confirmed=True):
            step = _get_step_up(self.client, self.headers, "ask_models_again", ":".join(["mine", *checked])) if confirmed else None
            return self.client.post("/api/orchestrator/projects/mine/ask-models-again",
                                    json={"step_up": step, "checked_requests": checked}, headers=self.headers)

        calls = len(self.transport.calls)
        self.say("mine", cid, "Architect, what happened?")
        self.assertEqual(len(self.transport.calls), calls)  # a message alone never reaches a switched-off model
        self.assertEqual(ask_again(confirmed=False).status_code, 403)  # nor does a call without the owner's confirmation
        self.assertEqual(ask_again().json(), {"answering": False, "open_costs": []})
        self.assertEqual(self.state("mine", mid)["phase"], "NO_MODEL")
        self.assertEqual(store.get_active_project_execution_policy("mine")["approved_actions"], actions)
        self.assertNotIn("recovery_probe", store.get_active_live_project_authorization("mine", grant_category="workflow")["approved_actions"])

        self.down = False
        cost = store.record_external_outcome(
            project_id="mine", task_id=None, role="sol", model_id="m", attempt_id="x", outcome_status="UNRESOLVED_LIABILITY",
            provider_request_id=None, reserved_micro_usd=0, actual_billed_micro_usd=None,
            details={"dispatched_to_network": True, "turn_type": "plan"})
        running = store.record_external_outcome(
            project_id="mine", task_id=None, role="sol", model_id="m", attempt_id="y", outcome_status="DISPATCH_PENDING",
            provider_request_id=None, reserved_micro_usd=0, actual_billed_micro_usd=None,
            details={"dispatched_to_network": True, "turn_type": "plan"})
        self.assertEqual(open_costs(store, "mine"), [cost])  # a request that is still running has no unknown cost yet
        store.update_external_outcome(outcome_id=running, outcome_status="COMMITTED")
        calls = len(self.transport.calls)
        for guess in ((), ("ext_other",)):  # an unknown cost stops everything until the owner names exactly this request
            self.assertEqual(ask_again(*guess).json(), {"answering": False, "open_costs": [cost]})
        self.assertEqual((self.state("mine", mid)["phase"], len(self.transport.calls)), ("COST_UNKNOWN", calls))
        self.assertEqual(ask_again(cost).json(), {"answering": True, "open_costs": []})
        self.assertNotEqual(self.state("mine", mid)["phase"], "NO_MODEL")
        self.work("mine")
        self.assertIn("**Finished.**", " ".join(m["content_text"] for m in store.list_conversation_messages(cid)))

    def age(self, store: ProjectStateStore, seconds: float) -> None:
        """Moves the saved tries of every model back in time, as if the provider had been busy for longer."""
        conn = store._connect()
        for row in conn.execute("SELECT rowid, attempt_history_json FROM model_route_state").fetchall():
            history = json.loads(row["attempt_history_json"])
            for h in history:
                h["timestamp_utc"] = datetime.fromtimestamp(next_time(h["timestamp_utc"]) - seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            conn.execute("UPDATE model_route_state SET attempt_history_json = ? WHERE rowid = ?", (json.dumps(history), row["rowid"]))
        conn.commit()
        conn.close()

    def test_a_busy_provider_only_makes_the_work_wait(self):
        """27 Dec 2026: the provider was busy for some minutes, and the work stopped until the owner pressed a button."""
        store, cid = self.store("mine"), self.chat("mine")
        self.say("mine", cid, ASK)
        self.down, self.down_status = True, 503
        entry, _ = self.rt.registry.open_project_store("mine")
        svc = LocalExecutionService(
            config=ServiceConfig(project_id="mine", state_dir=entry.state_dir, workspace_dir=entry.workspace_path, mode="live",
                                 require_valid_authorization=True, install_signal_handlers=False),
            store=store, engine=self.rt.build_engine(entry, store), boundary=self.rt.operator_boundary,
            contract=ProjectVerificationContract.from_json_file(contract_path(entry.workspace_path)))
        svc.engine.sleep_fn = lambda s: None
        self.addCleanup(svc.shutdown)
        mid = store.list_messages_with_metadata_key("mine", "build_run")[-1]["message_id"]

        def look():
            worker = {"service_running": True, "latest_worker": store.get_latest_service_worker("mine")}
            return describe_run(store, "mine", store.get_conversation_message(mid)["metadata"]["build_run"], worker=worker)

        def asked(cycles=3):
            before = len(self.transport.calls)
            for _ in range(cycles):
                svc.run_single_cycle()
            return len(self.transport.calls) - before

        self.assertEqual(asked(), 3)  # three tries, and then it does not go on asking
        state = look()
        self.assertEqual(state["phase"], "WAITING_PROVIDER")
        self.assertAlmostEqual(state["next_try_at_epoch"], time.time() + 120, delta=20)
        alerts = len(store.export_project_snapshot("mine")["operator_alerts"])
        self.assertEqual(asked(5), 0)
        self.assertEqual(len(store.export_project_snapshot("mine")["operator_alerts"]), alerts)  # waiting adds nothing to the records
        self.age(store, 130)
        svc._provider_retry_at = None  # its time has come
        self.assertEqual(asked(), 1)  # still busy: one try, and a longer pause
        self.assertAlmostEqual(look()["next_try_at_epoch"], time.time() + 300, delta=20)

        # A used-up limit of a coding tool is the same waiting, with its own words.
        svc._provider_retry_at = None
        until = time.time() + 5000
        with mock.patch.object(svc.engine, "execute_single_step", return_value={
                "action": "USAGE_LIMITED_PAUSED", "status": "USAGE_LIMITED_PAUSED", "next_try_at_epoch": until, "agent_kind": "claude_code"}) as step:
            for _ in range(3):
                self.assertTrue(svc.run_single_cycle()["should_wait"])
            self.assertEqual(step.call_count, 1)
        state = look()
        self.assertEqual((state["phase"], state["next_try_at_epoch"], state["tool"]), ("WAITING_LIMIT", int(until), "Claude Code"))
        incident = store.get_open_model_incident("mine", "sol", self.rt.frozen_config.sol.primary.model_id)
        self.assertEqual((incident["status"], incident["recovery_requested_by"]), ("OPEN", None))  # nobody acted in the owner's name

        self.down = False
        self.age(store, 310)
        svc._provider_retry_at = None
        for _ in range(12):
            if svc.run_single_cycle()["cycle_state"] == "COMPLETED_VERIFIED":
                break
        self.assertIn("**Finished.**", " ".join(m["content_text"] for m in store.list_conversation_messages(cid)))
        self.assertIsNone(store.get_open_model_incident("mine", "sol", self.rt.frozen_config.sol.primary.model_id))
        self.assertEqual(sum(a["alert_code"] == "MODEL_ANSWERS_AGAIN" for a in store.export_project_snapshot("mine")["operator_alerts"]), 1)

    def test_a_start_while_the_provider_is_busy_waits_instead_of_failing(self):
        store, cid = self.store("mine"), self.chat("mine")
        self.say("mine", cid, ASK)
        self.down, self.down_status = True, 503
        with mock.patch("time.sleep"):
            self.work("mine", cycles=2)
        url = "/api/orchestrator/projects/mine/worker/start"
        r = self.client.post(url, json={"mode": "live", "step_up": _get_step_up(self.client, self.headers, "worker_start", "mine")}, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)

    def test_the_guide_s_own_model_comes_back_in_a_chat(self):
        store, cid = self.store("mine"), self.chat("mine")
        first, second = [m.model_id for m in self.rt.frozen_config.luna.enabled_route_chain()]
        self.guide, self.down_models, self.down_status = "Hello.", {first}, 503
        used = lambda: [c["model_id"] for c in self.transport.calls if c["role"] == "luna"]
        for _ in range(3):
            body = self.say("mine", cid, "hi")
        self.assertEqual(used(), [first, first, first, second, second, second])  # three tries, then this very message is answered all the same
        self.assertEqual(body["reply_message"]["content_text"], "Hello.")
        self.say("mine", cid, "hi")
        self.assertEqual(used()[6:], [second])
        self.age(store, 130)
        self.say("mine", cid, "hi")
        self.assertEqual(used()[7:], [first, second])  # one more try, and the answer still comes
        self.down_models = set()
        self.age(store, 310)
        self.say("mine", cid, "hi")
        self.say("mine", cid, "hi")
        self.assertEqual(used()[9:], [first, first])

    def test_when_a_model_is_asked_again(self):
        t0 = 1_800_000_000.0
        at = lambda s: datetime.fromtimestamp(t0 + s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        def state(*later, status="TEMPORARILY_UNAVAILABLE", **mark):
            return {"active_incident_id": "i", "availability_status": status, "attempt_history": [
                {"timestamp_utc": at(0)}, *[{"timestamp_utc": at(s), "after_outage": True, **mark} for s in later]]}

        self.assertEqual([next_try_at(state(*s)) - t0 for s in ((), (120,), (120, 420), (120, 420, 1020))], [120, 420, 1020, 1620])
        self.assertEqual(next_try_at(state(1, 2, 3, cost_unknown=True)) - t0, 3 + 3600)  # each of these may have cost money
        self.assertEqual(next_try_at(state(13 * 3600)) - t0, 14 * 3600)
        self.assertIsNone(next_try_at(state(8 * 24 * 3600)))
        self.assertIsNone(next_try_at(state(status="BLOCKED_AUTH")))  # a refused key is for the owner to look at
        self.assertIsNone(next_try_at({**state(), "active_incident_id": None}))

    def test_many_unknown_costs_are_cleared_with_one_confirmation(self):
        """A busy provider leaves many of them, and the confirmation names every one: the most that a call may name must fit."""
        store = self.store("mine")
        for n in range(200):
            store.record_external_outcome(
                project_id="mine", task_id=None, role="sol", model_id="m", attempt_id=f"x{n}", outcome_status="UNRESOLVED_LIABILITY",
                provider_request_id=None, reserved_micro_usd=0, actual_billed_micro_usd=None,
                details={"dispatched_to_network": True, "turn_type": "conversation"})
        costs = open_costs(store, "mine")
        self.assertEqual(len(costs), 200)
        step = _get_step_up(self.client, self.headers, "ask_models_again", ":".join(["mine", *costs]))
        r = self.client.post("/api/orchestrator/projects/mine/ask-models-again",
                             json={"step_up": step, "checked_requests": costs}, headers=self.headers)
        self.assertEqual((r.status_code, r.json()), (200, {"answering": True, "open_costs": []}))
        self.assertEqual(open_costs(store, "mine"), [])

    def look(self, mid: str) -> Dict[str, Any]:
        r = self.client.get(f"/api/orchestrator/projects/mine/build-runs/{mid}", headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def file(self, mid: str, path: str) -> Any:
        return self.client.get(f"/api/orchestrator/projects/mine/build-runs/{mid}/file", params={"path": path}, headers=self.headers)

    def test_a_running_coding_tool_is_shown_with_its_files(self) -> None:
        store, cid = self.store("mine"), self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        entry = self.rt.registry.open_project_store("mine")[0]
        store.save_planned_tasks("mine", PLAN["tasks"])
        task = store.list_tasks("mine")[0]
        store.update_task_state("mine", task["task_id"], "IN_PROGRESS")
        copy = Path(entry.state_dir) / "external_agent_staging" / "run_1" / "workspace"
        (copy / "src").mkdir(parents=True)
        (copy / "old.py").write_text("was there before")
        os.utime(copy / "old.py", (time.time() - 900,) * 2)
        store.create_external_agent_run(
            run_id="run_1", project_id="mine", task_id=task["task_id"], task_revision=1, agent_kind="claude_code", grant_id=None, status="RUNNING",
            resume_session_id=None, git_head_before=None, command_argv=["x"], staging_dir_path=str(copy))
        wrote = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": "/workspace/src/a.py"}}]}}
        for seq, raw in enumerate([{"type": "system", "subtype": "init", "model": "claude-test-1"}, wrote, wrote], 1):
            store.record_external_agent_event(run_id="run_1", project_id="mine", seq=seq, event_type="system:init" if seq == 1 else "assistant", summary="", raw_redacted=raw)
        time.sleep(0.05)  # a file's time is a little coarser than the clock
        (copy / "src" / "a.py").write_text("print('hello')\n")
        outside = self.tmp / "outside.txt"
        outside.write_text("private")
        (copy / "src" / "link.txt").symlink_to(outside)
        (copy / ".hidden").write_text("x")

        live = self.look(mid)["live"]
        self.assertEqual((live["task_id"], live["who"], live["doing"], live["model"]), (task["task_id"], "Claude Code", "is writing the code", "claude-test-1"))
        self.assertEqual([s["text"] for s in live["steps"]], ["Wrote src/a.py"])
        self.assertEqual((live["files"], live["files_total"]), ([{"path": "src/a.py", "ready": False}], 1))
        self.assertEqual(self.file(mid, "src/a.py").json(), {"path": "src/a.py", "text": "print('hello')\n", "shortened": False})
        (copy / "src" / "a.py").write_text("print('more')\n")  # it is read anew each time
        self.assertIn("more", self.file(mid, "src/a.py").json()["text"])
        for other in ("old.py", "src/link.txt", ".hidden", "../../../operator.key", str(outside), "", "src"):
            self.assertEqual(self.file(mid, other).status_code, 404, other)
        stranger = TestClient(self.client.app, base_url=str(self.client.base_url))
        self.assertIn(stranger.get(f"/api/orchestrator/projects/mine/build-runs/{mid}/file", params={"path": "src/a.py"}).status_code, (401, 403))

        store.update_external_agent_run("run_1", status="COMPLETED")
        live = self.look(mid)["live"]
        self.assertEqual((live["who"], live["doing"], live["files_total"]), ("Deciplain", "is testing the work", 0))
        store.record_orchestrator_event(project_id="mine", task_id=task["task_id"], event_type="PICTURES_STARTED", payload={})
        live = self.look(mid)["live"]
        self.assertEqual((live["who"], live["doing"]), ("Deciplain", "is getting pictures and good examples for the pages"))

    def test_a_copy_outside_the_project_s_own_state_is_never_read(self) -> None:
        run = {"staging_dir_path": str(self.tmp)}
        self.assertIsNone(live_view.staging_folder(run, self.tmp / "state"))
        self.assertIsNone(live_view.staging_folder({"staging_dir_path": str(self.tmp / "gone")}, self.tmp))

    def test_finished_work_has_no_live_part(self) -> None:
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        self.assertIn("live", self.look(mid))
        self.work("mine")
        self.assertIsNone(self.look(mid).get("live"))
        ready = files_of(self.rt.registry.open_project_store("mine")[0].workspace_path, self.store("mine").list_tasks("mine"))
        self.assertEqual(self.file(mid, ready[0]).status_code, 200)

    def test_only_the_project_s_own_folder_is_opened(self):
        opened: List[Any] = []
        page = self.tmp / "page.html"
        page.write_text("x")
        with mock.patch.dict("os.environ", {"DISPLAY": ":99", "LUNA_SOL_SUPPRESS_DESKTOP_DIALOG": ""}), \
                mock.patch.object(desktop.shutil, "which", return_value="/usr/bin/file-manager"):
            self.assertTrue(desktop.open_folder(self.folder, launcher=lambda argv, **kw: opened.append(argv)))
            self.assertFalse(desktop.open_folder(page, launcher=lambda argv, **kw: opened.append(argv)))
        self.assertEqual([a[1:] for a in opened], [[str(self.folder.resolve())]])
        url = "/api/orchestrator/projects/mine/open-folder"
        self.assertEqual(self.client.post(url).status_code, 403)  # not without the app's own token
        with mock.patch.object(desktop, "open_folder", side_effect=lambda p: opened.append(p) or True):
            self.assertTrue(self.client.post(url, headers=self.headers).json()["opened"])
        self.assertEqual(opened[-1], self.rt.registry.open_project_store("mine")[0].workspace_path)

    def test_continue_after_a_failed_task_goes_on_to_the_end(self):
        store, cid = self.store("mine"), self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        store.save_planned_tasks("mine", PLAN["tasks"])
        store.update_task_state("mine", "T1", "FAILED_ESCALATED")
        self.work("mine")
        self.assertEqual((self.state("mine", mid)["phase"], store.get_project("mine")["status"]), ("GAVE_UP", "HALTED_ESCALATED"))
        self.say("mine", cid, "What happened?")
        self.assertEqual(store.get_task("mine", "T1")["status"], "FAILED_ESCALATED")  # a message alone never tries it again
        url = "/api/orchestrator/projects/mine/worker/start"
        self.assertEqual(self.client.post(url, json={"mode": "live"}, headers=self.headers).status_code, 403)
        self.assertEqual(store.get_task("mine", "T1")["status"], "FAILED_ESCALATED")  # nor does a start without the owner's confirmation
        r = self.client.post(url, json={"mode": "live", "step_up": _get_step_up(self.client, self.headers, "worker_start", "mine")}, headers=self.headers)
        self.assertEqual((r.status_code, self.state("mine", mid)["phase"]), (200, "BUILDING"), r.text)
        self.work("mine")
        self.assertIn("**Finished.**", " ".join(m["content_text"] for m in store.list_conversation_messages(cid)))

    def test_stop_in_the_middle_then_continue(self):
        cid = self.chat("mine")
        mid = self.say("mine", cid, ASK)["reply_message"]["message_id"]
        store = self.store("mine")
        stop = lambda: self.client.post("/api/orchestrator/projects/mine/worker/stop", json={}, headers=self.headers)  # noqa: E731
        self.assertEqual(self.state("mine", mid)["phase"], "PLANNING")
        self.assertEqual(stop().status_code, 200)
        self.assertEqual(self.state("mine", mid)["phase"], "STOPPED")
        go_on = lambda: self.client.post("/api/orchestrator/projects/mine/worker/start", headers=self.headers,  # noqa: E731
                                         json={"mode": "live", "step_up": _get_step_up(self.client, self.headers, "worker_start", "mine")})
        r = go_on()
        self.assertEqual((r.status_code, self.state("mine", mid)["phase"]), (200, "PLANNING"), r.text)
        stop()
        body = self.say("mine", cid, "make the title green too")  # it is noted; only Continue starts the work again
        self.assertEqual(body["worker_wakeup"]["reason"], "OPERATOR_STOPPED")
        self.assertEqual(self.state("mine", body["reply_message"]["message_id"])["phase"], "STOPPED")
        go_on()
        self.work("mine")
        self.assertIn("**Finished.**", " ".join(m["content_text"] for m in store.list_conversation_messages(cid)))

    def test_a_new_start_waits_until_the_stopped_service_has_ended(self):
        from backend import worker_supervisor

        store, there = self.store("mine"), [True, True, False]
        folder = Path(self.rt.registry.resolve_project("mine").state_dir)
        with mock.patch.object(worker_supervisor, "inspect_service_lock", lambda d: {"locked": there[0], "pid_alive": there.pop(0)}):
            worker_supervisor.let_a_stop_finish(folder, "mine", store)
            self.assertEqual(len(there), 3)  # nothing was stopped: no wait
            store.set_operator_run_state("mine", "STOPPED")
            worker_supervisor.let_a_stop_finish(folder, "mine", store)
        self.assertEqual(there, [])

    def test_a_task_list_that_forgets_the_tests_folder_is_no_dead_end(self):
        plan = {**PLAN, "tasks": [{**PLAN["tasks"][0], "scope_paths": ["src/"]}]}
        with mock.patch(f"{__name__}.PLAN", plan):
            cid = self.chat("mine")
            self.say("mine", cid, ASK)
            self.work("mine")
        store = self.store("mine")
        self.assertEqual([(t["scope_paths"], t["status"]) for t in store.list_tasks("mine")], [(["src/"], "COMPLETED")])
        folder = self.rt.registry.resolve_project("mine").workspace_path
        self.assertTrue((folder / "tests/test_word_counter.py").is_file())
        self.assertIn("**Finished.**", " ".join(m["content_text"] for m in store.list_conversation_messages(cid)))

    def test_paused_work_stays_paused(self):
        cid = self.chat("mine")
        self.say("mine", cid, ASK)
        self.client.post("/api/orchestrator/projects/mine/worker/pause", json={}, headers=self.headers)
        body = self.say("mine", cid, "add a page with statistics")
        self.assertEqual(body["worker_wakeup"]["reason"], "OPERATOR_PAUSED")
        self.assertEqual(self.state("mine", body["reply_message"]["message_id"])["phase"], "PAUSED")


if __name__ == "__main__":
    unittest.main()
