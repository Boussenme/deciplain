"""One chat message is enough: the owner says what they want, and the work runs until it is finished.

The Guide passes a request for work on, the Architect designs it, and the work starts by itself. Three things have to agree
before anything starts, so that no model can start work on its own:
  1. the owner's own message asks for work (`find_work_request`, fixed rules, no model),
  2. the Architect's answer says where it belongs (a hidden first line, `DECISION_*`),
  3. the project may be changed (backend/chat_build_start.py).
What may be changed stays in the workspace's verification contract, and what may run in the owner-signed project policy.

This module holds the rules without side effects, and the record of what a chat started and how far it is ("build run"). The
record lives in the metadata of the Architect's message, so it survives a restart of the app.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from integration.conversation_context import detect_explicit_owner_rejection, is_ordinary_greeting_or_smalltalk
from integration.project_store import ProjectStateStore, utc_now_iso
from integration.role_names import ARCHITECT, GUIDE
from integration.work_backlog import MAX_OBJECTIVE_CHARS, WorkBacklog

# ---------------------------------------------------------------- the owner's message

_FILLER_RE = re.compile(
    r"(?i)^(?:(?:hi+|hey+|hello+|ok(?:ay)?|yes|yeah|yep|sure|so|now|then|and|also|but|first|next|please|pls|plz|just|well|great|good|cool|"
    r"guide|architect|luna|sol|let'?s|let\s+us|go\s+ahead\s+and|try\s+to)\b[\s,:!.-]*)+"
)
_VERB = (
    r"(?:build|make|create|develop|code|implement|write|add|change|fix|repair|improve|update|remove|delete|replace|redesign|refactor|"
    r"rewrite|convert|design|set\s+up|setup|finish|complete|generate|program|translate|rename|turn|move|optimi[sz]e|automate|migrate|integrate|upgrade)"
)
_THING = (
    r"(?:web\s*sites?|web\s*pages?|web\s*apps?|sites?|pages?|apps?|applications?|games?|tools?|programs?|scripts?|bots?|dashboards?|apis?|stores?|"
    r"shops?|trackers?|calculators?|features?|buttons?|menus?|forms?|tests?|servers?|librar(?:y|ies)|modules?|cli|landing|portfolio|blog)"
)
_REQUEST_RES: Tuple[re.Pattern[str], ...] = (
    re.compile(rf"(?i)^{_VERB}\s+\S+"),
    re.compile(rf"(?i)\b(?:can|could|would|will)\s+(?:yo)?u\s+(?:please\s+|also\s+|just\s+|now\s+|help\s+me\s+(?:to\s+)?)*{_VERB}\b"),
    re.compile(rf"(?i)\b(?:i|we)(?:'d|\s+would)?\s+(?:want|need|like|wanna|love)\s+(?:(?:yo)?u\s+)?(?:to\s+)?(?:please\s+|also\s+|just\s+)*{_VERB}\b"),
    re.compile(rf"(?i)\b(?:i|we)(?:'d|\s+would)?\s+(?:want|need|like|wanna\s+have|want\s+to\s+have)\s+(?:a|an|some|my|our|one|the)\s+(?:[\w'’&-]+\s+){{0,6}}?{_THING}\b"),
    re.compile(rf"(?i)^(?:please\s+)?help\s+me\s+(?:to\s+)?{_VERB}\b"),
)
# "make a plan", "write a summary", "make sure": words are wanted, not work.
_WORDS_ONLY_RE = re.compile(
    r"(?i)\b(?:make|create|write|design|generate|develop|finish|complete|change|update|improve|rewrite|translate)\s+(?:me\s+|us\s+)?(?:(?:a|an|the|some|your|this|that|my|our)\s+)?(?:[\w-]+\s+){0,3}?"
    r"(?:plan|proposal|summary|overview|explanation|review|comparison|recommendation|suggestions?|estimate|sense|sure|decision|list\s+of|roadmap|report\s+about)\b"
    rf"(?!\s+{_THING})"
)
_QUESTION_RE = re.compile(
    r"(?i)^(?:how|what|why|when|where|which|who|whose|is|are|was|were|does|do\s+(?:you|we|i)|did|has|have\s+(?:you|we)|should|"
    r"explain|describe|tell\s+me|show\s+me|summari[sz]e|compare|recap|can\s+(?:i|we|it|this)|could\s+(?:i|we|it|this))\b"
)
_NOT_NOW_RE = re.compile(
    rf"(?i)\b(?:don'?t|do\s+not|never|not|without|before\s+(?:you|we)|instead\s+of)\s+(?:\w+\s+){{0,3}}?(?:{_VERB}|building|making|changing|coding|start|do|touch)\b"
    r"|\b(?:only|just)\s+(?:a\s+|the\s+|give\s+me\s+(?:a\s+|the\s+)?)?(?:plan|explain|answer|discuss|talk|ideas?)\b|\bplan\s+only\b|\b(?:it|this|that)\s+(?:later|tomorrow)\b|\byour\s+own\s+analysis\b|\bnot\s+(?:now|yet)\b"
)
# A clear "go": on its own it means "do what we talked about".
_GO_RE = re.compile(
    r"(?i)\b(?:do\s+(?:it|this|that)|build\s+(?:it|this|that)|make\s+(?:it|this|that)|start\s+(?:it|now|building|the\s+work)|go\s+ahead|get\s+started|"
    r"proceed|let'?s\s+(?:go|do\s+it)|try\s+(?:it\s+)?again|retry)\b"
    rf"|\b{_VERB}\s+(?:it|that|everything|all)\b(?=\s*(?:$|[.,!?;]|and\b|please\b|now\b|for\s+me\b))"
)
_YES_RE = re.compile(r"(?i)^\s*(?:yes|yeah|yep|yup|ok(?:ay)?|sure|go|start|perfect|agreed|i\s+agree|sounds\s+good|continue)(?:\s+(?:please|pls|thanks?))?\s*[!.]*\s*$")
# The owner leaves the choice to the Architect: a yes to a request they made before.
_YOU_CHOOSE_RE = re.compile(
    r"(?i)\b(?:you\s+(?:can\s+|should\s+|must\s+)?(?:decide|choose|pick)|up\s+to\s+you|surprise\s+me|your\s+choice|(?:decide|choose|pick)\s+for\s+me|"
    r"you\s+(?:must\s+|should\s+)?know\s+what\s+i\s+want|whatever\s+(?:you\s+think\s+)?is\s+best|(?:use|take|choose)\s+the\s+best)\b"
)
_GO_MAX_WORDS = 14
_LONG_GO_MAX_WORDS = 80  # "just do it, I don't know the details, ...": a message that begins with a go may explain more
_MAX_REQUEST_CHARS = 4_000
_MAX_OWNER_MESSAGES = 6


def _without_quotes(text: str) -> str:
    text = re.sub(r"```.*?(?:```|$)|~~~.*?(?:~~~|$)", " ", text, flags=re.DOTALL)
    return re.sub(r"(?m)^\s*>.*$", " ", text)


def asks_for_work(text: str) -> bool:
    """The message itself asks for something to be made or changed. Fixed rules: a question or a wish for words is not work."""
    clean = _without_quotes(text or "").strip()
    if not clean or detect_explicit_owner_rejection(clean)["detected"] or _NOT_NOW_RE.search(clean):
        return False
    sentences = re.split(r"[.!?;\n]+", clean)
    for clause in [*sentences, *(c for s in sentences for c in re.split(r",+|\s+(?:and|then)\s+", s))]:
        clause = _FILLER_RE.sub("", clause.strip()).strip()
        if not clause or _QUESTION_RE.match(clause) or _WORDS_ONLY_RE.search(clause):
            continue
        if any(p.search(clause) for p in _REQUEST_RES):
            return True
    return False


def _says_go(text: str) -> bool:
    clean = _without_quotes(text or "").strip()
    go = _GO_RE.search(clean)
    # "Can you build me a website? Make it look good": the request came first, so "make it" belongs to it.
    first = bool(_GO_RE.match(_FILLER_RE.sub("", clean)))
    return bool(
        go and not asks_for_work(clean[: go.start()]) and len(clean.split()) <= (_LONG_GO_MAX_WORDS if first else _GO_MAX_WORDS) and not _NOT_NOW_RE.search(clean)
        and not _QUESTION_RE.match(_FILLER_RE.sub("", clean)) and not detect_explicit_owner_rejection(clean)["detected"]
    )


def _leaves_the_choice(text: str) -> bool:
    clean = _without_quotes(text or "").strip()
    return bool(
        _YOU_CHOOSE_RE.search(clean) and len(clean.split()) <= _LONG_GO_MAX_WORDS and not _NOT_NOW_RE.search(clean)
        and not _QUESTION_RE.match(_FILLER_RE.sub("", clean)) and not detect_explicit_owner_rejection(clean)["detected"]
    )


def find_work_request(
    text: str, earlier: Sequence[Dict[str, Any]] = (), *, work_is_running: bool = False
) -> Optional[Dict[str, str]]:
    """What the owner asked to be built, in their own words, or None. `earlier`: this chat's messages before this one.

    kind "request": the message asks for work. "go": it says yes to earlier words. "reply": it answers the Architect's question."""
    text = (text or "").strip()
    earlier = [m for m in earlier if not (m.get("metadata") or {}).get("superseded")]
    if _says_go(text):
        kind = "go"
    elif asks_for_work(text):
        return {"kind": "request", "text": text[:_MAX_REQUEST_CHARS]}
    elif _YES_RE.match(text) or _leaves_the_choice(text):
        kind = "yes"
    else:
        last = next((m for m in reversed(earlier) if m.get("sender_role") != "owner"), None)
        meta = (last or {}).get("metadata") or {}
        asked = "work_request" in meta and (meta.get("architect_decision") or {}).get("kind") == DECISION_ANSWER
        clean = _without_quotes(text).strip()
        if not asked or not clean or clean.endswith("?") or _QUESTION_RE.match(clean) or _NOT_NOW_RE.search(clean) \
                or detect_explicit_owner_rejection(clean)["detected"] or is_ordinary_greeting_or_smalltalk(clean) and len(clean) < 3:
            return None
        kind = "reply"
    if work_is_running and kind != "reply":
        return None  # "ok" or "do it" while the work runs: it is being done already
    words: List[str] = []
    found, newest = False, 0
    for m in reversed(earlier):
        if m.get("sender_role") != "owner":
            if kind == "yes" and RUN_KEY in (m.get("metadata") or {}):
                break  # what was asked before this was started already; a bare "ok" is only a word of thanks
            continue
        said = str(m.get("content_text") or "").strip()
        if not said or _YES_RE.match(said) or is_ordinary_greeting_or_smalltalk(said):
            continue
        if _says_go(said) or _leaves_the_choice(said) and not asks_for_work(said):
            if len(said.split()) > 4 and len(words) < _MAX_OWNER_MESSAGES:
                words.append(said)  # it may say more than "go", but the request itself came before it
            continue
        words.append(said)
        newest = newest or len(words)
        found = asks_for_work(said)
        if found or len(words) >= _MAX_OWNER_MESSAGES:
            break
    if not newest or (kind == "yes" and not found):
        return None
    if not found and kind == "go":
        words = words[:newest]  # no request to go back to: the last thing they talked about
    words.reverse()
    if kind == "reply" or not _GO_RE.fullmatch(text.strip(" .!")):
        words.append(text)
    return {"kind": "go" if kind == "yes" else kind, "text": "\n".join(words)[-_MAX_REQUEST_CHARS:]}


