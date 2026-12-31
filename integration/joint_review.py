"""Small tasks are reviewed together. The Architect's answer is what the work waits for most, so a small task that passed its tests is
taken over at once, and the next review looks at it too: one answer for up to three tasks (the owner's decision of 28 Dec 2026).

Nothing is left out: the tests run after every task as before, a task that is hard, about design, big, corrected, or tied to an approval
of the owner has a review of its own, and so does the last task that is left, which takes the waiting ones along. If the review finds a
fault in a task that was taken over, that becomes a work order of its own, which is built and reviewed like any other work.
"""

from __future__ import annotations

from types import SimpleNamespace
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

from integration.executor_routing import work_level_of
from integration.file_content import FileContent

MAX_WAITING = 2
MAX_FILES, MAX_CHARS = 8, 40_000
WAITS_PHASE, REVIEWED_PHASE = "REVIEW_WITH_A_LATER_TASK", "REVIEWED_TOGETHER"
PROVENANCE = "FOUND_BY_ARCHITECT_REVIEW"
_OPEN = ("PENDING",)

JOINT_REVIEW_NOTE = (
    "\nEARLIER TASKS: earlier_tasks holds small tasks that passed all tests and are already in the project, but were not reviewed yet. "
    "Review them in this answer too, each from its own work_report. approved, blockers and next_action are only about the main task. For the "
    'earlier ones always add the key "earlier_tasks_to_correct": [{"task_id": "<id>", "what": "<what is wrong, where, and what it must be '
    'like>"}], with real defects and missing parts only; an empty list means that they are good.'
)


def waiting(store: Any, project_id: str) -> List[Dict[str, Any]]:
    """Finished small tasks no review has looked at yet, oldest first."""
    out: Dict[str, Dict[str, Any]] = {}
    for cp in store.list_checkpoints(project_id, (WAITS_PHASE, REVIEWED_PHASE)):
        snap = cp["state_snapshot"]
        if cp["phase"] == WAITS_PHASE:
            out[snap["artifact_id"]] = {**snap, "task_id": cp["active_task_id"]}
        else:
            for artifact_id in snap["artifact_ids"]:
                out.pop(artifact_id, None)
    if not out:
        return []
    tasks = {t["task_id"]: t for t in store.list_tasks(project_id)}
    return [{**w, "task": tasks[w["task_id"]]} for w in out.values()
            if (t := tasks.get(w["task_id"])) is not None and t["status"] == "COMPLETED" and t.get("latest_artifact_id") == w["artifact_id"]]


def may_wait(store: Any, project_id: str, task: Mapping[str, Any], *, files: Mapping[str, FileContent], ver_res: Any, artifact_id: str) -> bool:
    if not ver_res.passed or not ver_res.test_total_count or task.get("requires_human_approval") or int(task.get("correction_count") or 0):
        return False
    if (work_level_of(task)[0] not in ("easy", "normal") or len(files) > MAX_FILES
            or any(not isinstance(content, str) for content in files.values()) or sum(map(len, files.values())) > MAX_CHARS):
        return False
    if store.last_review_of(project_id, artifact_id) is not None:
        return False
    later = [t for t in store.list_tasks(project_id) if t["task_id"] != task["task_id"] and t["status"] in _OPEN and not t["requires_human_approval"]]
    return bool(later) and len(waiting(store, project_id)) < MAX_WAITING


def finished_work(text: str, files: Mapping[str, FileContent]) -> Any:
    """The coding tool's result as the report needs it, from the saved artifact."""
    note = re.search(r"^# summary: (.*?)(?=^### FILE: )", text, re.MULTILINE | re.DOTALL)
    return SimpleNamespace(proposed_files=dict(files), final_message=note.group(1).strip() if note else "")


def to_correct(doc: Mapping[str, Any], tasks: Sequence[Mapping[str, Any]]) -> Optional[List[Dict[str, str]]]:
    """The faults in the earlier tasks; None when the answer does not say anything about them, so they are looked at once more."""
    rows = doc.get("earlier_tasks_to_correct")
    if not isinstance(rows, list):
        return None
    titles = {t["task_id"]: str(t["title"]) for t in tasks}
    return [{"task_id": str(r["task_id"]), "title": titles[str(r["task_id"])], "what": re.sub(r"\s+", " ", str(r.get("what") or "")).strip()[:900]}
            for r in rows if isinstance(r, dict) and str(r.get("task_id")) in titles and str(r.get("what") or "").strip()]


def order_corrections(store: Any, project_id: str, *, review_artifact_id: str, faults: Sequence[Mapping[str, str]]) -> str:
    """A work order for the faults, as a part of the run the tasks belong to, so "Finished" is not said before it is done."""
    from integration.chat_build import RUN_KEY, open_runs, run_tasks, set_run
    from integration.work_backlog import WorkBacklog

    listed = "\n".join(f"{i}. {f['title']} (task {f['task_id']}): {f['what']}" for i, f in enumerate(faults, 1))
    ids = {f["task_id"] for f in faults}
    owners = [m for m in open_runs(store, project_id) if ids & {t["task_id"] for t in run_tasks(store, project_id, m["metadata"][RUN_KEY])}]
    item = WorkBacklog(store).enqueue(
        project_id=project_id, source="chat", source_ref=f"review:{review_artifact_id}", title="Correct what the review found",
        objective_text=("Correct what the Architect's review found in finished tasks. Plan as few and as small tasks as possible, usually one, "
                        f"and keep everything that works.\n\n{listed}"),
        approval={"provenance": PROVENANCE, "actor": "deciplain", "review_artifact_id": review_artifact_id})["work_item"]
    for m in owners[-1:]:
        run = m["metadata"][RUN_KEY]
        look = dict(run.get("look") or {})
        set_run(store, project_id=project_id, conversation_id=m["conversation_id"], message_id=m["message_id"], run={
            **run, "more": [*(run.get("more") or ()), item["work_item_id"]],
            "look": {**look, "found": [f"{f['title']}: {f['what'][:200]}" for f in faults]}})  # said at the end if it cannot be planned
    return str(item["work_item_id"])
