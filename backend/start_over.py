"""The owner cleaned up their project folder. Deciplain notices it at the next message and goes on, without a question:

- everything is gone (or the folder itself): the project starts from the beginning in the same place. What was planned and built before
  no longer counts; the chats, the costs and the history stay.
- only the rules file is gone, but the project is still there: exactly the same file is put back.

Only with a permission of the owner that was valid until the file disappeared: its signature is checked, and a paused or revoked
one is never renewed. A rules file that was *changed* is not touched, because somebody may have wanted that. No file is deleted here."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Optional

from integration.chat_build import RUN_KEY, files_of, open_runs, set_run
from integration.deciplain_home import CONTRACT_FILE, contract_path, write_contract
from integration.live_project_auth import LiveAuthorizationError, verify_project_execution_policy
from integration.local_execution_service import inspect_local_service_status
from integration.project_store import ProjectStateStore

RULES_COPY = "rules_copy.json"
_MADE_BY_TOOLS = {"node_modules", "__pycache__"}
EMPTIED, RESTORED = "EMPTIED", "RESTORED"


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _worker(rt: Any, entry: Any, store: ProjectStateStore) -> dict:
    return inspect_local_service_status(state_dir=entry.state_dir, project_id=entry.project_id, store=store, boundary=rt.operator_boundary)


def _is_empty(folder: Path) -> bool:
    """No file is left; hidden files, empty folders and what tools leave behind do not count. OSError when it cannot be read."""
    def stop(exc: OSError) -> None:
        raise exc

    for cur, dirs, names in os.walk(folder, onerror=stop):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _MADE_BY_TOOLS]
        here = Path(cur)
        if any((here / d).is_symlink() for d in dirs) or any(not n.startswith(".") and (n != CONTRACT_FILE or here != folder) for n in names):
            return False
    return True


def look_at_the_folder(rt: Any, entry: Any, store: ProjectStateStore, *, actor: str) -> Optional[str]:
    """Called for every message of the owner, before a model is asked. None: nothing to do."""
    try:
        return _look(rt, entry, store, actor=actor)
    except OSError:
        return None  # a folder that cannot be read or written is not an empty one; the turn itself says what is wrong


def _look(rt: Any, entry: Any, store: ProjectStateStore, *, actor: str) -> Optional[str]:
    from backend.chat_build_start import RUN_REPLACED, prepare_again, stop_idle_worker

    folder, copy = Path(entry.workspace_path), Path(entry.state_dir) / RULES_COPY
    policy = store.get_active_project_execution_policy(entry.project_id)
    pinned = str((policy or {}).get("verification_contract_sha256") or "")
    if rt.operator_boundary is None or entry.read_only_workspace or not pinned or folder.is_symlink():
        return None
    if store.get_active_global_rejection_hold(entry.project_id):
        return None  # the owner said stop
    if not folder.exists():
        near = folder.parent
        if not near.is_dir() or not (near.is_relative_to(Path.home()) or any(near.iterdir())):
            return None  # for example a disk that is not connected
        folder.mkdir()
    rules = contract_path(folder)
    try:
        verify_project_execution_policy(policy=policy, boundary=rt.operator_boundary, project_id=entry.project_id, workspace_dir=folder)
        valid = True
    except LiveAuthorizationError as exc:
        if not str(exc).startswith("POLICY_VERIFICATION_CONTRACT_DRIFT") or rules.exists() or rules.is_symlink():
            return None
        valid = False
    empty = _is_empty(folder)
    if valid:
        data = rules.read_bytes()
        if hashlib.sha256(data).hexdigest() == pinned and (not copy.is_file() or copy.read_bytes() != data):
            _write(copy, data)
        if rules.parent == folder and not (folder / ".git").exists() and not _worker(rt, entry, store).get("service_running"):
            write_contract(folder, data)  # Deciplain's own file moves out of the project to Deciplain's own place
            rules.unlink()
        done = [t for t in store.list_tasks(entry.project_id) if t["status"] == "COMPLETED"]
        if not empty or not done or files_of(folder, done):
            return None
    elif not empty:
        data = copy.read_bytes() if copy.is_file() else b""
        if hashlib.sha256(data).hexdigest() != pinned:
            return None
        write_contract(folder, data)
        store.record_orchestrator_event(project_id=entry.project_id, event_type="PROJECT_RULES_RESTORED", payload={"actor": actor})
        return RESTORED
    status = _worker(rt, entry, store)
    if status.get("service_running") and (status.get("latest_worker") or {}).get("current_task_id"):
        return None  # a step is running; it is never interrupted from here
    stop_idle_worker(rt, entry, store, actor)
    for m in open_runs(store, entry.project_id):
        set_run(store, project_id=entry.project_id, conversation_id=m["conversation_id"], message_id=m["message_id"],
                run={**m["metadata"][RUN_KEY], "status": RUN_REPLACED})
    store.start_over(entry.project_id)
    if not valid:
        prepare_again(rt, entry, store, actor=actor, tools=sorted(policy.get("approved_external_agents") or ()))
    store.record_orchestrator_event(project_id=entry.project_id, event_type="PROJECT_STARTED_OVER", payload={"actor": actor, "reason": "the folder is empty"})
    return EMPTIED