# ---------------------------------------------------------------- hidden marks in the models' answers

HANDOVER_MARK = "[[ESCALATE_TO_SOL:"
DECISION_HERE = "here"
DECISION_NEW = "new"
DECISION_ANSWER = "answer"
_DECISION_MARKS = {"[[BUILD_HERE": DECISION_HERE, "[[BUILD_NEW": DECISION_NEW, "[[ANSWER": DECISION_ANSWER}
_MARKS = (HANDOVER_MARK, *_DECISION_MARKS)
_WRAP = r"[ \t]*[*_`]{0,3}"
_HANDOVER_RE = re.compile(r"\[\[\s*ESCALATE_TO_SOL\s*:\s*(.*?)\s*(?:\]\]|\Z)", re.DOTALL)
_DECISION_RE = re.compile(rf"{_WRAP}\[\[\s*(BUILD_HERE|BUILD_NEW|ANSWER)\s*:?\s*([^\]\n]*)\]\]{_WRAP}[ \t]*\n?")
_MAX_HELD_CHARS = 400


def handover_brief(text: str) -> Optional[str]:
    """The Guide's note for the Architect, wherever it stands in the answer. None: the Guide answered itself."""
    m = _HANDOVER_RE.search(text or "")
    return None if m is None else m.group(1).strip()


