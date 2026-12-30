"""What the small icon near the clock says and does, seen from the server. The icon itself is backend/tray.py.

It asks over the launcher's socket, which only this user's own programs can reach. It can look, pause, continue what it
paused, and stop. It can never start, approve or change anything else."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

from backend.model_recovery import needs_the_owner
from backend.worker_supervisor import set_project_worker_run_state
from integration.chat_build import RUN_FINISHED, RUN_KEY, describe_run
from integration.desktop_notifications import is_a_question
from integration.local_execution_service import inspect_service_lock
from integration.project_store import ProjectStateStore

JUST_STARTED_SECONDS = 20
_STATE = {
    "PLANNING": "working", "BUILDING": "working", "WAITING_TURN": "working", "LAST_LOOK": "working", "WAITING_PROVIDER": "provider_busy",
    "WAITING_LIMIT": "limit", "WAITING_INTERNET": "no_internet",
    "PAUSED": "paused", "STOPPED": "paused", "FINISHED": "working",  # built; the closing message is being written
}


def _epoch(utc_iso: Any) -> float:
    try:
        return datetime.fromisoformat(str(utc_iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _worker(entry: Any, store: ProjectStateStore) -> Dict[str, Any]:
    lock = inspect_service_lock(entry.state_dir)
    return {"service_running": bool(lock["locked"] and lock["pid_alive"]), "latest_worker": store.get_latest_service_worker(entry.project_id)}


def _asks(store: ProjectStateStore, project_id: str) -> Dict[str, str]:
    """For the message on the screen: is the owner asked something, and is it still the same? What is asked stays out."""
    waiting = store.list_pending_human_decisions(project_id)
    if not waiting:
        return {}
    return {"asks": "question" if any(is_a_question(d) for d in waiting) else "approval", "ask_key": ",".join(sorted(d["decision_id"] for d in waiting))}


def _look(rt: Any, entry: Any, store: ProjectStateStore) -> Dict[str, Any]:
    runs = [m["metadata"][RUN_KEY] for m in store.list_messages_with_metadata_key(entry.project_id, RUN_KEY)]
    runs = [r for r in runs if isinstance(r, dict) and r.get("project_id") == entry.project_id]
    out: Dict[str, Any] = {
        "project_id": entry.project_id, "name": entry.label or entry.project_id, "state": "idle",
        "finished_at_epoch": max([_epoch(r.get("finished_at_utc")) for r in runs if r.get("status") == RUN_FINISHED], default=0.0),
        **_asks(store, entry.project_id),
    }
    going = [r for r in runs if r.get("status") == "STARTED"]
    if not going:
        return out
    run, worker = going[-1], _worker(entry, store)
    state = describe_run(store, entry.project_id, run, worker=worker, model_blocked=needs_the_owner(rt, store, entry.project_id))
    if state["phase"] == "WITHDRAWN":
        return out
    if state["phase"] == "NOT_RUNNING" and time.time() - _epoch(run.get("started_at_utc")) < JUST_STARTED_SECONDS:
        state = {**state, "phase": "PLANNING"}
    return {
        **out, "state": _STATE.get(state["phase"], "needs_you"), "done": state["done"], "total": state["total"],
        "next_try_at_epoch": state.get("next_try_at_epoch"), "tool": state.get("tool"), "can_continue": state["phase"] == "PAUSED" and worker["service_running"],
    }


def look(rt: Any) -> List[Dict[str, Any]]:
    """Where each project's work stands. Reads only; a project that cannot be read is left out."""
    seen: List[Dict[str, Any]] = []
    for entry in rt.registry.list_projects():
        try:
            if Path(entry.db_path).is_file():
                seen.append(_look(rt, *rt.registry.open_project_store(entry.project_id)))
        except Exception:  # noqa: BLE001  one broken project must not hide the others
            continue
    return seen


def _set(rt: Any, projects: List[Tuple[Any, ProjectStateStore]], target: str) -> List[str]:
    for entry, store in projects:
        set_project_worker_run_state(project_state_dir=Path(entry.state_dir), project_id=entry.project_id, store=store,
                                     target_state=target, actor_id=rt.session_manager.owner_actor, boundary=rt.operator_boundary)
    return [entry.project_id for entry, _ in projects]


def pause(rt: Any) -> List[str]:
    """The step that is running now is finished first, so nothing already paid for is lost."""
    return _set(rt, [rt.registry.open_project_store(p["project_id"]) for p in look(rt) if p["state"] in ("working", "provider_busy", "limit", "no_internet")], "PAUSED")


def go_on(rt: Any) -> List[str]:
    return _set(rt, [rt.registry.open_project_store(p["project_id"]) for p in look(rt) if p.get("can_continue")], "RUNNING")


def stop_all(rt: Any) -> List[str]:
    """For Quit: every background service ends after the step it is on."""
    projects = [rt.registry.open_project_store(e.project_id) for e in rt.registry.list_projects() if Path(e.db_path).is_file()]
    return _set(rt, [(e, s) for e, s in projects if _worker(e, s)["service_running"]], "STOPPED")
