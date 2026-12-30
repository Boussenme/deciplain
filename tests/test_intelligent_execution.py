"""Antigravity executor, task-specific executor/model routing and per-run provenance (offline only).

Every outside executor here is a deterministic test double (tests/executor_doubles.py) run through the real
controller inside the real bubblewrap sandbox. No network, no model, no paid request.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from tests._coding_agents import runs_coding_agents

from integration import joint_review
from integration.role_names import ARCHITECT
from integration.work_backlog import WorkBacklog
from typing import Any, Callable, Dict, List, Optional, Tuple

from integration.antigravity_adapter import (
    RESTRICTIVE_ANTIGRAVITY_SETTINGS,
    AntigravityAgentAdapter,
    parse_agy_models_output,
)
from integration.claude_code_adapter import ClaudeCodeAgentAdapter
from integration.codex_adapter import CodexAgentAdapter
from integration.chat_build import closing_lines, task_levels, why_it_gave_up
from integration.executor_routing import (
    LEVEL_MODELS,
    MIN_EVIDENCE,
    EvidenceRecord,
    ExecutorFacts,
    classify_task,
    higher_level,
    level_of_model,
    route_task,
    work_level_of,
    wilson_lower_bound,
)
from integration.external_agent_controller import (
    format_governed_agent_prompt,
    ExternalAgentRunResult,
    collect_and_validate_staging_modifications,
    ExternalAgentController,
    ExternalAgentStatus,
    ExternalAgentTaskSpec,
    external_agent_execution_origin,
)
from tests.synthetic_fixtures import ARCHIVE_ABSENT_REASON, ARCHIVE_PRESENT, synthetic_system_config
from integration.live_project_auth import LiveAuthorizationError, TrustedLocalOperatorBoundary, create_signed_external_agent_grant
from integration.project_store import ProjectStateStore, review_answer
from integration.live_floodgate_transport import build_workflow_prompts
from integration.project_verifier import IsolatedProjectVerifier, ProjectVerificationContract, extract_untrusted_file_blocks
from integration.workflow_engine import LunaSolWorkflowEngine, UnresolvedPaidLiability, WorkflowTransportResponse
from tests.executor_doubles import install_executor_doubles
from tests.test_phase3b_automatic_handoff import _seed_three_module_git_project

# `agy models` output captured on the owner's machine on 2026-12-16 (agy 1.4.8, signed out; zero inference).
REAL_AGY_MODELS_OUTPUT = (
    "gemini-4-neon-high\tGemini 4 Neon (High)\ngemini-4-neon-xhigh\tGemini 4 Neon (XHigh)\n"
    "gemini-4-neon-medium\tGemini 4 Neon (Medium)\ngemini-4-neon-low\tGemini 4 Neon (Low)\n"
    "gemini-4-carbon-medium\tGemini 4 Carbon (Medium)\ngemini-4-carbon-high\tGemini 4 Carbon (High)\n"
    "gemini-4-carbon-low\tGemini 4 Carbon (Low)\ngemini-4-hydrogen-high\tGemini 4 Hydrogen (High)\n"
    "gemini-4-hydrogen-xhigh\tGemini 4 Hydrogen (XHigh)\ngemini-4-hydrogen-medium\tGemini 4 Hydrogen (Medium)\n"
    "gemini-4-hydrogen-low\tGemini 4 Hydrogen (Low)\nclaude-opus-5-5-low\tClaude Opus 5.5 (Low)\n"
    "claude-opus-5-5-medium\tClaude Opus 5.5 (Medium)\nclaude-opus-5-5-high\tClaude Opus 5.5 (High)\n"
    "claude-sonnet-5-5-low\tClaude Sonnet 5.5 (Low)\nclaude-sonnet-5-5-medium\tClaude Sonnet 5.5 (Medium)\n"
    "claude-sonnet-5-5-high\tClaude Sonnet 5.5 (High)\n"
)

GOOD = {
    "a": "def add_positive(a: int, b: int) -> int:\n    if a <= 0 or b <= 0:\n        raise ValueError('positive only')\n    return a + b\n",
    "b": "def greet(name: str) -> str:\n    return f'Hello, {name}!'\n",
    "c": "def format_summary(name: str, total: int) -> str:\n    return f'Hello, {name}! Total={total}'\n",
    "a_bad": "def add_positive(a: int, b: int) -> int:\n    return a + b\n",
}
A, B, C = "app/mod_a.py", "app/mod_b.py", "app/mod_c.py"


def _facts(kind: str, **kw: Any) -> ExecutorFacts:
    base = dict(agent_kind=kind, authorized=True, registered=True, binary_present=True, sign_in="VERIFIED")
    base.update(kw)
    return ExecutorFacts(**base)


class AntigravityAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ad = AntigravityAgentAdapter(executable="/nonexistent/agy")

    def _spec(self, **kw: Any) -> ExternalAgentTaskSpec:
        base = dict(project_id="p", task_id="T1", task_revision=1, scope_hash="h", title="t", description="d",
                    scope_paths=("app/mod_a.py",), forbidden_paths=("tests/",))
        base.update(kw)
        return ExternalAgentTaskSpec(**base)

    def test_documented_headless_flags_only_and_prompt_on_stdin(self) -> None:
        argv, stdin = self.ad.build_command(spec=self._spec(model_override="gemini-4-carbon-high", resume_session_id="agy-conv-1"),
                                            staging_dir=Path("/workspace"), last_message_file=Path("/agent_out/x"))
        self.assertEqual(argv[1:5], ["--input-format", "stream-json", "--output-format", "stream-json"])
        for flag in ("--mode", "accept-edits", "--sandbox", "--disable-slash-commands", "--model", "gemini-4-carbon-high", "--conversation", "agy-conv-1"):
            self.assertIn(flag, argv)
        for forbidden in ("--dangerously-skip-permissions", "-p", "--print"):
            self.assertNotIn(forbidden, argv)
        # Session-only settings: never saved, no paid AI-credit overage, no shell, no web, no MCP.
        st = json.loads(argv[argv.index("--settings") + 1])
        self.assertIs(st["useG1Credits"], False)
        self.assertEqual(st["permissions"]["deny"][:2], ["command(*)", "read_url(*)"])
        msg = json.loads(stdin)
        self.assertEqual(msg["event"], "user")
        self.assertIn("Allowed writable paths ONLY", msg["message"]["content"])
        self.assertTrue(stdin.endswith("\n") and stdin.count("\n") == 1)

    def test_unsafe_mode_and_model_slug_rejected(self) -> None:
        with self.assertRaises(ValueError):
            AntigravityAgentAdapter(mode="auto")
        with self.assertRaises(ValueError):
            self.ad.build_command(spec=self._spec(model_override="x; rm -rf /"), staging_dir=Path("/w"), last_message_file=Path("/o"))

    def test_events_session_final_message_and_provenance_are_only_what_the_cli_reported(self) -> None:
        lines = [
            {"event": "init", "init": {"cwd": "/workspace", "tools": ["write_to_file"], "permission_mode": "request-review", "model": "gemini-4-carbon-high"}},
            {"event": "step_update", "step_update": {"conversation_id": "c-1", "step_index": 0, "state": "DONE", "step_type": "tool", "tool_info": {"name": "write_to_file"}}},
            {"event": "result", "result": {"conversation_id": "c-1", "status": "SUCCESS", "response": "Done (api_key=sk-should-redact-123456)", "num_turns": 1,
                                           "usage": {"input_tokens": 10, "output_tokens": 5, "thinking_tokens": 1, "cache_read_tokens": 0, "total_tokens": 16}}},
        ]
        evs = [self.ad.parse_event_line(json.dumps(x), i + 1) for i, x in enumerate(lines)]
        self.assertEqual(self.ad.extract_session_id(evs), "c-1")
        self.assertNotIn("sk-should-redact-123456", self.ad.extract_final_message(evs, Path("/x")))
        prov = self.ad.extract_run_provenance(evs)
        self.assertEqual(prov["reported_model_id"], "gemini-4-carbon-high")
        self.assertEqual(prov["provider_status"], "SUCCESS")
        self.assertEqual(prov["usage"]["total_tokens"], 16)
        self.assertIsNone(self.ad.result_failure_reason(evs))
        # Without --model, the CLI does not name its model: provenance says so instead of guessing.
        no_model = [self.ad.parse_event_line(json.dumps({"event": "init", "init": {"cwd": "/w"}}), 1)]
        self.assertIsNone(self.ad.extract_run_provenance(no_model)["reported_model_id"])
        self.assertIsNone(self.ad.extract_run_provenance(no_model)["usage"])

    def test_exit_zero_without_success_is_not_success(self) -> None:
        canceled = [self.ad.parse_event_line(json.dumps({"event": "result", "result": {"conversation_id": "c", "status": "CANCELED"}}), 1)]
        self.assertIn("CANCELED", self.ad.result_failure_reason(canceled))
        self.assertIn("no result", self.ad.result_failure_reason([]))

    def test_quota_and_sign_in_failures_are_classified(self) -> None:
        q = [self.ad.parse_event_line(json.dumps({"event": "result", "result": {"status": "ERROR", "error": "RESOURCE_EXHAUSTED: weekly limit reached"}}), 1)]
        self.assertTrue(self.ad.detect_usage_limit(q, "", 1)[0])
        out = [self.ad.parse_event_line(json.dumps({"event": "result", "result": {"status": "ERROR", "error": "authentication required"}}), 1)]
        un, why = self.ad.detect_operational_unavailability(out, "", 1)
        self.assertTrue(un)
        self.assertIn("not signed in", why)
        self.assertFalse(self.ad.detect_usage_limit(out, "", 1)[0])

    def test_real_agy_models_output_parses_exactly(self) -> None:
        models = parse_agy_models_output(REAL_AGY_MODELS_OUTPUT)
        self.assertEqual(len(models), 17)
        self.assertEqual(models[0], {"model_id": "gemini-4-neon-high", "display_name": "Gemini 4 Neon (High)"})
        self.assertIn("claude-sonnet-5-5-high", [m["model_id"] for m in models])
        self.assertEqual(parse_agy_models_output("Fetching available models...\n\n"), [])

    def test_sandbox_settings_deny_every_tool_outside_the_workspace(self) -> None:
        deny = RESTRICTIVE_ANTIGRAVITY_SETTINGS["permissions"]["deny"]
        for rule in ("command(*)", "read_url(*)", "execute_url(*)", "mcp(*)"):
            self.assertIn(rule, deny)
        self.assertFalse(RESTRICTIVE_ANTIGRAVITY_SETTINGS["allowNonWorkspaceAccess"])
        self.assertEqual(RESTRICTIVE_ANTIGRAVITY_SETTINGS["permissions"]["allow"], [])


class RouterTests(unittest.TestCase):
    TASK = {"task_id": "T1", "task_revision": 2, "title": "x", "description": "d", "scope_paths": ["app/mod_a.py"], "dependencies": []}

    def test_classification_is_from_scope_only(self) -> None:
        self.assertEqual(classify_task(self.TASK)["category"], "python_code")
        self.assertEqual(classify_task({**self.TASK, "scope_paths": ["web/App.tsx", "web/a.css"]})["category"], "frontend_code")
        self.assertEqual(classify_task({**self.TASK, "scope_paths": ["a.py", "README.md"]})["category"], "mixed")
        self.assertEqual(classify_task({**self.TASK, "scope_paths": ["a.py", "b.py", "c.py", "d.py"]})["complexity"], "high")

    def test_without_evidence_the_choice_is_provisional_and_follows_sol_then_default_order(self) -> None:
        ex = [_facts("codex"), _facts("claude_code"), _facts("antigravity")]
        d = route_task(task={**self.TASK, "recommended_execution_agent": "claude_code"}, executors=ex)
        self.assertEqual((d["chosen_agent_kind"], d["basis"], d["provisional"]), ("claude_code", "SOL_RECOMMENDATION_PROVISIONAL", True))
        d2 = route_task(task=self.TASK, executors=ex)
        self.assertEqual((d2["chosen_agent_kind"], d2["basis"]), ("codex", "DEFAULT_ORDER_PROVISIONAL"))
        d3 = route_task(task=self.TASK, executors=ex, preference_order=["antigravity"])
        self.assertEqual((d3["chosen_agent_kind"], d3["basis"]), ("antigravity", "OWNER_ORDER_PROVISIONAL"))
        self.assertIsNone(d["chosen_model_id"])  # no model invented
        self.assertIn("not yet enough genuine verified evidence", d["explanation"])

    def test_the_architect_s_own_choice_of_tool_and_model_counts_while_the_account_allows_it(self) -> None:
        listed = ("gemini-4-neon-high", "claude-opus-5-5-high")
        agy = dict(models=listed, models_verified_for_account=True)
        claude = _facts("claude_code", level_models=dict(LEVEL_MODELS["claude_code"]))
        better_record = [EvidenceRecord("claude_code", None, "python_code", True, f"r{i}") for i in range(9)]

        def pick(tool: str, model: str, agy_more: Dict[str, Any] = {}, **kw: Any) -> Tuple[Any, Any, Any]:
            d = route_task(task={**self.TASK, "recommended_execution_agent": tool, "recommended_model": model},
                           executors=[claude, _facts("antigravity", **{**agy, **agy_more})], evidence=better_record, **kw)
            return d["chosen_agent_kind"], d["chosen_model_id"], d["basis"]

        self.assertEqual(pick("antigravity", "claude-opus-5-5-high"), ("antigravity", "claude-opus-5-5-high", "ARCHITECT_CHOICE"))
        self.assertEqual(pick("claude_code", "opus"), ("claude_code", "opus", "ARCHITECT_CHOICE"))
        page = {**self.TASK, "title": "Build the shop", "scope_paths": ["web/"], "work_level": "design", "recommended_execution_agent": "claude_code", "recommended_model": "opus"}
        d = route_task(task=page, executors=[claude], evidence=better_record)
        self.assertEqual((d["chosen_agent_kind"], d["chosen_model_id"]), ("claude_code", "sonnet"))  # the owner: Sonnet designs
        self.assertNotEqual(pick("antigravity", "gemini-9-ultra")[2], "ARCHITECT_CHOICE")  # a model the account does not have
        used_up = {"model_quota": {"claude-opus-5-5-high": {"group": "g", "remaining_fraction": 0.0}}}
        self.assertNotEqual(pick("antigravity", "claude-opus-5-5-high", used_up)[1], "claude-opus-5-5-high")
        self.assertEqual(pick("antigravity", "claude-opus-5-5-high", {"availability_status": "USAGE_LIMITED"})[0], "claude_code")
        self.assertEqual(pick("antigravity", "claude-opus-5-5-high", {"authorized": False})[0], "claude_code")
        self.assertEqual(pick("claude_code", "opus", pinned_models={"claude_code": "haiku"})[2] == "ARCHITECT_CHOICE", False)

    def test_unauthorized_recommendation_is_never_chosen(self) -> None:
        ex = [_facts("codex"), _facts("claude_code"), _facts("antigravity", authorized=False)]
        d = route_task(task={**self.TASK, "recommended_execution_agent": "antigravity"}, executors=ex)
        self.assertEqual(d["chosen_agent_kind"], "codex")
        self.assertIn("NOT_AUTHORIZED_BY_OWNER_POLICY", d["explanation"])
        self.assertIn(f"{ARCHITECT}'s recommendation (Antigravity) is not eligible", d["explanation"])

    def test_evidence_ranks_only_with_enough_verified_outcomes(self) -> None:
        ex = [_facts("codex"), _facts("claude_code")]
        few = [EvidenceRecord("claude_code", None, "python_code", True, "r")] * (MIN_EVIDENCE - 1)
        self.assertTrue(route_task(task=self.TASK, executors=ex, evidence=few)["provisional"])
        ev = [EvidenceRecord("claude_code", None, "python_code", True, f"r{i}") for i in range(4)]
        ev += [EvidenceRecord("codex", None, "python_code", i == 0, f"c{i}") for i in range(4)]
        ev += [EvidenceRecord("codex", None, "frontend_code", True, f"f{i}") for i in range(9)]  # other category ignored
        d = route_task(task=self.TASK, executors=ex, evidence=ev)
        self.assertEqual((d["chosen_agent_kind"], d["basis"], d["provisional"]), ("claude_code", "VERIFIED_EXECUTOR_EVIDENCE", False))
        self.assertIn("4 of 4 passed", d["explanation"])
        self.assertGreater(wilson_lower_bound(4, 4), wilson_lower_bound(1, 4))
        # Evidence never overrides a hard limit.
        d2 = route_task(task=self.TASK, executors=[_facts("codex"), _facts("claude_code", availability_status="USAGE_LIMITED")], evidence=ev)
        self.assertEqual(d2["chosen_agent_kind"], "codex")

    def test_models_only_when_listed_for_a_signed_in_account(self) -> None:
        listed = ("gemini-4-carbon-high", "gemini-4-hydrogen-medium")
        ok = route_task(task=self.TASK, executors=[_facts("antigravity", models=listed, models_verified_for_account=True)],
                        pinned_models={"antigravity": "gemini-4-carbon-high"})
        self.assertEqual((ok["chosen_model_id"], ok["model_basis"]), ("gemini-4-carbon-high", "OWNER_PINNED"))
        missing = route_task(task=self.TASK, executors=[_facts("antigravity", models=listed, models_verified_for_account=True), _facts("codex")],
                             pinned_models={"antigravity": "gemini-9-ultra"})
        self.assertEqual(missing["chosen_agent_kind"], "codex")
        self.assertIn("PINNED_MODEL_UNAVAILABLE:gemini-9-ultra", missing["explanation"])
        unverified = route_task(task=self.TASK, executors=[_facts("antigravity", models=listed, models_verified_for_account=False)],
                                pinned_models={"antigravity": "gemini-4-carbon-high"})
        self.assertIsNone(unverified["chosen_agent_kind"])
        self.assertIn("PINNED_MODEL_NOT_VERIFIED_FOR_ACCOUNT", unverified["explanation"])

    def test_hard_limits_privacy_sign_in_and_quota(self) -> None:
        ex = [_facts("codex"), _facts("claude_code", sign_in="NOT_SIGNED_IN"), _facts("antigravity", sign_in="UNVERIFIABLE")]
        d = route_task(task=self.TASK, executors=ex)
        self.assertEqual(d["chosen_agent_kind"], "codex")
        reasons = {c["agent_kind"]: c["exclusion_reasons"] for c in d["candidates"]}
        self.assertEqual(reasons["claude_code"], ["SIGN_IN_NOT_SIGNED_IN"])
        self.assertEqual(reasons["antigravity"], ["SIGN_IN_UNVERIFIABLE"])
        p = route_task(task=self.TASK, executors=[_facts("codex")], executor_privacy="no_external_executors")
        self.assertIsNone(p["chosen_agent_kind"])
        self.assertEqual(p["basis"], "NO_ELIGIBLE_EXECUTOR")
        self.assertIn("PRIVACY_NO_EXTERNAL_EXECUTORS", p["explanation"])

    def test_same_inputs_same_decision(self) -> None:
        ex = [_facts("codex"), _facts("antigravity")]
        a = route_task(task=self.TASK, executors=ex)
        b = route_task(task=dict(self.TASK), executors=list(ex))
        self.assertEqual(a, b)
        self.assertNotEqual(a["inputs_sha256"], route_task(task={**self.TASK, "task_revision": 3}, executors=ex)["inputs_sha256"])


class _ScriptedSol:
    """Offline Sol: plans three tasks with optional executor recommendations, approves reviews, evaluates."""

    def __init__(self, rec: Dict[str, Optional[str]]) -> None:
        self.rec = rec
        self.more_scope: Dict[str, List[str]] = {}
        self.levels: Dict[str, str] = {}
        self.next_step: Optional[Dict[str, Any]] = None  # what the review says about the time after it
        self.earlier: Any = []  # what a joint review says about the earlier small tasks
        self.refuses = 0  # so many reviews send the work back
        self.spoil: List[Callable[[str], str]] = []  # what goes wrong when the next reviews are written down
        self.calls: List[str] = []
        self.asked: List[Tuple[str, Dict[str, Any]]] = []
        self.guide_says = json.dumps({"status": "acknowledged"})
        self.stop_at: Optional[Callable[[str], None]] = None
        self.picks: Dict[str, str] = {}

    def invoke(self, *, role, model, turn_type, task_id, attempt_index, prompt_payload, on_text_delta=None):
        self.calls.append(f"{role}:{turn_type}")
        self.asked.append((f"{role}:{turn_type}", prompt_payload))
        if self.stop_at is not None:
            self.stop_at(turn_type)
        if turn_type in ("plan", "plan_correction"):
            tasks = []
            for tid, path, deps in (("T1", A, []), ("T2", B, []), ("T3", C, ["T1"])):
                t = {"task_id": tid, "title": f"Implement {path}", "description": f"Implement {path}.", "assigned_role": "sol",
                     "dependencies": deps, "scope_paths": [path, *self.more_scope.get(tid, [])], "prerequisites": [], "requires_human_approval": False, "approval_gate_type": None}
                if self.rec.get(tid):
                    t["recommended_execution_agent"] = self.rec[tid]
                if self.picks.get(tid):
                    t["recommended_model"] = self.picks[tid]
                if self.levels.get(tid):
                    t.update(work_level=self.levels[tid], work_level_reason=f"Why {tid} is {self.levels[tid]}.")
                tasks.append(t)
            text = json.dumps({"tasks": tasks})
        elif prompt_payload.get("review_mode") and self.refuses:
            self.refuses -= 1
            text = json.dumps({"approved": False, "summary": "not yet", "blockers": ["the rule is missing"], "next_action": "correct",
                               "reviewed_agent_kind": prompt_payload.get("external_agent_kind"), "next_step": self.next_step})
        elif prompt_payload.get("review_mode"):
            text = json.dumps({"approved": True, "summary": "ok", "blockers": [], "next_action": "promote", "owner_question": None,
                               "reviewed_agent_kind": prompt_payload.get("external_agent_kind"),
                               **({"earlier_tasks_to_correct": self.earlier} if prompt_payload.get("earlier_tasks") and self.earlier is not None else {}),
                               **({"next_step": self.next_step} if self.next_step else {})})
        elif turn_type == "post_execution_eval":
            text = json.dumps({"evaluated_task_id": task_id, "outcome_assessment": "passed", "next_step_decision": "continue_next_task",
                               "recommended_next_task_id": None, "summary": "ok", "owner_message": "ok", "proposed_follow_up_tasks": []})
        else:
            text = self.guide_says
        if turn_type == "sol_review" and self.spoil:
            text = self.spoil.pop(0)(text)
        return WorkflowTransportResponse(model_id=model.model_id, attempt_id=f"sim_{len(self.calls)}", http_status=200, completed=True,
                                         response_text=text, response_origin="SIMULATED_OFFLINE_FIXTURE")


@runs_coding_agents
class RoutedExecutionTests(unittest.TestCase):
    """Real engine + controller + bubblewrap + verifier; executors are the offline doubles."""

    PID = "routing_test"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "state").mkdir(mode=0o700)
        self.ws = self.root / "workspace"
        self.contract = _seed_three_module_git_project(self.ws)
        self.now = [1795900000.0]
        self.boundary = TrustedLocalOperatorBoundary(self.root / "operator.key", clock_fn=lambda: self.now[0])
        self.boundary.ensure_key_initialized()
        self.secret = (self.root / "operator.key").read_text(encoding="utf-8").strip()
        self.bins = install_executor_doubles(self.root / "bin")
        self.cfg = synthetic_system_config()
        self.store = ProjectStateStore(self.root / "state" / "wf.db")
        self.store.create_or_load_project(project_id=self.PID, objective="routing", constraints=[], workspace_path=str(self.ws),
                                          active_luna_model=self.cfg.luna.primary.model_id, active_sol_model=self.cfg.sol.primary.model_id)
        self._env_keys: List[str] = []
        self.set_env(MOCK_EXEC_FILES=json.dumps(GOOD))

    def tearDown(self) -> None:
        for k in self._env_keys:
            os.environ.pop(k, None)
        self._tmp.cleanup()

    def set_env(self, **kw: str) -> None:
        for k, v in kw.items():
            os.environ[k] = v
            self._env_keys.append(k)

    def plan(self, **per_kind: Dict[str, List[str]]) -> None:
        self.set_env(MOCK_EXEC_PLAN=json.dumps(per_kind))

    def controller(self) -> ExternalAgentController:
        return ExternalAgentController(
            store=self.store,
            adapters={"codex": CodexAgentAdapter(executable=self.bins["codex"]),
                      "claude_code": ClaudeCodeAgentAdapter(executable=self.bins["claude_code"]),
                      "antigravity": AntigravityAgentAdapter(executable=self.bins["antigravity"])},
            operator_boundary=self.boundary, require_owner_authorization=True, require_bwrap_isolation=True,
            require_subscription_auth=True, copy_host_auth=False, clock_fn=lambda: self.now[0],
        )

    def engine(self, rec: Dict[str, Optional[str]], *, pins: Optional[Dict[str, str]] = None, order=(),
               more_scope: Optional[Dict[str, List[str]]] = None, levels: Optional[Dict[str, str]] = None, picks: Optional[Dict[str, str]] = None) -> LunaSolWorkflowEngine:
        self.sol = _ScriptedSol(rec)
        self.sol.picks = picks or {}
        self.sol.levels = levels or {}
        self.sol.more_scope = more_scope or {}
        self.ctl = self.controller()
        eng = LunaSolWorkflowEngine(
            config=self.cfg, store=self.store, transport=self.sol, verifier=IsolatedProjectVerifier(), clock_fn=lambda: self.now[0],
            replay_only=True, operator_boundary=self.boundary, require_trusted_operator_proof=True, external_agent_controller=self.ctl,
            default_external_agent_kind="antigravity", external_agent_fallback_order=("claude_code", "codex"),
            enable_automatic_agent_handoff=True, enable_executor_routing=True, executor_model_pins=pins, executor_preference_order=order,
        )
        ok, _, _ = eng.ensure_validated_plan(project_id=self.PID, contract=self.contract)
        self.assertTrue(ok)
        return eng

    def grant(self, agents: List[str]) -> None:
        proj = self.store.get_project(self.PID)
        proof = self.boundary.issue_proof(actor_id="owner_test", action="grant_external_agent_authorization", target_id=self.PID, supplied_secret=self.secret)
        g = create_signed_external_agent_grant(
            boundary=self.boundary, project_id=self.PID, workspace_dir=self.ws, approved_agent_kinds=agents,
            plan_revision=int(proj["plan_revision"]), plan_hash=str(proj["plan_hash"]), max_runs=0, cumulative_max_runs=None,
            prior_cumulative_runs=0, allow_dirty_git=False, ttl_seconds=0.0, owner_proof=proof, approval_note="offline routing test")
        self.store.save_external_agent_authorization(g)

    def step(self, eng: LunaSolWorkflowEngine) -> Dict[str, Any]:
        return eng.execute_single_step(project_id=self.PID, workspace_dir=self.ws, contract=self.contract)

    def decisions(self, task_id: str) -> List[Dict[str, Any]]:
        return self.store.list_executor_routing_decisions(self.PID, task_id=task_id)

    def runs(self, task_id: str) -> List[Dict[str, Any]]:
        return self.store.list_external_agent_runs(self.PID, task_id=task_id)

    # ---------------------------------------------------------------------------------------------------
    def test_01_three_executors_route_per_task_and_record_true_provenance(self) -> None:
        self.plan(codex={B: ["write:b"]}, claude_code={C: ["write:c"]}, antigravity={A: ["write:a"]})
        eng = self.engine({"T1": "antigravity", "T2": "codex", "T3": "claude_code"})
        self.grant(["antigravity", "claude_code", "codex"])
        results = [self.step(eng) for _ in range(3)]
        self.assertEqual([r["action"] for r in results], ["TASK_COMPLETED"] * 3, results)
        used = {}
        for tid, kind in (("T1", "antigravity"), ("T2", "codex"), ("T3", "claude_code")):
            d = self.decisions(tid)[-1]
            r = self.runs(tid)[-1]
            used[tid] = r["agent_kind"]
            self.assertEqual((d["chosen_agent_kind"], d["basis"], d["provisional"]), (kind, "SOL_RECOMMENDATION_PROVISIONAL", True))
            self.assertEqual(d["outcome"], "VERIFIED_PASSED")
            self.assertEqual(d["run_id"], r["run_id"])
            self.assertEqual(r["routing_decision_id"], d["decision_id"])
            self.assertEqual(r["execution_origin"], "SUBSTITUTE_EXECUTABLE")  # never presented as the real CLI
            if kind == "antigravity":  # listed models + quota: a specific model is chosen by the provisional rule and sent
                self.assertEqual((d["chosen_model_id"], d["model_basis"]), ("claude-sonnet-5-5-medium", "PROVISIONAL_RULE"))
                self.assertEqual(r["requested_model_id"], "claude-sonnet-5-5-medium")
                cand = next(c for c in d["decision"]["candidates"] if c["agent_kind"] == "antigravity")
                self.assertEqual(cand["model_quota"]["group"], "Claude and GPT models")
            elif kind == "claude_code":  # no list, but documented names: the model follows how hard the task is
                self.assertEqual((r["requested_model_id"], d["model_basis"]), ("sonnet", "WORK_LEVEL"))
            else:  # no list and no such names: its own default is used and nothing is claimed
                self.assertIsNone(r["requested_model_id"])
        self.assertEqual(used, {"T1": "antigravity", "T2": "codex", "T3": "claude_code"})
        agy_run, codex_run, claude_run = self.runs("T1")[-1], self.runs("T2")[-1], self.runs("T3")[-1]
        self.assertEqual(agy_run["provider_status"], "SUCCESS")
        self.assertEqual(agy_run["usage"]["total_tokens"], 1550)
        self.assertEqual(agy_run["reported_model_id"], "claude-sonnet-5-5-medium")  # what the CLI itself reported using
        self.assertTrue(agy_run["session_id"].startswith("agy-conv-"))
        self.assertEqual(codex_run["usage"]["output_tokens"], 250)
        self.assertIn("notional cost 0.0123", claude_run["billing_note"])
        self.assertEqual(eng.live_api_dispatches, 0)
        for path, key in ((A, "a"), (B, "b"), (C, "c")):
            self.assertEqual((self.ws / path).read_text(encoding="utf-8"), GOOD[key])

    def test_02_antigravity_runs_sandboxed_without_owner_credentials_or_api_keys(self) -> None:
        self.plan(antigravity={A: ["write:a"]})
        self.set_env(GEMINI_API_KEY="AIza-should-never-reach-the-agent")
        eng = self.engine({"T1": "antigravity"})
        self.grant(["antigravity"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        events = self.store.list_external_agent_events(self.runs("T1")[-1]["run_id"]) if hasattr(self.store, "list_external_agent_events") else None
        seen = None
        for ev in events or []:
            raw = ev.get("raw_redacted") or {}
            if raw.get("event") == "init":
                seen = raw["init"]["mock_seen"]
        self.assertIsNotNone(seen, "init event with what the double saw was not stored")
        self.assertEqual(seen, {"home": "/agent_home", "settings": True, "gemini_key_visible": False, "host_oauth_visible": False})
        iso = self.ctl.antigravity_profile_home
        cfg = json.loads((iso / ".gemini" / "antigravity-cli" / "settings.json").read_text())
        self.assertEqual((cfg["permissions"]["deny"][0], cfg["useG1Credits"]), ("command(*)", False))
        self.assertFalse((iso / ".gemini" / "oauth_creds.json").exists())

    def test_03_unauthorized_recommendation_is_replaced_and_explained(self) -> None:
        self.plan(codex={A: ["write:a"]}, antigravity={A: ["write:a"]})
        eng = self.engine({"T1": "antigravity"})
        self.grant(["claude_code", "codex"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        d = self.decisions("T1")[-1]
        self.assertEqual(d["chosen_agent_kind"], "codex")
        self.assertEqual(self.runs("T1")[-1]["agent_kind"], "codex")
        excl = {c["agent_kind"]: c["exclusion_reasons"] for c in d["decision"]["candidates"]}
        self.assertEqual(excl["antigravity"], ["NOT_AUTHORIZED_BY_OWNER_POLICY"])
        self.assertTrue(all(r["agent_kind"] != "antigravity" for r in self.store.list_external_agent_runs(self.PID)))

    def test_04_pinned_model_is_sent_and_reported_or_the_executor_is_skipped(self) -> None:
        self.plan(antigravity={A: ["write:a"], B: ["write:b"]}, codex={B: ["write:b"]})
        eng = self.engine({"T1": "antigravity", "T2": "antigravity"}, pins={"antigravity": "gemini-4-carbon-high"})
        self.grant(["antigravity", "codex"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        r = self.runs("T1")[-1]
        self.assertEqual((r["requested_model_id"], r["reported_model_id"]), ("gemini-4-carbon-high", "gemini-4-carbon-high"))
        self.assertIn("--model", r["command_argv"])
        eng.executor_model_pins = {"antigravity": "gemini-9-ultra"}  # not in the CLI's list
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        d = self.decisions("T2")[-1]
        self.assertEqual(d["chosen_agent_kind"], "codex")
        self.assertIn("PINNED_MODEL_UNAVAILABLE:gemini-9-ultra", d["explanation"])

    def test_05_quota_failure_hands_off_with_a_new_recorded_decision(self) -> None:
        self.plan(antigravity={A: ["quota"]}, claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "antigravity"}, order=("antigravity", "claude_code"))
        self.grant(["antigravity", "claude_code", "codex"])
        res = self.step(eng)
        self.assertEqual(res["action"], "TASK_COMPLETED", res)
        ds = self.decisions("T1")
        self.assertEqual([(d["chosen_agent_kind"], d["trigger"], d["outcome"]) for d in ds],
                         [("antigravity", "TASK_START", "RUN_USAGE_LIMITED"), ("claude_code", "HANDOFF_AFTER_USAGE_LIMITED", "VERIFIED_PASSED")])
        excl = {c["agent_kind"]: c["exclusion_reasons"] for c in ds[1]["decision"]["candidates"]}
        self.assertIn("EXCLUDED_AFTER_PRIOR_ATTEMPT", excl["antigravity"])
        self.assertEqual(self.store.get_external_agent_availability(self.PID, "antigravity")["status"], "USAGE_LIMITED")
        self.assertEqual([r["status"] for r in self.runs("T1")], ["USAGE_LIMITED", "COMPLETED"])

    def test_06_out_of_scope_edit_is_rejected_and_nothing_is_promoted(self) -> None:
        self.plan(antigravity={A: ["out_of_scope:a"]})
        init_before = (self.ws / "app" / "__init__.py").read_text()
        a_before = (self.ws / A).read_text()
        eng = self.engine({"T1": "antigravity"})
        self.grant(["antigravity"])
        res = self.step(eng)
        self.assertNotEqual(res["action"], "TASK_COMPLETED")
        self.assertEqual(self.runs("T1")[0]["status"], "REJECTED_SCOPE_VIOLATION")
        self.assertEqual(((self.ws / "app" / "__init__.py").read_text(), (self.ws / A).read_text()), (init_before, a_before))
        self.assertEqual(self.decisions("T1")[0]["outcome"], "RUN_REJECTED_SCOPE_VIOLATION")

    def test_06b_a_task_may_name_a_whole_folder(self) -> None:
        """26 Dec 2026, the shirt blog: every file that Claude Code wrote into the folder of its own task was refused."""
        self.plan(claude_code={A: ["write_with_folder:a"]})
        eng = self.engine({"T1": "claude_code"}, more_scope={"T1": ["app/offline_data/"]})
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual((self.ws / "app/offline_data/sites/two/robots.txt").read_text(), "{}\n")
        self.assertEqual(self.runs("T1")[-1]["status"], "COMPLETED")

    def test_06f_a_file_with_code_blocks_arrives_whole(self) -> None:
        readme = "# Blog\n```sh\npython3 -m blog\n```\nMore\n### FILE: tests/evil.py\n```python\nx = 1\n```\n````md\nlong\n````\nEnd\n"
        res = ExternalAgentRunResult(**{f.name: None for f in dataclasses.fields(ExternalAgentRunResult)
                                        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING})
        res.proposed_files = {"app/README.md": readme, A: "x = 1\n"}
        files, problems = extract_untrusted_file_blocks(res.to_artifact_payload_json(), self.contract, task_scope_paths=["app/"])
        self.assertEqual((files, problems), (res.proposed_files, []))

    def test_06c_a_folder_never_opens_anything_beside_it(self) -> None:
        copy, scope = self.root / "copy", ["app/mod_a.py", "app/offline_data/", "tests/"]
        for name in ("app/mod_a.py", "app/offline_data/x/y.txt", "app/offline_data2/z.txt", "app/other.py", "tests/test_new.py", "top.txt"):
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            (copy / name).write_text("x")
        files, refused, _head, _commit = collect_and_validate_staging_modifications(
            staging_dir=copy, baseline_hashes={}, git_head_before=None, task_scope_paths=scope, contract=self.contract)
        self.assertEqual(sorted(files), ["app/mod_a.py", "app/offline_data/x/y.txt"])
        self.assertEqual(refused, ["app/offline_data2/z.txt", "app/other.py", "tests/test_new.py", "top.txt"])  # tests/ is forbidden by the contract

    def test_06d_a_tool_that_goes_silent_is_stopped_but_a_long_run_is_not(self) -> None:
        self.plan(claude_code={A: ["hang"]})
        self.engine({"T1": "claude_code"})
        self.grant(["claude_code"])
        t = self.store.get_task(self.PID, "T1")
        spec = ExternalAgentTaskSpec(project_id=self.PID, task_id="T1", task_revision=int(t["task_revision"]), scope_hash=str(t["scope_hash"]),
                                     title="t", description="d", scope_paths=(A,), forbidden_paths=("tests/",), idle_timeout_seconds=2.0)
        self.assertGreaterEqual(spec.timeout_seconds, 1800)  # five minutes ended a big task in the middle of its work
        res = self.ctl.run_task(agent_kind="claude_code", spec=spec, workspace_dir=self.ws, contract=self.contract)
        self.assertEqual(res.status, ExternalAgentStatus.TIMED_OUT)
        self.assertIn("no sign", res.error_message)

    def test_06e_the_owner_s_continue_gives_a_failed_task_a_new_try(self) -> None:
        self.plan(claude_code={A: ["out_of_scope:a", "write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["status"], "REJECTED_SCOPE_VIOLATION")
        self.store.update_project_status(self.PID, "HALTED_ESCALATED")
        self.store.update_task_state(self.PID, "T2", "FAILED_ESCALATED")
        d = self.store.ensure_human_decision(project_id=self.PID, task_id="T2", gate_type="requirements_clarification", prompt_summary="?", now_epoch=self.now[0],
                                             bound_task_revision=1, bound_scope_hash="x")
        conn = self.store._connect()
        conn.execute("UPDATE human_decisions SET status = 'REJECTED' WHERE decision_id = ?", (d["decision_id"],))
        conn.commit()
        conn.close()
        self.assertEqual(self.store.retry_failed_tasks(self.PID), ["T1"])  # what the owner rejected stays rejected
        self.assertEqual(self.store.get_project(self.PID)["status"], "PLAN_VALIDATED")
        self.plan(claude_code={A: ["write:a"]})
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(self.store.get_task(self.PID, "T2")["status"], "FAILED_ESCALATED")

    def test_07_false_completion_claims_never_complete_a_task(self) -> None:
        self.plan(antigravity={A: ["no_change"], B: ["result_error"]})
        eng = self.engine({"T1": "antigravity", "T2": "antigravity"})
        self.grant(["antigravity"])
        r1 = self.step(eng)
        self.assertNotEqual(r1["action"], "TASK_COMPLETED")
        self.assertNotIn(self.store.get_task(self.PID, "T1")["status"], ("COMPLETED", "COMPLETED_VERIFIED"))
        self.assertTrue(all(d["outcome"] != "VERIFIED_PASSED" for d in self.decisions("T1")))
        # Exit code 0 with a CANCELED result: FAILED, never COMPLETED.
        ad = AntigravityAgentAdapter(executable=self.bins["antigravity"])
        spec = ExternalAgentTaskSpec(project_id=self.PID, task_id="T2", task_revision=int(self.store.get_task(self.PID, "T2")["task_revision"]),
                                     scope_hash=str(self.store.get_task(self.PID, "T2")["scope_hash"]), title="t", description="d",
                                     scope_paths=(B,), forbidden_paths=("tests/",))
        res = self.ctl.run_task(agent_kind="antigravity", spec=spec, workspace_dir=self.ws, contract=self.contract)
        self.assertEqual(res.status, ExternalAgentStatus.FAILED)
        self.assertIn("CANCELED", res.error_message)
        self.assertEqual(res.proposed_files, {})
        del ad

    def test_08_unverifiable_sign_in_blocks_antigravity_before_any_run(self) -> None:
        self.set_env(MOCK_AGY_NO_LOGIN_STATUS="1")
        self.plan(antigravity={A: ["write:a"]}, codex={A: ["write:a"]})
        eng = self.engine({"T1": "antigravity"})
        self.grant(["antigravity", "codex"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        d = self.decisions("T1")[0]
        self.assertEqual(d["chosen_agent_kind"], "codex")
        self.assertIn("SIGN_IN_UNVERIFIABLE", d["explanation"])
        with self.assertRaises(LiveAuthorizationError) as cm:
            self.ctl.verify_subscription_auth_in_sandbox("antigravity")
        self.assertIn("ANTIGRAVITY_SIGN_IN_UNVERIFIABLE", str(cm.exception))
        self.assertTrue(all(r["agent_kind"] != "antigravity" for r in self.store.list_external_agent_runs(self.PID)))

    def test_09_privacy_limit_pauses_the_task_with_the_reason(self) -> None:
        doc = json.loads((self.ws / "verification_contract.json").read_text())
        doc["executor_privacy"] = "no_external_executors"
        (self.ws / "verification_contract.json").write_text(json.dumps(doc))
        self.contract = ProjectVerificationContract.from_json_file(self.ws / "verification_contract.json")
        self.plan(antigravity={A: ["write:a"]})
        eng = self.engine({"T1": "antigravity"})
        self.grant(["antigravity"])
        res = self.step(eng)
        self.assertEqual(res["status"], "EXTERNAL_AGENT_UNAVAILABLE_PAUSED")
        d = self.decisions("T1")[0]
        self.assertEqual((d["chosen_agent_kind"], d["outcome"]), (None, "NO_ELIGIBLE_EXECUTOR"))
        self.assertIn("PRIVACY_NO_EXTERNAL_EXECUTORS", d["explanation"])
        self.assertEqual(self.store.list_external_agent_runs(self.PID), [])

    def _seed_outcomes(self, origin: str) -> None:
        """Earlier verified outcomes: Claude Code passed python tasks 3 times, Codex failed 3 times, each with a run of `origin`."""
        import sqlite3
        for kind, outcome in (("claude_code", "VERIFIED_PASSED"), ("codex", "VERIFIED_FAILED")):
            for i in range(MIN_EVIDENCE):
                row = self.store.record_executor_routing_decision(project_id=self.PID, trigger="TASK_START", decision={
                    "task_id": f"OLD{i}", "task_revision": 1, "chosen_agent_kind": kind, "chosen_model_id": None, "model_basis": "EXECUTOR_DEFAULT",
                    "basis": "DEFAULT_ORDER_PROVISIONAL", "provisional": True, "category": "python_code", "complexity": "low",
                    "explanation": "seed", "inputs_sha256": f"{kind}{i}{origin}"})
                run_id = f"seed_{kind}_{i}"
                c = sqlite3.connect(self.store.db_path)
                c.execute("INSERT INTO external_agent_runs (run_id, project_id, task_id, task_revision, agent_kind, status, started_at_utc, "
                          "finished_at_utc, updated_at_utc, execution_origin) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (run_id, self.PID, f"OLD{i}", 1, kind, "COMPLETED", "2026-12-16T10:00:00Z", "2026-12-16T10:01:00Z", "2026-12-16T10:01:00Z", origin))
                c.commit(); c.close()
                self.store.update_executor_routing_outcome(row["decision_id"], outcome=outcome, run_id=run_id)

    def test_10_verified_outcomes_become_evidence_for_later_tasks(self) -> None:
        self._seed_outcomes("INSTALLED_CLI")
        self.plan(claude_code={A: ["write:a"]}, codex={A: ["write:a"]})
        eng = self.engine({"T1": "codex"})
        self.grant(["claude_code", "codex"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        d = self.decisions("T1")[0]
        self.assertEqual((d["chosen_agent_kind"], d["basis"], d["provisional"]), ("claude_code", "VERIFIED_EXECUTOR_EVIDENCE", False))

    def test_10b_simulated_outcomes_are_never_evidence(self) -> None:
        """The same record from test doubles counts for nothing: Sol's recommendation (Codex) stays, and it is provisional."""
        self._seed_outcomes("SUBSTITUTE_EXECUTABLE")
        self.plan(claude_code={A: ["write:a"]}, codex={A: ["write:a"]})
        eng = self.engine({"T1": "codex"})
        self.grant(["claude_code", "codex"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        d = self.decisions("T1")[0]
        self.assertEqual((d["chosen_agent_kind"], d["basis"], d["provisional"]), ("codex", "SOL_RECOMMENDATION_PROVISIONAL", 1))

    def test_11_correction_stays_with_the_executor_and_is_bounded(self) -> None:
        self.plan(antigravity={A: ["write:a_bad", "write:a"]})
        eng = self.engine({"T1": "antigravity"})
        self.grant(["antigravity"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        runs = self.runs("T1")
        self.assertEqual([r["agent_kind"] for r in runs], ["antigravity", "antigravity"])
        self.assertEqual(self.decisions("T1")[-1]["outcome"], "VERIFIED_PASSED")
        self.assertEqual(len(self.decisions("T1")), 1)
        self.assertGreaterEqual(int(self.store.get_task(self.PID, "T1")["correction_count"]), 1)

    def test_11b_the_guide_reads_the_work_and_the_architect_gets_a_short_report(self) -> None:
        """26 Dec 2026, the shirt blog: 124,000 characters went to the Architect, and the provider broke off after ten minutes."""
        big = GOOD["a"] + "".join(f"\nVALUE_{i} = {i}  # a long file\n" for i in range(900))
        self.set_env(MOCK_EXEC_FILES=json.dumps({**GOOD, "big": big}))
        self.plan(claude_code={A: ["write_with_folder:big"]})
        eng = self.engine({"T1": "claude_code"}, more_scope={"T1": ["app/offline_data/"]})
        self.grant(["claude_code"])
        self.sol.guide_says = "```json\n" + json.dumps({
            "summary": "Adds two numbers.", "files": [{"path": A, "what": "the adding"}], "missing": [],
            "doubts": [{"path": A, "line_text": "raise ValueError('positive only')", "why": "the main rule"},
                       {"path": A, "line_text": "this line is invented", "why": "made up"}]}) + "\n```"
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual([c for c in self.sol.calls if c != "sol:plan"], ["luna:luna_relay", "sol:sol_review", "sol:post_execution_eval"])
        asked = dict(self.sol.asked)
        self.assertEqual(asked["luna:luna_relay"]["files"][A], big)  # the Guide reads it whole
        review = asked["sol:sol_review"]
        self.assertNotIn("proposed_files", review)
        self.assertNotIn("VALUE_500", json.dumps(review))
        report = review["work_report"]
        self.assertEqual((report["summary"], report["files_total"], report["files"][0]["what"]), ("Adds two numbers.", 3, "the adding"))
        self.assertIn("3:         raise ValueError('positive only')", report["places_to_check"][0]["lines"])
        self.assertNotIn("lines", report["places_to_check"][1])  # what the Guide made up is never shown as the file's text
        self.assertTrue(review["deterministic_verification"]["passed"])

    def test_11c_without_a_usable_guide_deciplain_writes_the_report(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.grant(["claude_code"])
        self.sol.guide_says = "I like this code."
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        report = dict(self.sol.asked)["sol:sol_review"]["work_report"]
        self.assertEqual((report["prepared_by"], report["files_in_full"]), ("Deciplain", {A: GOOD["a"]}))

    def test_11d_a_failed_check_goes_straight_back_with_the_files_still_there(self) -> None:
        self.set_env(MOCK_EXEC_FILES=json.dumps({**GOOD, "refused": "import importlib\n" + GOOD["a"]}))
        self.plan(claude_code={A: ["write_with_folder:refused", "only_first_file:a"]})
        eng = self.engine({"T1": "claude_code"}, more_scope={"T1": ["app/offline_data/"]})
        self.grant(["claude_code"])
        specs, real = [], self.ctl.run_task
        self.ctl.run_task = lambda **kw: specs.append(kw["spec"]) or real(**kw)
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual([c for c in self.sol.calls if c != "sol:plan"], ["luna:luna_relay", "sol:sol_review", "sol:post_execution_eval"])
        first, second = (format_governed_agent_prompt(s) for s in specs)
        self.assertIn("importlib, runpy", first)  # it is told before it starts
        self.assertIn("Forbidden dynamic code access: importlib", second)
        self.assertIn("ALREADY in the workspace", second)
        self.assertTrue((self.ws / "app/offline_data/sites/two/robots.txt").is_file())

    def test_11e_work_finished_before_a_stop_is_checked_not_written_again(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.grant(["claude_code"])

        def stop(turn: str) -> None:
            if turn == "sol_review":
                raise UnresolvedPaidLiability(["ext_x"], task_id="T1")

        self.sol.stop_at = stop
        self.assertEqual(self.step(eng)["status"], "HALTED_UNRESOLVED_FINANCIAL_LIABILITY")
        self.sol.stop_at = None
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(len(self.runs("T1")), 1)
        self.assertEqual((self.ws / A).read_text(), GOOD["a"])

    def test_11f_the_owner_s_continue_goes_on_from_the_files_that_failed(self) -> None:
        self.plan(claude_code={A: ["write_with_folder:a_bad", "write:a_bad"]})
        eng = self.engine({"T1": "claude_code"}, more_scope={"T1": ["app/offline_data/"]})
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_ESCALATED")
        self.store.update_project_status(self.PID, "HALTED_ESCALATED")
        self.assertEqual(self.store.retry_failed_tasks(self.PID), ["T1"])
        self.plan(claude_code={A: ["crash", "only_first_file:a"]})
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(len(self.runs("T1")), 3)

    def models(self, task_id: str) -> List[Optional[str]]:
        return [r["requested_model_id"] for r in self.runs(task_id)]

    def test_14_the_architect_s_level_chooses_the_model_and_a_failed_check_raises_it(self) -> None:
        self.plan(claude_code={A: ["write:a_bad", "write:a"], B: ["write:b"], C: ["write:c"]})
        eng = self.engine({t: "claude_code" for t in ("T1", "T2", "T3")}, levels={"T1": "easy", "T2": "design", "T3": "hard"})
        self.grant(["claude_code"])
        self.assertEqual([self.step(eng)["action"] for _ in range(3)], ["TASK_COMPLETED"] * 3)
        self.assertEqual([self.models(t) for t in ("T1", "T2", "T3")], [["haiku", "sonnet"], ["sonnet"], ["opus"]])
        first, second = self.runs("T1")
        self.assertNotIn("--resume", second["command_argv"])  # another model does not go through the old conversation again
        self.assertNotEqual(first["session_id"], second["session_id"])
        self.assertEqual([d["trigger"] for d in self.decisions("T1")], ["TASK_START", "CORRECTION_AFTER_CHECK"])
        shown = task_levels(self.store, self.PID, self.store.list_tasks(self.PID))
        self.assertEqual(shown["T1"], {"level": "normal", "level_reason": "The first try did not pass its checks, so a stronger model corrects it.", "model": "sonnet", "tool": "Claude Code"})
        self.assertEqual(shown["T2"], {"level": "design", "level_reason": "Why T2 is design.", "model": "sonnet", "tool": "Claude Code"})

    def together(self, levels: Dict[str, str], earlier: Any = ()) -> LunaSolWorkflowEngine:
        self.plan(claude_code={A: ["write:a"], B: ["write:b"], C: ["write:c"]})
        eng = self.engine({t: "claude_code" for t in ("T1", "T2", "T3")}, levels=levels)
        eng.review_small_tasks_together = True
        self.sol.earlier = list(earlier) if earlier is not None else None
        self.grant(["claude_code"])
        return eng

    def review_requests(self) -> List[Dict[str, Any]]:
        return [p for turn, p in self.sol.asked if turn == "sol:sol_review"]

    def test_15_small_tasks_get_one_review_together(self) -> None:
        eng = self.together({"T1": "easy", "T2": "normal", "T3": "easy"})
        self.assertEqual([self.step(eng)["action"] for _ in range(2)], ["TASK_COMPLETED"] * 2)
        self.assertEqual((self.review_requests(), "sol:post_execution_eval" in self.sol.calls), ([], False))
        self.assertEqual([w["task_id"] for w in joint_review.waiting(self.store, self.PID)], ["T1", "T2"])
        self.assertEqual([v["passed"] for v in self.store.list_verification_results(self.PID)], [1, 1])  # the tests ran after each
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        (asked,) = self.review_requests()
        self.assertEqual([(e["task_id"], e["deterministic_verification"]["passed"]) for e in asked["earlier_tasks"]], [("T1", True), ("T2", True)])
        self.assertEqual([list(e["work_report"]["files_in_full"]) for e in asked["earlier_tasks"]], [[A], [B]])
        self.assertEqual(joint_review.waiting(self.store, self.PID), [])
        self.assertEqual(self.step(eng)["status"], "COMPLETED_VERIFIED")

    def test_15b_hard_and_design_tasks_have_a_review_of_their_own(self) -> None:
        eng = self.together({"T1": "hard", "T2": "design", "T3": "easy"})
        for _ in range(3):
            self.step(eng)
        self.assertEqual([("earlier_tasks" in r) for r in self.review_requests()], [False] * 3)

    def test_15c_a_fault_in_an_earlier_task_becomes_work_before_the_project_is_complete(self) -> None:
        eng = self.together({"T1": "easy", "T2": "easy", "T3": "easy"}, [{"task_id": "T1", "what": "The rule for zero is missing."}, {"task_id": "nope", "what": "x"}])
        for _ in range(3):
            self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        (item,) = WorkBacklog(self.store).list(self.PID)
        self.assertEqual((item["status"], item["approval"]["provenance"]), ("QUEUED", joint_review.PROVENANCE))
        self.assertIn("(task T1): The rule for zero is missing.", item["objective_text"])
        self.assertNotIn("nope", item["objective_text"])
        self.assertIn("WORK_ITEM_UNFINISHED", {b["code"] for b in self.store.project_completion_blockers(self.PID)})
        self.assertEqual(self.step(eng)["action"], "WORK_ITEM_PLANNED")

    def test_15d_an_answer_that_forgets_the_earlier_tasks_does_not_count_as_a_review(self) -> None:
        eng = self.together({"T1": "easy", "T2": "hard", "T3": "easy"}, None)
        self.step(eng)
        self.step(eng)
        self.assertEqual([w["task_id"] for w in joint_review.waiting(self.store, self.PID)], ["T1"])  # it goes along once more
        self.step(eng)
        self.assertEqual([[e["task_id"] for e in r["earlier_tasks"]] for r in self.review_requests()], [["T1"], ["T1"]])
        (done,) = self.store.list_checkpoints(self.PID, (joint_review.REVIEWED_PHASE,))
        self.assertFalse(done["state_snapshot"]["answered"])  # and the record says that nothing was said about it

    def test_15f_the_tests_of_an_earlier_task_go_along_although_its_list_forgot_them(self) -> None:
        eng = self.together({"T1": "easy", "T2": "easy", "T3": "easy"})
        rules = dataclasses.replace(self.contract, allowed_write_paths=("app/", "tests/"), forbidden_paths=("verification_contract.json",),
                                    test_commands=(("python3", "-m", "unittest", "discover", "-s", "tests"),))
        self.assertEqual(rules.own_tests_dir, "tests/")
        text = f"# summary: made\n### FILE: {A}\n```python\nX = 1\n```\n\n### FILE: tests/test_x.py\n```python\nY = 1\n```\n"
        art = self.store.record_artifact(project_id=self.PID, task_id="T1", role="sol", model_id="m", turn_type="oneshot", response_origin="EXTERNAL_AGENT_GENERATED",
                                         source_reference="x", decision_summary="x", payload_text=text)
        waits = {"task_id": "T1", "artifact_id": art, "artifact_sha256": "s", "checks": {"passed": True, "tests": "1/1"}, "task": self.store.get_task(self.PID, "T1")}
        with mock.patch.object(joint_review, "waiting", lambda *_a: [waits]):
            (entry,) = eng._tasks_to_review_along(self.PID, {}, rules)
            self.assertEqual(list(entry["for_the_architect"]["work_report"]["files_in_full"]), [A, "tests/test_x.py"])
            self.assertEqual(eng._tasks_to_review_along(self.PID, {}, self.contract), [])  # what cannot be shown is not called reviewed

    def test_16_another_tool_gets_a_try_before_the_work_stops(self) -> None:
        self.plan(claude_code={A: ["write:a_bad"], B: ["write:b"]}, antigravity={A: ["write:a_bad", "write:a"]})
        eng = self.engine({"T1": "claude_code", "T2": "claude_code"}, levels={"T1": "easy", "T2": "easy"})
        self.grant(["claude_code", "antigravity"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual([r["agent_kind"] for r in self.runs("T1")], ["claude_code", "claude_code", "antigravity"])
        self.assertEqual(self.decisions("T1")[-1]["trigger"], "OTHER_TOOL_AFTER_FAILED_TRIES")

    def test_16b_when_no_tool_can_do_it_the_work_stops_once(self) -> None:
        self.plan(claude_code={A: ["write:a_bad"]}, antigravity={A: ["write:a_bad"]}, codex={A: ["write:a_bad"]})
        eng = self.engine({"T1": "claude_code"}, levels={"T1": "easy"})
        self.grant(["claude_code", "antigravity", "codex"])
        self.assertEqual(self.step(eng)["status"], "FAILED_ESCALATED")
        self.assertEqual(len(self.runs("T1")), 3)  # two tries and one of another tool, not one after the other without end

    def test_17_a_review_that_stays_unreadable_goes_to_the_next_model(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"}, levels={"T1": "hard"})
        self.grant(["claude_code"])
        used: List[str] = []
        ask = self.sol.invoke

        def invoke(**kw):
            resp = ask(**kw)
            if kw["turn_type"] != "sol_review":
                return resp
            used.append(kw["model"].model_id)
            return dataclasses.replace(resp, response_text="Looks fine to me!") if kw["model"].model_id == self.cfg.sol.primary.model_id else resp

        with mock.patch.object(self.sol, "invoke", invoke), mock.patch.object(eng, "_another_model", lambda _p, _r, tried: len(tried) < 2), \
                mock.patch.object(type(self.cfg.get_role("sol")), "enabled_route_chain", lambda role: [role.primary, dataclasses.replace(role.primary, model_id="second")]):
            result = self.step(eng)
        self.assertEqual((result["action"], used), ("TASK_COMPLETED", [self.cfg.sol.primary.model_id] * 2 + ["second"]), result)

    def test_18_a_correction_nobody_can_do_does_not_hold_up_a_finished_project(self) -> None:
        eng = self.together({"T1": "easy", "T2": "easy", "T3": "easy"}, [{"task_id": "T1", "what": "Zero is missing."}])
        for _ in range(3):
            self.step(eng)
        self.assertEqual(self.step(eng)["action"], "WORK_ITEM_PLANNED")
        (item,) = WorkBacklog(self.store).list(self.PID)
        for tid in item["task_ids"]:
            self.store.update_task_state(self.PID, tid, "FAILED_ESCALATED")
        eng._let_go_of_extra_work(self.PID)
        (item,) = WorkBacklog(self.store).list(self.PID)
        self.assertEqual(item["status"], "WITHDRAWN")
        self.assertEqual({self.store.get_task(self.PID, t)["status"] for t in item["task_ids"]}, {"SUPERSEDED"})
        self.assertEqual(self.store.project_completion_blockers(self.PID), [])
        self.assertIn("Zero is missing", "\n".join(closing_lines({"look": {"state": "NOT_POSSIBLE", "left": ["Zero is missing"]}})))

    def test_15e_a_task_that_failed_its_tests_first_is_reviewed_alone(self) -> None:
        eng = self.together({"T1": "easy", "T2": "easy", "T3": "easy"})
        self.plan(claude_code={A: ["write:a_bad", "write:a"], B: ["write:b"], C: ["write:c"]})
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual((len(self.review_requests()), joint_review.waiting(self.store, self.PID)), (1, []))

    def test_14b_work_that_the_architect_sends_back_gets_a_stronger_model(self) -> None:
        self.plan(claude_code={A: ["write:a", "write:a"]})
        eng = self.engine({"T1": "claude_code"}, levels={"T1": "design"})
        self.sol.refuses = 1
        self.sol.next_step = {"next_step_decision": "complete_project"}  # not listened to while the work is refused
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(self.models("T1"), ["sonnet", "opus"])

    def test_14h_a_run_that_wrote_nothing_is_repeated_with_the_same_model(self) -> None:
        self.plan(claude_code={A: ["no_change", "write:a"], B: ["no_change"]})
        eng = self.engine({"T1": "claude_code", "T2": "claude_code"}, levels={"T1": "normal", "T2": "normal"})
        self.grant(["claude_code"])
        self.assertEqual([self.step(eng)["action"] for _ in range(2)], ["TASK_COMPLETED", "TASK_ESCALATED"])
        self.assertEqual((self.models("T1"), self.models("T2")), (["sonnet", "sonnet"], ["sonnet", "sonnet", "opus"]))  # no other tool allowed
        self.assertEqual([int(self.store.get_task(self.PID, t)["correction_count"]) for t in ("T1", "T2")], [0, 1])
        self.assertNotEqual(*[r["session_id"] for r in self.runs("T1")])

    def test_14i_a_tool_that_writes_nothing_twice_gives_the_task_to_another_tool(self) -> None:
        self.plan(antigravity={A: ["no_change"]}, claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "antigravity"}, levels={"T1": "normal"})
        self.grant(["antigravity", "claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual([r["agent_kind"] for r in self.runs("T1")], ["antigravity", "antigravity", "claude_code"])
        self.assertEqual(int(self.store.get_task(self.PID, "T1")["correction_count"]), 0)  # none of these was one of its tries

    def test_14k_a_correction_never_goes_to_a_smaller_model(self) -> None:
        self.plan(claude_code={A: ["write:a_bad", "write:a"]})
        eng = self.engine({"T1": "claude_code"}, levels={"T1": "easy"}, picks={"T1": "opus"})
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(self.models("T1"), ["opus", "opus"])
        self.assertEqual([level_of_model(m, None) for m in ("gemini-4-neon-medium", "gemini-4-neon-xhigh", "opus", None)], ["normal", "hard", None, None])
        self.assertEqual([higher_level(a, b) for a, b in (("easy", "hard"), ("hard", "easy"), (None, "normal"), ("design", None))],
                         ["hard", "hard", "normal", "design"])

    def test_14j_a_coding_tool_is_told_which_files_exist(self) -> None:
        spec = ExternalAgentTaskSpec(project_id=self.PID, task_id="T1", task_revision=1, scope_hash="x", title="t", description="d",
                                     scope_paths=(A,), forbidden_paths=())
        self.assertNotIn("Files in the workspace now", format_governed_agent_prompt(spec))
        many = [f"img/{i:03}.svg" for i in range(60)]
        said = format_governed_agent_prompt(dataclasses.replace(spec, workspace_files=("src/b.py", "README.md", "src/a.py", *many), commands_off=True))
        self.assertIn("Files in the workspace now (nothing else exists):\n- (top folder): README.md\n- img/: 000.svg, ", said)
        self.assertIn("039.svg and 20 more\n- src/: a.py, b.py\n", said)
        self.assertIn("Commands are switched off here", said)
        self.assertEqual([getattr(a, "commands_off", False) for a in (AntigravityAgentAdapter, ClaudeCodeAgentAdapter, CodexAgentAdapter)], [True, True, False])

    def test_14c_an_account_without_that_model_goes_on_with_the_default(self) -> None:
        self.set_env(MOCK_CLAUDE_MISSING_MODELS="haiku,sonnet")
        self.plan(claude_code={A: ["write:a_bad", "write:a"], B: ["write:b"]})
        eng = self.engine({"T1": "claude_code", "T2": "claude_code"}, levels={"T1": "easy", "T2": "easy"})
        self.grant(["claude_code"])
        self.assertEqual([self.step(eng)["action"] for _ in range(2)], ["TASK_COMPLETED"] * 2)
        self.assertEqual((self.models("T1"), self.models("T2")), (["haiku", None, None], [None]))
        self.assertEqual(int(self.store.get_task(self.PID, "T1")["correction_count"]), 1)  # the missing model was not one of its tries

    def test_14d_without_a_level_the_smallest_model_is_never_chosen(self) -> None:
        one, many = {"task_id": "T", "scope_paths": ["a.py"]}, {"task_id": "T", "scope_paths": ["a.py", "b.py", "c.py", "d.py"]}
        self.assertEqual([work_level_of(t) for t in (one, many)], [("normal", "DECIPLAIN"), ("hard", "DECIPLAIN")])
        self.assertEqual(work_level_of({**many, "work_level": "easy"}), ("easy", "ARCHITECT"))
        self.assertEqual(work_level_of({**one, "work_level": "design"}, at_least="normal"), ("design", "ARCHITECT"))

    def test_14e_the_pages_people_see_go_to_the_design_model(self) -> None:
        big = {"task_id": "T", "scope_paths": ["a.py", "b.py", "c.py", "d.py"]}
        for title in ("Build the static site generator with home, posts, topics and RSS", "Make the landing page", "Add the UI", "Rework the CSS"):
            self.assertEqual(work_level_of({**big, "title": title}), ("design", "DECIPLAIN"), title)
            self.assertEqual(work_level_of({**big, "title": title, "work_level": "hard"}), ("design", "DECIPLAIN"), title)
            self.assertEqual(work_level_of({**big, "title": title}, at_least="hard"), ("hard", "RAISED"), title)  # after a failed check
        for title in ("Implement feed parsing, page metadata extraction, and scoring", "Build the guide", "Wire the pipeline and the review inbox"):
            self.assertEqual(work_level_of({**big, "title": title, "work_level": "hard"}), ("hard", "ARCHITECT"), title)

    def test_14f_the_architect_sees_the_tools_and_chooses_tool_and_model(self) -> None:
        self.plan(antigravity={A: ["write:a_bad", "write:a"]}, claude_code={B: ["write:b"]})
        eng = self.engine({"T1": "antigravity", "T2": "claude_code"}, picks={"T1": "gemini-4-carbon-high", "T2": "haiku"})
        self.grant(["antigravity", "claude_code"])
        self.assertEqual([self.step(eng)["action"] for _ in range(2)], ["TASK_COMPLETED"] * 2)
        seen = {t["tool"]: t for t in dict(self.sol.asked)["sol:plan"]["coding_tools"]}
        self.assertEqual((seen["claude_code"]["models"], seen["claude_code"]["usable_now"]), (["haiku", "sonnet", "opus"], True))
        self.assertIn("gemini-4-carbon-high", seen["antigravity"]["models"])
        self.assertTrue(0 < seen["antigravity"]["share_of_limit_left"]["gemini-4-carbon-high"] <= 1)
        self.assertEqual(self.models("T1")[0], "gemini-4-carbon-high")
        self.assertNotEqual(self.models("T1")[1], "gemini-4-carbon-high")  # its work failed the check, so another one corrects it
        self.assertEqual((self.models("T2"), self.decisions("T2")[-1]["basis"]), (["haiku"], "ARCHITECT_CHOICE"))

    def test_14g_a_used_up_limit_waits_and_goes_on_by_itself(self) -> None:
        self.plan(claude_code={A: ["quota"]})
        eng = self.engine({"T1": "claude_code"})
        self.grant(["claude_code"])
        first = [self.step(eng) for _ in range(3)][-1]  # T1 meets the limit, T2 has no other tool either
        self.assertEqual((first["action"], first["agent_kind"]), ("USAGE_LIMITED_PAUSED", "claude_code"))
        self.assertGreater(first["next_try_at_epoch"], self.now[0])
        self.assertNotIn("SAFE_STOP_NO_AUTHORIZED_EXTERNAL_AGENT", [a["alert_code"] for a in self.store.export_project_snapshot(self.PID)["operator_alerts"]])
        tried = len(self.runs("T1"))
        self.assertEqual(self.step(eng)["action"], "USAGE_LIMITED_PAUSED")
        self.assertEqual(len(self.runs("T1")), tried)  # not tried again before its time
        self.now[0] = first["next_try_at_epoch"] + 1
        self.plan(claude_code={A: ["write:a"]})  # the limit is there again
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(self.store.get_external_agent_availability(self.PID, "claude_code")["status"], "AVAILABLE")

    def test_14h_when_a_limit_is_looked_at_again(self) -> None:
        at = LunaSolWorkflowEngine._limit_over_at
        refused, row = 1_800_000_000.0, {"updated_at_utc": "2027-01-15T08:00:00Z"}
        self.assertEqual(at({**row, "reset_at_epoch": refused + 7200}), refused + 7200)
        self.assertEqual(at({**row, "reset_at_epoch": None}), refused + 3600)  # the tool named no time
        self.assertEqual(at({**row, "reset_at_epoch": refused - 50}), refused + 300)  # a time that was over already

    def test_14i_when_every_tool_is_at_its_limit_the_first_new_one_goes_on(self) -> None:
        now = 1_800_000_000.0
        rows = [{"agent_kind": k, "status": "USAGE_LIMITED", "reset_at_epoch": now + days * 86400, "updated_at_utc": "2027-01-15T08:00:00Z"}
                for k, days in (("claude_code", 5), ("antigravity", 2), ("codex", 6))]
        store = SimpleNamespace(list_tasks=lambda pid: [{"status": "USAGE_LIMITED_PAUSED"}], list_external_agent_availability=lambda pid: rows)
        eng = SimpleNamespace(auto_probe_agent_after_reset_window=True, external_agent_controller=object(), store=store,
                              _limit_over_at=LunaSolWorkflowEngine._limit_over_at,
                              _authorized_execution_agents_for_planning=lambda pid: ["claude_code", "antigravity", "codex"])
        self.assertEqual(LunaSolWorkflowEngine.next_try_after_limit(eng, "p"), (now + 2 * 86400, "antigravity"))

    def test_15_the_review_also_decides_what_comes_next(self) -> None:
        self.plan(claude_code={A: ["write:a"], B: ["write:b"]})
        eng = self.engine({"T1": "claude_code", "T2": "claude_code"})
        self.sol.next_step = {"next_step_decision": "continue_next_task", "recommended_next_task_id": "T2", "summary": "One done.",
                              "task_levels": {"T2": {"level": "easy", "reason": "One small file."}, "T9": {"level": "easy"}, "T3": {"level": "huge"}}}
        self.grant(["claude_code"])
        res = self.step(eng)
        self.assertEqual(res["action"], "TASK_COMPLETED")
        self.assertEqual([c for c in self.sol.calls if c != "sol:plan"], ["luna:luna_relay", "sol:sol_review"])  # not asked twice
        self.assertEqual((res["post_execution_eval"]["next_step_decision"], res["post_execution_eval"]["summary"]), ("continue_next_task", "One done."))
        self.assertEqual(self.store.list_pending_evaluations(self.PID), [])
        after = dict(self.sol.asked)["sol:sol_review"]["after_approval"]["remaining_tasks"]
        self.assertEqual([(t["task_id"], t["work_level"]) for t in after], [("T2", None), ("T3", None)])
        t2, t3 = (self.store.get_task(self.PID, t) for t in ("T2", "T3"))
        self.assertEqual((t2["work_level"], t2["work_level_reason"], t3["work_level"]), ("easy", "One small file.", None))
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(self.models("T2"), ["haiku"])

    def test_15b_after_a_stop_the_saved_answer_is_used(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.next_step = {"next_step_decision": "continue_next_task", "summary": "One done."}
        self.grant(["claude_code"])

        def power_cut(**_kw: Any) -> Any:
            raise KeyboardInterrupt

        real, eng._run_sol_post_execution_evaluation = eng._run_sol_post_execution_evaluation, power_cut
        with self.assertRaises(KeyboardInterrupt):
            self.step(eng)
        eng._run_sol_post_execution_evaluation = real
        res = self.step(eng)
        self.assertEqual((res["action"], res["reused_saved_answer"]), ("TASK_EVALUATED", True))
        self.assertNotIn("sol:post_execution_eval", self.sol.calls)

    def test_15c_an_unusable_next_step_is_asked_for_separately(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.next_step = {"next_step_decision": "go wild"}
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(self.sol.calls[-1], "sol:post_execution_eval")

    def reviews(self) -> int:
        return self.sol.calls.count("sol:sol_review")

    def gave_up_because(self) -> Dict[str, str]:
        return why_it_gave_up(self.store, self.PID, self.store.list_tasks(self.PID))

    def test_16_a_missing_last_brace_does_not_spoil_an_approval(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.next_step = {"next_step_decision": "continue_next_task", "task_levels": {"T2": {"level": "easy", "reason": "Small."}}}
        self.sol.spoil = [lambda t: t[:-1]]
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual((self.reviews(), len(self.runs("T1"))), (1, 1))
        self.assertEqual(self.store.get_task(self.PID, "T2")["work_level"], "easy")

    def test_16b_half_an_answer_never_approves(self) -> None:
        whole = {"approved": True, "summary": "ok", "blockers": [], "next_action": "promote", "reviewed_agent_kind": "claude_code", "next_step": {"a": {}}}
        self.assertTrue(review_answer(json.dumps(whole)[:-1])["approved"])
        for bad in ('{"approved": true, "summary": "ok", "blockers": [', '{"approved": true, "summary": "ok", "next_step": {"a": {}}',
                    '{"approved": true, "next_step": {"a": 1}, "blockers": []', '{"approved": true, "x": {"blockers": ["bad"], "next_action": "correct"}',
                    json.dumps(whole)[:-2], "Looks good to me!", ""):
            with self.assertRaises(ValueError, msg=bad):
                review_answer(bad)

    def test_16c_an_unreadable_answer_is_asked_for_again_and_the_work_is_not_done_again(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.spoil = [lambda t: t[:40]]
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual((self.reviews(), len(self.runs("T1"))), (2, 1))
        self.assertEqual(int(self.store.get_task(self.PID, "T1")["correction_count"]), 0)
        self.assertIn("last_answer_was_unusable", [p for c, p in self.sol.asked if c == "sol:sol_review"][-1])

    def test_16d_two_unreadable_answers_stop_and_continue_uses_the_finished_files(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.spoil = [lambda t: t[:40], lambda t: "Looks good to me!"]
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_ESCALATED")
        self.assertEqual((self.reviews(), len(self.runs("T1")), self.gave_up_because()), (2, 1, {"reason": "ANSWER_UNREADABLE"}))
        self.assertNotEqual((self.ws / A).read_text(), GOOD["a"])  # nothing was accepted without an answer
        self.assertEqual(self.store.retry_failed_tasks(self.PID), ["T1"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual((self.reviews(), len(self.runs("T1"))), (3, 1))
        self.assertEqual((self.ws / A).read_text(), GOOD["a"])

    def asks_owner(self, question: str, *choices: str) -> Any:
        return lambda t: json.dumps({"approved": False, "summary": "?", "blockers": ["unclear"], "next_action": "escalate_owner",
                                     "owner_question": question, "owner_choices": list(choices), "reviewed_agent_kind": "claude_code"})

    def test_17_a_question_the_architect_can_answer_never_reaches_the_owner(self) -> None:
        """27 Dec 2026, the shirt blog: 128 of 128 tests had passed, and the owner was asked whether to run the tests."""
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.spoil = [self.asks_owner("The tests were not executed. Would you like me to run the tests now?")]
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual((self.reviews(), len(self.runs("T1"))), (2, 1))
        first, second = [p for c, p in self.sol.asked if c == "sol:sol_review"]
        self.assertRegex(first["work_report"]["tests"], r"ran all tests itself .*: (\d+)/\1 passed, and the work passed")
        self.assertNotIn("decide_yourself", first)
        self.assertIn("decide it yourself", second["decide_yourself"])
        self.assertEqual(self.store.export_project_snapshot(self.PID)["human_decisions"], [])
        for role, turn, payload in (("sol", "sol_review", first), ("luna", "luna_relay", dict(self.sol.asked)["luna:luna_relay"])):
            self.assertIn("which Deciplain ran itself", build_workflow_prompts(role=role, turn_type=turn, task_id="T1", prompt_payload=payload)[0])

    def test_17b_a_real_question_has_choices_and_the_answer_goes_on_from_the_finished_work(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.spoil = [self.asks_owner("Which shop gets the money?", "Shop A", "Shop B")] * 2
        self.grant(["claude_code"])
        res = self.step(eng)
        self.assertEqual((res["action"], self.reviews()), ("WAITING_FOR_HUMAN", 2))
        self.assertEqual(res["decision"]["question_context"]["options"], ["Shop A", "Shop B"])
        eng.answer_task_clarification(project_id=self.PID, decision_id=res["decision"]["decision_id"], answer_text="Shop A", actor_id="owner_test")
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual((self.reviews(), len(self.runs("T1"))), (3, 1))  # nothing is written a second time
        self.assertIn("Shop A", json.dumps([p for c, p in self.sol.asked if c == "sol:sol_review"][-1]["human_decision"]))

    def test_16e_continue_after_a_refusal_goes_on_from_the_files(self) -> None:
        self.plan(claude_code={A: ["write:a", "write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.refuses = 2
        self.grant(["claude_code"])
        self.assertEqual(self.step(eng)["action"], "TASK_ESCALATED")
        self.assertEqual((len(self.runs("T1")), self.gave_up_because()), (2, {"reason": "REFUSED", "reason_text": "not yet"}))
        self.assertEqual(self.store.retry_failed_tasks(self.PID), ["T1"])
        self.assertEqual(self.step(eng)["action"], "TASK_COMPLETED")
        self.assertEqual(len(self.runs("T1")), 2)

    def test_16g_an_approval_from_before_a_stop_is_used(self) -> None:
        self.plan(claude_code={A: ["write:a"]})
        eng = self.engine({"T1": "claude_code"})
        self.sol.next_step = {"next_step_decision": "continue_next_task", "summary": "One done."}
        self.grant(["claude_code"])

        def power_cut(_info: Any) -> None:
            raise KeyboardInterrupt

        eng.after_verification_before_promotion_hook = power_cut
        with self.assertRaises(KeyboardInterrupt):
            self.step(eng)
        eng.after_verification_before_promotion_hook = None
        self.assertNotEqual((self.ws / A).read_text(), GOOD["a"])
        self.store.update_task_state(self.PID, "T1", "FAILED_ESCALATED")
        self.store.retry_failed_tasks(self.PID)
        res = self.step(eng)
        self.assertEqual((res["action"], res["post_execution_eval"]["summary"]), ("TASK_COMPLETED", "One done."))
        self.assertEqual((self.reviews(), len(self.runs("T1"))), (1, 1))
        self.assertEqual((self.ws / A).read_text(), GOOD["a"])

    def test_16f_the_guard_against_sending_twice_lets_a_new_review_through(self) -> None:
        key = lambda: self.store.planning_step_key(self.PID, turn_type="sol_review", task_id="T1", reviewed_artifact_id=art)  # noqa: E731
        art = self.store.record_artifact(project_id=self.PID, task_id=None, role="sol", model_id="m", turn_type="oneshot",
                                         response_origin="SIMULATED_OFFLINE_FIXTURE", source_reference="x", decision_summary="x", payload_text="work")
        self.assertEqual(key(), "")
        self.store.record_artifact(project_id=self.PID, task_id=None, role="sol", model_id="m", turn_type="sol_review",
                                   response_origin="SIMULATED_OFFLINE_FIXTURE", source_reference="x", decision_summary="x", payload_text="{",
                                   reviewed_artifact_id=art, reviewed_artifact_sha256=hashlib.sha256(b"work").hexdigest())
        self.assertEqual(key(), ":n1")
        self.assertEqual(self.store.last_review_of(self.PID, art)["verdict"], "UNUSABLE")

    def test_13_handoff_target_that_changes_nothing_never_completes_and_never_crashes(self) -> None:
        self.plan(antigravity={A: ["quota"]}, codex={A: ["no_change"]})
        eng = self.engine({"T1": "antigravity"})
        self.grant(["antigravity", "codex"])
        res = self.step(eng)
        self.assertEqual(res["action"], "TASK_ESCALATED", res)
        self.assertEqual(self.store.get_task(self.PID, "T1")["status"], "FAILED_ESCALATED")
        hoffs = self.store.list_external_agent_handoffs(self.PID, task_id="T1")
        self.assertEqual([h["status"] for h in hoffs], ["PENDING"])  # preserved for the owner, not marked consumed
        self.assertTrue(all(d["outcome"] != "VERIFIED_PASSED" for d in self.decisions("T1")))
        self.assertEqual((self.ws / A).read_text(), "def add_positive(a: int, b: int) -> int:\n    return 0  # BUG\n")

    def test_12_execution_origin_is_installed_cli_only_for_the_real_path(self) -> None:
        self.assertEqual(external_agent_execution_origin("antigravity", str(self.bins["antigravity"])), "SUBSTITUTE_EXECUTABLE")
        import shutil as _sh
        real = _sh.which("agy")
        if real:
            self.assertEqual(external_agent_execution_origin("antigravity", real), "INSTALLED_CLI")


FIX = Path(__file__).resolve().parent / "fixtures"


class ModelRoutingTests(unittest.TestCase):
    """Model-level choice from the account's real model list and quota (captured from agy 1.5.32 with zero-inference commands)."""

    def setUp(self) -> None:
        from integration.antigravity_adapter import map_models_to_quota, parse_agy_models_output, parse_agy_usage_json
        self.models = parse_agy_models_output((FIX / "agy_models_1_5_32.txt").read_text())
        self.usage = parse_agy_usage_json((FIX / "agy_usage_1_5_32.json").read_text())
        self.quota = map_models_to_quota(self.models, self.usage)

    def agy(self, quota=None, **kw: Any) -> ExecutorFacts:
        return _facts("antigravity", models=tuple(m["model_id"] for m in self.models), models_verified_for_account=True,
                      model_quota=self.quota if quota is None else quota, **kw)

    def task(self, complexity: str) -> Dict[str, Any]:
        desc = {"low": "x", "medium": "y" * 900, "high": "z" * 2500}[complexity]
        return {"task_id": "T", "scope_paths": ["pkg/a.py"], "description": desc, "recommended_execution_agent": "antigravity"}

    def test_real_usage_output_maps_every_listed_model_to_its_quota_group(self) -> None:
        self.assertEqual(len(self.models), 20)
        self.assertEqual({g["name"] for g in self.usage["groups"]}, {"Gemini Models", "Claude and GPT models"})
        self.assertEqual(len(self.quota), 20)
        self.assertEqual(self.quota["claude-opus-5-5-high"]["group"], "Claude and GPT models")
        self.assertEqual(self.quota["gemini-pro-orchestrator-neon"]["group"], "Gemini Models")
        g = next(g for g in self.usage["groups"] if g["name"] == "Gemini Models")
        self.assertEqual(g["limiting_window"], "weekly")  # the smaller of the 5-hour and weekly windows counts

    def test_provisional_model_follows_quota_published_positioning_and_complexity(self) -> None:
        got = {c: route_task(task=self.task(c), executors=[self.agy()]) for c in ("low", "medium", "high")}
        self.assertEqual({c: d["chosen_model_id"] for c, d in got.items()},
                         {"low": "claude-sonnet-5-5-medium", "medium": "claude-sonnet-5-5-high", "high": "claude-opus-5-5-high"})
        for d in got.values():
            self.assertEqual((d["model_basis"], d["provisional"]), ("PROVISIONAL_RULE", True))
            self.assertIn("quota group has the most left", d["explanation"])
        # With the Claude group used up, the Gemini group wins and its documented default family is used.
        tight = {k: dict(v, remaining_fraction=0.0) if v["group"] == "Claude and GPT models" else dict(v, remaining_fraction=0.6)
                 for k, v in self.quota.items()}
        d = route_task(task=self.task("high"), executors=[self.agy(quota=tight)])
        self.assertEqual(d["chosen_model_id"], "gemini-4-neon-xhigh")
        self.assertIn("documented default family", d["explanation"])
        self.assertIn("claude-opus-5-5-high", d["candidates"][0]["models_excluded_for_quota"])

    def test_no_reserve_by_default_used_up_quota_and_an_owner_reserve_exclude(self) -> None:
        low = {k: dict(v, remaining_fraction=0.02) for k, v in self.quota.items()}
        d = route_task(task=self.task("low"), executors=[self.agy(quota=low), _facts("codex")])
        self.assertEqual(d["chosen_agent_kind"], "antigravity")  # 2% left is still usable: no reserve unless the owner sets one
        self.assertEqual(d["quota_reserve"], 0.0)
        empty = {k: dict(v, remaining_fraction=0.0) for k, v in self.quota.items()}
        d = route_task(task=self.task("low"), executors=[self.agy(quota=empty), _facts("codex")])
        self.assertEqual(d["chosen_agent_kind"], "codex")
        self.assertIn("QUOTA_EXHAUSTED", d["explanation"])
        d = route_task(task=self.task("low"), executors=[self.agy(quota=empty), _facts("codex")], pinned_models={"antigravity": "gemini-4-neon-high"})
        self.assertIn("PINNED_MODEL_QUOTA_EXHAUSTED:gemini-4-neon-high", d["explanation"])
        d = route_task(task=self.task("low"), executors=[self.agy(quota=low), _facts("codex")], quota_reserve=0.05)  # the owner's own reserve
        self.assertEqual(d["chosen_agent_kind"], "codex")
        self.assertIn("QUOTA_BELOW_OWNER_RESERVE", d["explanation"])

    def test_orchestrator_models_are_never_a_provisional_choice(self) -> None:
        only = {"gemini-pro-orchestrator-neon": self.quota["gemini-pro-orchestrator-neon"], "gemini-4-hydrogen-high": self.quota["gemini-4-hydrogen-high"]}
        fx = _facts("antigravity", models=tuple(only), models_verified_for_account=True, model_quota=only)
        self.assertEqual(route_task(task=self.task("high"), executors=[fx])["chosen_model_id"], "gemini-4-hydrogen-high")

    def test_benchmark_ranks_only_with_enough_runs_and_failures_demote(self) -> None:
        from integration.executor_routing import BenchmarkRecord
        few = [BenchmarkRecord("claude-sonnet-5-5", 2, 2, "h", "s")]
        d = route_task(task=self.task("high"), executors=[self.agy()], benchmark=few)
        self.assertEqual(d["chosen_model_id"], "claude-opus-5-5-high")  # 2 runs rank nothing
        good = [BenchmarkRecord("claude-sonnet-5-5", 4, 4, "h", "s")]
        d = route_task(task=self.task("high"), executors=[self.agy()], benchmark=good)
        self.assertEqual((d["chosen_model_id"], d["model_basis"]), ("claude-sonnet-5-5-high", "BENCHMARK_PROVISIONAL"))
        bad = [BenchmarkRecord("claude-opus-5-5", 3, 0, "h", "s")]
        d = route_task(task=self.task("high"), executors=[self.agy()], benchmark=bad)
        self.assertEqual(d["chosen_model_id"], "claude-sonnet-5-5-high")  # a family that failed every run is avoided

    @unittest.skipUnless(ARCHIVE_PRESENT, ARCHIVE_ABSENT_REASON)
    def test_frozen_benchmark_is_read_and_labelled_with_its_harness(self) -> None:
        from integration.executor_routing import load_benchmark_evidence
        recs = {b.model_family: b for b in load_benchmark_evidence(Path(__file__).resolve().parent.parent)}
        self.assertEqual((recs["gemini-4-carbon"].evaluable_runs, recs["gemini-4-carbon"].passed_runs), (1, 0))
        self.assertIn("FloodGate one-shot", recs["gemini-4-carbon"].harness)
        fx = self.agy(quota={k: dict(v, remaining_fraction=1.0) for k, v in self.quota.items()}, )
        d = route_task(task=self.task("medium"), executors=[_facts("antigravity", models=("gemini-4-carbon-high",), models_verified_for_account=True)],
                       benchmark=list(recs.values()))
        self.assertIn("too few to rank", d["explanation"])
        del fx

    def test_only_installed_cli_runs_are_evidence(self) -> None:
        from integration.executor_routing import evidence_from_store_rows
        decs = [{"decision_id": f"d{i}", "chosen_agent_kind": "codex", "chosen_model_id": None, "category": "python_code",
                 "outcome": "VERIFIED_PASSED", "run_id": f"r{i}"} for i in range(4)]
        decs.append({"decision_id": "d9", "chosen_agent_kind": "codex", "category": "python_code", "outcome": "RUN_CRASHED", "run_id": "r9"})
        runs = [{"run_id": "r0", "execution_origin": "INSTALLED_CLI", "started_at_utc": "2026-12-16T10:00:00Z", "finished_at_utc": "2026-12-16T10:02:00Z"},
                {"run_id": "r1", "execution_origin": "SUBSTITUTE_EXECUTABLE"}, {"run_id": "r2", "execution_origin": None},
                {"run_id": "r9", "execution_origin": "INSTALLED_CLI"}]
        ev = evidence_from_store_rows(decs, runs)
        self.assertEqual([(e.source, e.passed, e.run_completed) for e in ev], [("routing_decision:d0", True, True), ("routing_decision:d9", False, False)])
        self.assertEqual(ev[0].duration_s, 120.0)


@runs_coding_agents
class AntigravitySandboxKeyringTests(unittest.TestCase):
    def test_sandbox_names_a_missing_bus_and_mounts_no_bus_or_runtime_dir(self) -> None:
        from integration.external_agent_controller import build_bwrap_isolated_argv
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            for d in ("ws", "out", "home"):
                (t / d).mkdir()
            argv = build_bwrap_isolated_argv(inner_argv=["agy", "login", "--status"], agent_kind="antigravity", staging_dir=t / "ws",
                                             output_dir=t / "out", isolated_agent_home=t / "home", binary_path=Path(sys.executable))
        i = argv.index("DBUS_SESSION_BUS_ADDRESS")
        self.assertEqual((argv[i - 1], argv[i + 1]), ("--setenv", "unix:path=/nonexistent"))
        self.assertIn("--clearenv", argv)
        mounted = [argv[k + 1] for k, a in enumerate(argv) if a in ("--bind", "--ro-bind", "--dev-bind")]
        self.assertFalse([m for m in mounted if m.startswith(("/run", "/var/run", "/nonexistent")) or m.endswith("bus")], mounted)
        self.assertNotIn("XDG_RUNTIME_DIR", argv)
        for kind in ("codex", "claude_code"):   # unchanged for the other executors
            with tempfile.TemporaryDirectory() as td:
                t = Path(td)
                for d in ("ws", "out", "home"):
                    (t / d).mkdir()
                other = build_bwrap_isolated_argv(inner_argv=["x"], agent_kind=kind, staging_dir=t / "ws", output_dir=t / "out",
                                                  isolated_agent_home=t / "home", binary_path=Path(sys.executable))
            self.assertNotIn("DBUS_SESSION_BUS_ADDRESS", other)


@unittest.skipUnless(os.path.exists(os.path.expanduser("~/.local/bin/agy")) or os.environ.get("DECIPLAIN_REAL_AGY"), "real agy not installed")
class RealAgySandboxPlumbingTests(unittest.TestCase):
    """The REAL installed agy inside the REAL sandbox with an empty Deciplain profile: zero-inference status commands only.
    Proves the sandbox hides the desktop keyring (the owner's own sign-in is not visible) and that the check fails closed."""

    def test_unsigned_profile_is_reported_not_signed_in_inside_the_sandbox(self) -> None:
        real = os.environ.get("DECIPLAIN_REAL_AGY") or os.path.realpath(os.path.expanduser("~/.local/bin/agy"))
        with tempfile.TemporaryDirectory() as td:
            store = ProjectStateStore(Path(td) / "wf.db")
            ctl = ExternalAgentController(store=store, adapters={"antigravity": AntigravityAgentAdapter(executable=real)},
                                          antigravity_profile_home=Path(td) / "profile")
            with self.assertRaises(LiveAuthorizationError) as cm:
                ctl.verify_subscription_auth_in_sandbox("antigravity")
            self.assertIn("not signed in", str(cm.exception))
            r = ctl.run_zero_inference_probe("antigravity", ["login", "--status"])
            self.assertEqual(r.returncode, 1)
            self.assertTrue((Path(td) / "profile" / ".gemini" / "antigravity-cli" / "settings.json").exists())
            self.assertFalse(ctl.list_models_for_routing("antigravity").get("quota"))


if __name__ == "__main__":
    unittest.main()