def split_decision(text: str) -> Tuple[str, Optional[Dict[str, str]]]:
    """The Architect's answer without its hidden mark, and what the mark said. The first mark counts."""
    m = _DECISION_RE.search(text or "")
    if m is None:
        return text, None
    title = re.sub(r"\s+", " ", m.group(2)).strip(" .:\"'<>")[:60]
    return _DECISION_RE.sub("", text).strip(), {"kind": _DECISION_MARKS["[[" + m.group(1)], "title": title}


class MarkFilter:
    """Lets a streamed answer through without its hidden marks. Only text that may still become a mark is held back."""

    def __init__(self) -> None:
        self._held = ""
        self._after_mark = False
        self.handed_over = False

    def feed(self, delta: str) -> str:
        if self.handed_over:
            return ""
        self._held += delta
        if self._after_mark:  # the line break that ended the mark's line
            self._held = self._held.lstrip("\r\n")
            self._after_mark = not self._held
        out: List[str] = []
        while self._held:
            i = self._held.find("[")
            if i < 0:
                out.append(self._held)
                self._held = ""
                break
            out.append(self._held[:i])
            self._held = rest = self._held[i:]
            if rest.startswith(HANDOVER_MARK):
                self.handed_over = True
                self._held = ""
                break
            mark = next((m for m in _MARKS if m.startswith(rest) or rest.startswith(m)), None)
            if mark is None or len(rest) > _MAX_HELD_CHARS:
                out.append(rest[0])
                self._held = rest[1:]
                continue
            end = rest.find("]]")
            if end < 0:
                break  # it may still become a mark
            self._held = rest[end + 2:].lstrip("\r\n")
            self._after_mark = not self._held
        return "".join(out)


