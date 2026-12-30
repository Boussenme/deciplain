"""While Deciplain is open, work that was cut off goes on by itself: the computer was turned off, or the background service crashed.

Only a run the owner started and nobody ended is started again, with the permission that is in force (the same checks as for a new
request). Work that the owner stopped or paused, or that waits for an answer, stays as it is. A service that keeps ending is not started
without end: after a few tries within an hour the chat shows Continue, as before."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable, List

from backend.model_recovery import needs_the_owner
from backend.tray_work import JUST_STARTED_SECONDS, _epoch, _worker
from integration.chat_build import RUN_KEY, describe_run, open_runs
from integration.project_store import ProjectStateStore

REASON = "work_was_cut_off"
MAX_TRIES, WITHIN_SECONDS = 4, 3600.0
LOOK_EVERY_SECONDS = 30.0


def _was_cut_off(rt: Any, entry: Any, store: ProjectStateStore, now: float) -> bool:
    if str((store.get_project(entry.project_id) or {}).get("operator_run_state") or "RUNNING").upper() != "RUNNING":
        return False
    runs = open_runs(store, entry.project_id)
    if not runs:
        return False
    run, worker = runs[-1]["metadata"][RUN_KEY], _worker(entry, store)
    latest = worker["latest_worker"] or {}
    began = max(_epoch(run.get("started_at_utc")), _epoch(latest.get("started_at_utc")))
    if worker["service_running"] or now - began < JUST_STARTED_SECONDS:
        return False
    return describe_run(store, entry.project_id, run, worker=worker,
                        model_blocked=needs_the_owner(rt, store, entry.project_id))["phase"] == "NOT_RUNNING"


def look_once(rt: Any) -> List[str]:
    """Starts the service again where work was cut off. Returns those projects."""
    from backend.orchestrator_api import _maybe_auto_wake_authorized_worker

    started: List[str] = []
    for entry in rt.registry.list_projects():
        try:
            if not Path(entry.db_path).is_file():
                continue
            entry, store = rt.registry.open_project_store(entry.project_id)
            now = time.time()
            if not _was_cut_off(rt, entry, store, now):
                continue
            tries = [e for e in store.list_events_of_type(entry.project_id, "WORKER_AUTO_WOKEN")
                     if (e["payload"] or {}).get("reason") == REASON and now - _epoch(e["created_at_utc"]) < WITHIN_SECONDS]
            if len(tries) >= MAX_TRIES:
                continue
            if _maybe_auto_wake_authorized_worker(rt, entry, store, reason=REASON, actor_id=rt.session_manager.owner_actor).get("started"):
                started.append(entry.project_id)
        except Exception:  # noqa: BLE001  a help, never a condition; one broken project must not hold up the others
            continue
    return started


def start(rt: Any, *, every: float = LOOK_EVERY_SECONDS) -> Callable[[], None]:
    """Looks now and then until the returned function is called."""
    ended = threading.Event()

    def run() -> None:
        while not ended.wait(min(3.0, every) if first[0] else every):
            first[0] = False
            look_once(rt)

    first = [True]
    threading.Thread(target=run, name="keep-going", daemon=True).start()
    return ended.set
