"""Asks a model that stopped answering once more, because the owner wants to go on.

After repeated failures a model is taken out of use in a project. After an outage it is asked again from time to time
(integration/outage_retry.py); after any other failure nothing puts it back by itself. The steps to bring it back at once exist in the
workflow engine: the owner reports it, a separately authorized check asks the model for a sign of life, and only then it is used
again. This module takes those steps when the owner presses a button that says so. Never called by a model, a timer or a chat message.
"""

from __future__ import annotations

from typing import Any, Dict, List

from backend.orchestrator_security import RegisteredProjectEntry
from integration.live_project_auth import create_signed_live_project_grant, default_frozen_live_routes, sync_grants_from_active_project_policy
from integration.local_execution_service import inspect_local_service_status
from integration.outage_retry import role_outlook
from integration.project_store import ProjectStateStore
from integration.workflow_engine import LunaSolWorkflowEngine

_IDLE_WORKER = ("SAFE_STOPPED", "COMPLETED_VERIFIED", "WAITING_FOR_EVENT")


def blocked_roles(rt: Any, store: ProjectStateStore, project_id: str) -> List[str]:
    """Roles whose chosen model was taken out of use in this project."""
    out = []
    for role in ("sol", "luna"):
        primary = rt.frozen_config.get_role(role).primary
        state = store.get_model_route_state(project_id, role, primary.model_id) if primary else None
        if state and state["active_incident_id"] and state["availability_status"] != "REACHABLE":
            out.append(role)
    return out


def needs_the_owner(rt: Any, store: ProjectStateStore, project_id: str) -> bool:
    """The Architect has no model that can be used, and none that Deciplain asks again by itself."""
    outlook = role_outlook(rt.frozen_config, store, project_id, "sol")
    return not outlook["usable"] and outlook["next_try_at"] is None


def _worker_is_busy(rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore) -> bool:
    status = inspect_local_service_status(state_dir=entry.state_dir, project_id=entry.project_id, store=store, boundary=rt.operator_boundary)
    latest = status.get("latest_worker") or {}
    return bool(status.get("service_running")) and (bool(latest.get("current_task_id")) or str(latest.get("status")) not in _IDLE_WORKER)


def try_blocked_models_again(rt: Any, entry: RegisteredProjectEntry, store: ProjectStateStore, *, actor: str) -> Dict[str, bool]:
    """Checks each blocked role's model with one small request. {role: works again}; empty when there was nothing to check.

    The project needs an active permission, and that permission is not changed: the check has a permission of its own that
    allows nothing else and is withdrawn right after it."""
    pid = entry.project_id
    roles = blocked_roles(rt, store, pid)
    boundary = rt.operator_boundary
    if (not roles or boundary is None or store.get_active_project_execution_policy(pid) is None
            or store.list_blocking_liabilities(pid) or store.get_active_global_rejection_hold(pid) is not None or _worker_is_busy(rt, entry, store)):
        return {}
    if rt.transport_factory is not None:
        transport = rt.transport_factory(entry, store)
    else:
        transport = rt._build_live_transport(entry, store, action_label="checking a model again")
    engine = LunaSolWorkflowEngine(
        config=rt.frozen_config, store=store, transport=transport, clock_fn=rt.clock_fn, replay_only=False,
        allow_authorized_live_project_dispatch=True, operator_boundary=boundary, require_trusted_operator_proof=True,
    )

    def proof(action: str, target: str) -> Any:
        return boundary.issue_proof(actor_id=actor, action=action, target_id=target)

    def withdraw_workflow_grant() -> None:
        cur = store.get_active_live_project_authorization(pid, grant_category="workflow")
        if cur is not None:
            store.update_live_project_authorization_status(cur["grant_id"], "REVOKED")

    works: Dict[str, bool] = {}
    routes = default_frozen_live_routes(rt.frozen_config)
    proj = store.get_project(pid) or {}
    withdraw_workflow_grant()
    try:
        store.save_live_project_authorization(create_signed_live_project_grant(
            boundary=boundary, frozen_config=rt.frozen_config, project_id=pid, workspace_dir=entry.workspace_path,
            approved_actions=["recovery_probe"], approved_model_routes={r: list(routes[r]) for r in roles},
            plan_revision=int(proj.get("plan_revision") or 0), plan_hash=str(proj.get("plan_hash") or ""),
            owner_proof=proof("grant_live_project_authorization", pid), approval_note="The owner asked to go on: one check per model",
        ))
        for role in roles:
            model_id = rt.frozen_config.get_role(role).primary.model_id
            target = f"{pid}:{role}:{model_id}"
            try:
                engine.report_provider_repair(
                    project_id=pid, role=role, model_id=model_id, reported_by=actor, repair_note="The owner asked to go on.",
                    operator_proof=proof("report_provider_repair", target),
                )
                checked = engine.verify_primary_recovery(
                    project_id=pid, role=role, model_id=model_id, authorized_by=actor,
                    authorization_reference="owner request in the app", operator_proof=proof("verify_primary_recovery", target),
                )
                if checked["verified"]:
                    engine.apply_safe_boundary_primary_restore(project_id=pid, role=role)
                works[role] = bool(checked["verified"])
            except Exception:  # noqa: BLE001  no key, no connection, an open cost: the model stays out of use and nothing else changes
                works[role] = False
    finally:
        withdraw_workflow_grant()
        sync_grants_from_active_project_policy(
            store=store, boundary=boundary, frozen_config=rt.frozen_config, project_id=pid, workspace_dir=entry.workspace_path,
            now_epoch=float(rt.clock_fn()),
        )
    return works