# ---------------------------------------------------------------- what the models are told

GUIDE_WORK_NOTE = (
    f" WHEN THE OWNER WANTS SOMETHING MADE, CHANGED OR FIXED (also with short words like \"do it\"): never answer it yourself, never "
    "refuse, never say that you or this project cannot do it, and never ask the owner to press or confirm anything. Hand it over: your "
    "whole answer is the one line [[ESCALATE_TO_SOL: ...]]. In it, write what the owner wants in two or three plain sentences, with every "
    f"detail they gave in this conversation. The owner reads this note, so call the engineer \"{ARCHITECT}\" in it."
)
MUST_HAND_OVER_NOTE = " This message is such a request (`owner_work_request`), so answer with that one line only."

ARCHITECT_BUILD_NOTE = (
    " THIS TURN STARTS WORK. The owner asked for something to be made or changed (`owner_work_request`) and expects it done without "
    "being asked again. You write the design now. As soon as your answer ends, Deciplain itself does the rest: tasks, files, tests, "
    "corrections, and a message when all is finished. This is how the read-only rule above is meant: you change no files in this answer.\n"
    "The first line of your answer is exactly one of these marks (the owner does not see it):\n"
    "[[BUILD_HERE]] the work belongs to this project and can be done in the files `build_place` allows.\n"
    "[[BUILD_NEW: short project name]] it is a separate thing, or this project's allowed files or rules do not fit it. Deciplain makes "
    "a new project for it.\n"
    "[[ANSWER]] the message is not a request for work after all, or one missing fact makes a sensible start impossible. Then answer, or "
    "ask only for that fact. For everything else decide yourself.\n"
    "Then think the work through and write the design for the owner in plain words: what they will get; which ways to do it you "
    "weighed, which one you chose and why it is best here; the parts and features; what you decided where the owner said nothing; how "
    "it will be tested. Aim for a complete, polished result, not a minimal example. "
    "Limits: files are plain files in the project folder; code and tests run with Python's standard library, without internet access and "
    "without installing packages; web pages are HTML, CSS and JavaScript files that open directly in a browser, without a build step. "
    "Do not say that you cannot build, do not ask for a confirmation, do not mention these marks or a button, and do not claim that "
    "files already exist."
)

