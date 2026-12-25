"""Starts the work an owner asked for in a chat, without another click.

Called only after an authenticated owner's own message asked for work and the Architect answered it (integration/chat_build.py).
What it may do by itself is narrow:
  * a project Deciplain made (a folder inside its own state root) gets its rules and its owner-signed permission here;
  * a project that may already be changed keeps its rules and permission as they are;
  * the owner's own folder that may not be changed yet, or whose permission was taken back, is never opened here: the owner
    is asked once, with the "Build this" window;
  * paused, stopped and held projects stay as they are.
Rules are never widened: work that does not fit a project's allowed files goes into a new project.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.orchestrator_security import RegisteredProjectEntry
from backend.worker_supervisor import set_project_worker_run_state
from integration.build_request import (
    CONTRACT_FILE,
    DEFAULT_SOURCE_DIR,
    contract_summary,
    inspect_folder,
    record_build_request,
    starter_contract,
)
from integration.chat_build import (
    DECISION_ANSWER,
    DECISION_NEW,
    RUN_KEY,
    RUN_STARTED,
    build_objective,
    open_runs,
    set_run,
)
from integration.live_project_auth import create_signed_project_execution_policy, sync_grants_from_active_project_policy
from integration.local_execution_service import inspect_local_service_status, inspect_service_lock
from integration.project_approval import plan_execution_permission
from integration.project_store import ProjectStateStore, utc_now_iso

RUN_NEEDS_PERMISSION = "NEEDS_PERMISSION"
RUN_MOVED = "MOVED"
RUN_REPLACED = "REPLACED"
_IDLE_WORKER = ("SAFE_STOPPED", "COMPLETED_VERIFIED", "WAITING_FOR_EVENT")


def _made_by_deciplain(entry: RegisteredProjectEntry) -> bool:
    return entry.workspace_path.resolve() == (entry.state_dir / "workspace").resolve()


def _permission(rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore) -> Dict[str, Any]:
    return plan_execution_permission(
        store=store, boundary=rt.operator_boundary, project_id=entry.project_id, workspace_dir=entry.workspace_path,
        read_only_workspace=entry.read_only_workspace,
    )


def _state_of(rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore) -> Tuple[Optional[Dict[str, Any]], bool, bool]:
    """The project's rules, whether work can start here now, and whether this module may prepare the project for it."""
    contract = contract_summary(entry.workspace_path)
    permission = _permission(rt, entry, store)
    ready = permission["mode"] == "EXISTING" and bool(contract and contract["valid"])
    fresh = _made_by_deciplain(entry) and contract is None and permission["mode"] == "GRANT" and not permission["replaces_revoked"]
    return contract, ready, fresh


def describe_place(rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore) -> Optional[Dict[str, Any]]:
    """What the Architect needs to say where work belongs. None: no work can be started from this app at all."""
    if rt.operator_boundary is None:
        return None
    contract, ready, fresh = _state_of(rt, entry, store)
    folder = inspect_folder(entry.workspace_path)
    if contract is not None:
        allowed = list(contract["allowed_write_paths"])
    elif fresh and folder["folder_empty"]:
        allowed = [DEFAULT_SOURCE_DIR, "README.md"]
    else:
        allowed = list(folder["suggested_write_paths"])
    return {
        "project_name": entry.label or entry.project_id,
        "folder_is_empty": folder["folder_empty"],
        "made_by_deciplain": _made_by_deciplain(entry),
        "allowed_files": allowed,
        "tests": "the project's own tests" if folder["has_python_tests"] else "Python tests the tasks bring along",
        "may_be_changed": ready or fresh,
    }


