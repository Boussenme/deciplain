"""One chat message to a finished result: the Guide always hands work over, the Architect decides where it belongs, the work
starts by itself and says when it is finished. Offline, with scripted models."""
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest import mock

from backend.orchestrator_api import get_active_orchestrator_runtime, set_active_orchestrator_runtime
from backend.platform_support import desktop
from integration.chat_build import MarkFilter, asks_for_work, build_objective, find_work_request, open_costs, split_decision
from integration.live_floodgate_transport import build_workflow_prompts
from integration.local_execution_service import LocalExecutionService, ServiceConfig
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
    "scope_paths": ["src/word_counter.py", "checks/test_word_counter.py"], "prerequisites": [], "requires_human_approval": False,
    "approval_gate_type": None}]}
CODE = '''### FILE: src/word_counter.py
```python
def count_words(text):
    return len(text.split())
```

### FILE: checks/test_word_counter.py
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


class RequestRules(unittest.TestCase):
    def test_what_counts_as_a_request_for_work(self):
        for text in (
            ASK, "can you build me website fast food somthing powerful with menu", "hi, i want an app to track my expenses",
            "I want to build a small game", "please add a dark mode", "Implement and verify a complex feature", "ok now fix the menu button",
            "hey guide, make me a portfolio website please", "make website", "write a to-do list app", "add a comparison page",
            "Fix the bug in the login page. What caused it?",
        ):
            self.assertTrue(asks_for_work(text), text)
        for text in (
            "hi", "how do I build a website?", "make a plan for my shop website", "what does this project do?", "Can I make it faster?",
            "don't build anything yet, explain the options", "Analyze the architecture deeply", "Design a reliable implementation plan",
            "should we add a cache?", "write a summary of the project", "just explain how you would build it", "do you make websites?",
            "I want to know if you can build websites", "What tasks are waiting?", "Stop everything, I reject this plan", "make sure you understand",
            "> build me an app\nwhat do you think of this?",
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
        self.guide = "[[ESCALATE_TO_SOL: The owner wants a word counter. Sol designs it.]]"
        self.architect = f"[[BUILD_HERE]]\n{DESIGN}"
        self.assessment = ""
        self.down = False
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
        if turn == "conversation":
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
        if self.down and kw["role"] == "sol":
            return WorkflowTransportResponse(
                model_id=kw["model"].model_id, attempt_id=f"a{len(self.transport.calls)}", http_status=402, completed=False, response_text="",
                error_message="HTTP 402: no credit", response_origin="SIMULATED_OFFLINE_FIXTURE", source_reference="offline",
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
            contract=ProjectVerificationContract.from_json_file(entry.workspace_path / "verification_contract.json"))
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
        self.assertEqual(self.state("mine", reply["message_id"])["phase"], "FINISHED")
        closing = [m for m in messages if m["metadata"].get("finished_run_of") == reply["message_id"]]
        self.assertEqual(len(closing), 1)
        for part in ("**Finished.**", "1 test passed", "Write the word counter", "`src/word_counter.py`", str(entry.workspace_path)):
            self.assertIn(part, closing[0]["content_text"])

        self.architect = "[[BUILD_HERE]]\nIt also counts lines."
        again = self.say("mine", cid, "now add a line counter")
        self.assertEqual(self.run_of(again)["status"], "STARTED")
        self.assertEqual([i["approval"]["provenance"] for i in WorkBacklog(self.store("mine")).list("mine")], ["OWNER_CHAT_MESSAGE"])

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
        self.assertFalse((self.folder / "verification_contract.json").exists())
        self.assertEqual((self.spawned, WorkBacklog(self.store("proj_orch")).list("proj_orch")), ([], []))

    def test_nothing_starts_from_a_question_an_answer_or_a_changed_message(self):
        cid = self.chat("mine")
        for text in ("what does this project do?", "How would you build a word counter?"):
            self.guide = "It counts words."
            self.assertIsNone(self.run_of(self.say("mine", cid, text)))
        self.guide, self.architect = "[[ESCALATE_TO_SOL: x]]", "[[ANSWER]]\nWhich language should it count?"
        body = self.say("mine", cid, ASK)
        self.assertEqual(body["reply_message"]["content_text"], "Which language should it count?")
        self.assertIsNone(self.run_of(body))
        other = self.chat("mine")
        body = self.say("mine", other, ASK)
        self.architect = f"[[BUILD_HERE]]\n{DESIGN}"
        r = self.client.post(f"/api/orchestrator/projects/mine/conversations/{other}/messages/{body['reply_message']['message_id']}/regenerate",
                             json={}, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("build_run", r.text)
        self.assertEqual(self.spawned, [])
        self.assertEqual(self.run_of(self.say("mine", cid, "english and french"))["status"], "STARTED")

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

    def test_paused_work_stays_paused(self):
        cid = self.chat("mine")
        self.say("mine", cid, ASK)
        self.client.post("/api/orchestrator/projects/mine/worker/pause", json={}, headers=self.headers)
        body = self.say("mine", cid, "add a page with statistics")
        self.assertEqual(body["worker_wakeup"]["reason"], "OPERATOR_PAUSED")
        self.assertEqual(self.state("mine", body["reply_message"]["message_id"])["phase"], "PAUSED")


if __name__ == "__main__":
    unittest.main()