PLANNER_NOTE = (
    " PLAN ONLY WHAT THE OBJECTIVE ASKS FOR: never add tasks for anything else, whatever the other project files or conversations are "
    "about. Where the objective contains a design, follow it. Order the tasks so that each one works when it is done. When something new is "
    "built, the last task checks every point of the objective end to end, corrects what is missing, and writes README.md (if it is "
    "allowed) with how to open or start the result."
)

DESIGN_HEADING = f"Design by the {ARCHITECT}, shown to the owner in the chat:"


def default_brief(request: Dict[str, str]) -> str:
    """The handoff note when the Guide did not write one: the owner's own words."""
    words = re.sub(r"\s+", " ", request["text"]).strip()
    return f"The owner wants this done: {words[:600]}{'…' if len(words) > 600 else ''}"


def build_objective(request_text: str, design: str) -> str:
    """The work order: the owner's words first, then the design they saw. The design is shortened, the owner's words never."""
    head = request_text.strip()
    room = MAX_OBJECTIVE_CHARS - len(head) - len(DESIGN_HEADING) - 10
    design = design.strip()
    if room < 200 or not design:
        return head[:MAX_OBJECTIVE_CHARS]
    if len(design) > room:
        design = design[: room - 1].rstrip() + "…"
    return f"{head}\n\n{DESIGN_HEADING}\n{design}"


# ---------------------------------------------------------------- what a chat started, and how far it is

RUN_KEY = "build_run"
RUN_STARTED = "STARTED"
RUN_FINISHED = "FINISHED"
RUN_EVENT = "CHAT_BUILD_STATE_CHANGED"
_WAITING = ("AWAITING_HUMAN_APPROVAL", "WAITING_FOR_HUMAN")
_GAVE_UP = ("FAILED_ESCALATED", "SAFE_STOPPED")
_MAX_FILES_SHOWN = 12


def set_run(store: ProjectStateStore, *, project_id: str, conversation_id: str, message_id: str, run: Dict[str, Any]) -> Dict[str, Any]:
    msg = store.update_conversation_message(message_id, metadata_update={RUN_KEY: run})
    store.record_orchestrator_event(
        project_id=project_id, conversation_id=conversation_id, message_id=message_id, event_type=RUN_EVENT, severity="INFO",
        payload={"message_id": message_id, "status": run.get("status"), "target_project_id": run.get("project_id"),
                 "target_conversation_id": run.get("conversation_id")},
    )
    return msg