def _prepare(rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore, *, actor: str, tools: List[str]) -> RegisteredProjectEntry:
    """Rules and permission for a project Deciplain made. The permission is bound to exactly these rules."""
    folder = inspect_folder(entry.workspace_path)
    paths = [DEFAULT_SOURCE_DIR] if folder["folder_empty"] else list(folder["suggested_write_paths"])
    doc = starter_contract(
        project_name=entry.label or entry.project_id, write_paths=[*paths, *([] if "README.md" in paths else ["README.md"])],
        new_tests_dir=None if folder["has_python_tests"] else folder["new_tests_dir"],
    )
    entry = rt.registry.set_project_write_mode(entry.project_id, read_only_workspace=False)
    path = entry.workspace_path / CONTRACT_FILE
    if path.is_symlink() or path.exists():
        raise PermissionError("The project's rules changed meanwhile.")
    tmp = entry.workspace_path / f".{CONTRACT_FILE}.tmp"
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)

    boundary = rt.operator_boundary
    boundary.ensure_key_initialized()
    policy = create_signed_project_execution_policy(
        boundary=boundary, frozen_config=rt.frozen_config, project_id=entry.project_id, workspace_dir=entry.workspace_path,
        approved_actions=_permission(rt, entry, store)["actions"], approved_external_agents=tools,
        owner_proof=boundary.issue_proof(actor_id=actor, action="create_project_execution_policy", target_id=entry.project_id),
        read_only_workspace=False, approval_note="Started by the owner's request in the chat, in a project Deciplain made",
    )
    saved = store.save_project_execution_policy(policy)
    sync_grants_from_active_project_policy(
        store=store, boundary=boundary, frozen_config=rt.frozen_config, project_id=entry.project_id,
        workspace_dir=entry.workspace_path, now_epoch=float(rt.clock_fn()),
    )
    store.record_orchestrator_event(
        project_id=entry.project_id, event_type="PROJECT_POLICY_ACTIVATED", severity="INFO",
        payload={"policy_id": saved["policy_id"], "approved_actions": saved["approved_actions"],
                 "approved_external_agents": saved["approved_external_agents"], "reason": "owner_chat_request"},
    )
    return entry


def _new_project(rt: Any, title: str) -> Tuple[RegisteredProjectEntry, ProjectStateStore]:
    label = title or "New project"
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:40] or "project"
    for n in range(1, 100):
        pid = base if n == 1 else f"{base}_{n}"
        if (rt.state_root / "projects" / pid).exists():
            continue  # also a folder left by a project that was taken off the list: its files are not ours to reuse
        try:
            entry, _proj = rt.registry.create_isolated_workspace(
                project_id=pid, label=label if n == 1 else f"{label} {n}",
                active_luna_model=rt.frozen_config.luna.primary.model_id, active_sol_model=rt.frozen_config.sol.primary.model_id,
            )
        except FileExistsError:
            continue
        return entry, ProjectStateStore(entry.db_path, enable_orchestrator_v2_schema=True, enforce_private_mode=True)
    raise RuntimeError("No free name for a new project.")


def _stop_idle_worker(rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore, actor: str) -> None:
    """Background work keeps the models it was started with. One that only waits is started again, so the owner's present
    choice counts. A running task is never interrupted."""
    status = inspect_local_service_status(
        state_dir=entry.state_dir, project_id=entry.project_id, store=store, boundary=rt.operator_boundary
    )
    latest = status.get("latest_worker") or {}
    if not status.get("service_running") or latest.get("current_task_id") or str(latest.get("status")) not in _IDLE_WORKER:
        return
    if str((store.get_project(entry.project_id) or {}).get("operator_run_state") or "RUNNING").upper() != "RUNNING":
        return  # paused by the owner
    set_project_worker_run_state(
        project_state_dir=entry.state_dir, project_id=entry.project_id, store=store, target_state="STOPPED", actor_id=actor,
        boundary=rt.operator_boundary,
    )
    for _ in range(40):
        if not inspect_service_lock(entry.state_dir).get("locked"):
            break
        time.sleep(0.25)
    store.set_operator_run_state(entry.project_id, "RUNNING")


def begin_run(
    rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore, *, conversation_id: str, message_id: str,
    recorded: Dict[str, Any], tools: List[str],
) -> Dict[str, Any]:
    """Notes on the Architect's message that its work was started. An earlier run for the same work order ends with it."""
    for m in open_runs(store, entry.project_id):
        old = m["metadata"][RUN_KEY]
        if m["message_id"] != message_id and old.get("work_item_id") == recorded.get("work_item_id"):
            set_run(store, project_id=entry.project_id, conversation_id=m["conversation_id"], message_id=m["message_id"],
                    run={**old, "status": RUN_REPLACED})
    run = {"status": RUN_STARTED, "project_id": entry.project_id, "conversation_id": conversation_id,
           "work_item_id": recorded.get("work_item_id"), "tools": tools, "started_at_utc": utc_now_iso()}
    set_run(store, project_id=entry.project_id, conversation_id=conversation_id, message_id=message_id, run=run)
    return run