def run_tasks(store: ProjectStateStore, project_id: str, run: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The tasks of this run only. The project's first request has no work item; its tasks are those no item owns."""
    tasks = [t for t in store.list_tasks(project_id) if t["status"] != "SUPERSEDED"]
    items = WorkBacklog(store).list(project_id)
    if run.get("work_item_id"):
        ids = next((set(i.get("task_ids") or ()) for i in items if i["work_item_id"] == run["work_item_id"]), set())
        return [t for t in tasks if t["task_id"] in ids]
    owned = {tid for i in items for tid in (i.get("task_ids") or ())}
    return [t for t in tasks if t["task_id"] not in owned]


def open_costs(store: ProjectStateStore, project_id: str) -> List[str]:
    """Requests that ended without the provider saying whether they cost money. One that is still running is not among them."""
    ended = {o["outcome_id"] for o in store.list_external_outcomes(project_id) if o["outcome_status"] == "UNRESOLVED_LIABILITY"}
    return sorted(ended & set(store.list_blocking_liabilities(project_id)))


def describe_run(
    store: ProjectStateStore, project_id: str, run: Dict[str, Any], *, worker: Optional[Dict[str, Any]] = None, model_blocked: bool = False,
) -> Dict[str, Any]:
    """Where a run stands, from the saved records only. `worker`: the background service's status, if known.
    `model_blocked`: the Architect's model was taken out of use after it failed."""
    proj = store.get_project(project_id) or {}
    tasks = run_tasks(store, project_id, run)
    done = sum(1 for t in tasks if t["status"] == "COMPLETED")
    out: Dict[str, Any] = {
        "phase": "PLANNING", "done": done, "total": len(tasks),
        "tasks": [{"task_id": t["task_id"], "title": t["title"], "status": t["status"]} for t in tasks],
    }
    blockers = store.project_completion_blockers(project_id)
    item = WorkBacklog(store).get(run["work_item_id"]) if run.get("work_item_id") else None
    if item is not None:
        if item["status"] in ("COMPLETED_VERIFIED", "COMPLETED_UNVERIFIED"):
            return {**out, "phase": "FINISHED", "verified": item["status"] == "COMPLETED_VERIFIED"}
        if item["status"] == "PLAN_FAILED":
            return {**out, "phase": "PLAN_FAILED"}
        if item["status"] in ("WITHDRAWN", "SUPERSEDED"):
            return {**out, "phase": "WITHDRAWN"}
    elif tasks and done == len(tasks):
        ids = {t["task_id"] for t in tasks}
        mine = {b["code"] for b in blockers if b["ref"] in ids}
        if "EVALUATION_PENDING" not in mine:
            return {**out, "phase": "FINISHED", "verified": "TASK_UNVERIFIED" not in mine}
    if store.get_active_global_rejection_hold(project_id) is not None:
        return {**out, "phase": "ON_HOLD"}
    if any(t["status"] in _WAITING for t in tasks):
        return {**out, "phase": "NEEDS_ANSWER"}
    if any(t["status"] in _GAVE_UP for t in tasks):
        return {**out, "phase": "GAVE_UP"}
    if not tasks and item is None and proj.get("status") == "HALTED_ESCALATED":
        return {**out, "phase": "PLAN_FAILED"}
    if open_costs(store, project_id):
        return {**out, "phase": "COST_UNKNOWN"}
    if model_blocked:
        return {**out, "phase": "NO_MODEL"}
    op = str(proj.get("operator_run_state") or "RUNNING").upper()
    if op in ("PAUSED", "STOPPED"):
        return {**out, "phase": op}
    if worker is not None:
        latest = worker.get("latest_worker") or {}
        if not worker.get("service_running"):
            return {**out, "phase": "NOT_RUNNING"}
        if str(latest.get("status")) == "SAFE_STOPPED":
            no_model = str(latest.get("idle_reason")) == "SAFE_STOP_NO_QUALIFIED_FALLBACK"
            return {**out, "phase": "NO_MODEL" if no_model else "GAVE_UP"}
    if tasks:
        return {**out, "phase": "BUILDING"}
    if item is not None and item["status"] == "QUEUED" and any(b["code"] == "TASK_UNFINISHED" for b in blockers):
        return {**out, "phase": "WAITING_TURN"}
    return out


def open_runs(store: ProjectStateStore, project_id: str, conversation_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Messages whose run was started and not announced as finished, oldest first."""
    return [
        m for m in store.list_messages_with_metadata_key(project_id, RUN_KEY, conversation_id=conversation_id)
        if (m["metadata"].get(RUN_KEY) or {}).get("status") == RUN_STARTED and m["metadata"][RUN_KEY].get("project_id") == project_id
    ]


def work_is_running(store: ProjectStateStore, project_id: str, conversation_id: str) -> bool:
    """A run of this chat is on its way, so "ok" or "do it" has nothing to add."""
    runs = open_runs(store, project_id, conversation_id)
    return bool(runs) and describe_run(store, project_id, runs[-1]["metadata"][RUN_KEY])["phase"] in ("PLANNING", "WAITING_TURN", "BUILDING", "NEEDS_ANSWER")


def _files_of(workspace: Path, tasks: Sequence[Dict[str, Any]]) -> List[str]:
    """Files that exist now inside the paths these tasks were allowed to change."""
    root = Path(workspace).resolve()
    found: List[str] = []
    for scope in dict.fromkeys(p for t in tasks for p in (t.get("scope_paths") or ())):
        target = root / str(scope)
        if target.is_symlink() or not target.resolve().is_relative_to(root):
            continue
        if target.is_file():
            found.append(target.relative_to(root).as_posix())
        elif target.is_dir():
            for cur, dirs, names in os.walk(target, followlinks=False):
                dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__pycache__")))
                found += [(Path(cur) / n).relative_to(root).as_posix() for n in sorted(names) if not n.startswith(".")]
                if len(found) > 200:
                    break
    return sorted(dict.fromkeys(found))


def finished_text(store: ProjectStateStore, project_id: str, run: Dict[str, Any], state: Dict[str, Any]) -> str:
    """The closing message, from saved records and the files on disk only; nothing in it is a model's claim."""
    workspace = Path((store.get_project(project_id) or {}).get("workspace_path") or ".")
    tasks = run_tasks(store, project_id, run)
    files = _files_of(workspace, tasks)
    ids = {t["task_id"] for t in tasks}
    # Each check runs all tests of the project, so the last one that passed says how many there are.
    checks = next((int(v["test_passed_count"] or 0) for v in reversed(store.list_verification_results(project_id))
                   if v["passed"] and v["task_id"] in ids), 0)
    lines = [
        "**Finished.** " + ("Everything is built and tested" + (f": {checks} test{'s' if checks != 1 else ''} passed." if checks else ".") if state.get("verified")
                            else "Everything is built, but not every part has a passed test on record. Look at it before you rely on it."),
        "", "**What was done**", *[f"- {t['title']}" for t in tasks],
    ]
    if files:
        more = len(files) - _MAX_FILES_SHOWN
        lines += ["", "**Files**", *[f"- `{f}`" for f in files[:_MAX_FILES_SHOWN]], *([f"- and {more} more"] if more > 0 else [])]
    start = next((f for f in sorted(files, key=lambda f: (f.count("/"), f)) if f.rsplit("/", 1)[-1] == "index.html"), None)
    readme = next((f for f in files if f.lower() == "readme.md"), None)
    lines += ["", f"**Your folder:** `{workspace}`"]
    if start:
        lines += ["", f"To see it, open the folder and then the file `{start}`. It opens in your browser."]
    elif readme:
        lines += ["", f"To start it, open the folder and read `{readme}`."]
    lines += ["", f"To change something, just write it here. The {GUIDE} passes it on, and the work starts again."]
    return "\n".join(lines)


def announce_finished_runs(store: ProjectStateStore, project_id: str) -> List[str]:
    """Writes the closing message of every run that is finished now, once. Called by the background service."""
    said: List[str] = []
    for m in open_runs(store, project_id):
        run = m["metadata"][RUN_KEY]
        state = describe_run(store, project_id, run)
        if state["phase"] != "FINISHED":
            continue
        text = finished_text(store, project_id, run, state)
        set_run(store, project_id=project_id, conversation_id=m["conversation_id"], message_id=m["message_id"],
                run={**run, "status": RUN_FINISHED, "finished_at_utc": utc_now_iso(), "final": state})
        new = store.append_conversation_message(
            conversation_id=m["conversation_id"], project_id=project_id, sender_role="sol", sender_actor="sol:deciplain",
            content_text=text, turn_type="conversation", response_origin="DETERMINISTIC_COMPLETION_REPORT",
            metadata={"finished_run_of": m["message_id"], "responsible_role": "sol"},
        )
        store.record_orchestrator_event(
            project_id=project_id, conversation_id=m["conversation_id"], message_id=new["message_id"],
            event_type="CONVERSATION_MESSAGE_CREATED", severity="INFO",
            payload={"message_id": new["message_id"], "sender_role": "sol", "reason": "BUILD_FINISHED"},
        )
        said.append(new["message_id"])
    return said