def start_from_chat(
    rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore, *, actor: str, conversation_id: str, message: Dict[str, Any],
    request: Dict[str, str], decision: Dict[str, str], ready_tools: Callable[[], List[str]],
    wake: Callable[[RegisteredProjectEntry, ProjectStateStore], Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Starts the work, or says what is missing. Returns {"run", "wake"}, or None when the Architect only answered."""
    kind = decision.get("kind") or ""
    if kind == DECISION_ANSWER or store.get_active_global_rejection_hold(entry.project_id) is not None:
        return None
    contract, ready, fresh = _state_of(rt, entry, store)
    ids = {"project_id": entry.project_id, "conversation_id": conversation_id, "message_id": message["message_id"]}
    unused = contract is None and inspect_folder(entry.workspace_path)["folder_empty"] and not store.list_tasks(entry.project_id)

    elsewhere = kind == DECISION_NEW and not (fresh and unused)
    # Without the hidden mark nobody said that the work belongs here, so the owner's own folder is left alone.
    if not elsewhere and not (fresh or (ready and (kind or _made_by_deciplain(entry)))):
        run = {"status": RUN_NEEDS_PERMISSION, "project_id": entry.project_id, "conversation_id": conversation_id}
        set_run(store, **ids, run=run)
        return {"run": run, "wake": None}

    target, target_store, target_ids = entry, store, ids
    if elsewhere:
        target, target_store = _new_project(rt, decision.get("title") or "")
        fresh = True
        conv = target_store.create_conversation(project_id=target.project_id, title=target.label)
        cid = conv["conversation_id"]
        target_store.append_conversation_message(
            conversation_id=cid, project_id=target.project_id, sender_role="owner", sender_actor=actor, content_text=request["text"],
            turn_type="conversation", response_origin="OWNER_INPUT", metadata={"copied_from_project": entry.project_id},
        )
        meta = message.get("metadata") or {}
        copy = target_store.append_conversation_message(
            conversation_id=cid, project_id=target.project_id, sender_role="sol", sender_actor=message["sender_actor"],
            content_text=message["content_text"], model_id=message.get("model_id"), turn_type="conversation",
            response_origin=message.get("response_origin"),
            metadata={**{k: meta[k] for k in ("work_request", "architect_decision", "handoff_evidence", "routing_path", "routing_reason",
                                              "responsible_role", "luna_model_inference_used") if k in meta},
                      "copied_from_project": entry.project_id},
        )
        target_ids = {"project_id": target.project_id, "conversation_id": cid, "message_id": copy["message_id"]}
    if fresh:
        target = _prepare(rt, target, target_store, actor=actor, tools=ready_tools())
    tools = sorted((target_store.get_active_project_execution_policy(target.project_id) or {}).get("approved_external_agents") or ())

    text = build_objective(request["text"], message["content_text"])
    recorded = record_build_request(
        target_store, project_id=target.project_id, text=text, text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        actor=actor, provenance="OWNER_CHAT_MESSAGE",
    )
    run = begin_run(rt, target, target_store, conversation_id=target_ids["conversation_id"], message_id=target_ids["message_id"],
                    recorded=recorded, tools=tools)
    target_store.record_orchestrator_event(
        project_id=target.project_id, conversation_id=target_ids["conversation_id"], event_type="BUILD_REQUESTED_IN_CHAT", severity="INFO",
        payload={"actor": actor, "text_preview": request["text"][:240], "new_project": elsewhere, **recorded},
    )
    _stop_idle_worker(rt, target, target_store, actor)
    woken = wake(target, target_store)
    if elsewhere:
        set_run(store, **ids, run={"status": RUN_MOVED, "project_id": target.project_id, "project_label": target.label,
                                   "conversation_id": target_ids["conversation_id"]})
    return {"run": run, "wake": woken}
