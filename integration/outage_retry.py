"""When a model that stopped answering is asked again without the owner doing anything.

After three failed tries a model is taken out of use in a project (R3). If the reason was an outage (busy, no connection, a reply that
broke off), it gets one more try from time to time: the next real request goes to it, and only a real answer puts it back. The owner's
decision of 27 Dec 2026. A model that was refused for another reason (key, safety, unknown model, price) stays out of use until the
owner acts, and nothing here pretends to be the owner.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Mapping, Optional

RETRY_MARK = "after_outage"  # on an attempt in the model's history: made while the model was out of use
COST_MARK = "cost_unknown"
FIRST_PAUSES_SECONDS = (120.0, 300.0, 600.0)  # the last one repeats
LONG_PAUSE_SECONDS = 3600.0
LONG_PAUSE_AFTER_SECONDS = 12 * 3600.0
UNKNOWN_COSTS_BEFORE_LONG_PAUSE = 3  # a request that breaks off may still cost money, so it is repeated less often
GIVE_UP_AFTER_SECONDS = 7 * 24 * 3600.0


def _epoch(utc_iso: Any) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(utc_iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def is_out_of_use(route_state: Optional[Mapping[str, Any]]) -> bool:
    if not route_state or route_state.get("active_incident_id") is None:
        return False
    status = str(route_state.get("availability_status"))
    return status == "TEMPORARILY_UNAVAILABLE" or status.startswith("BLOCKED_")


def tries_since_outage(route_state: Mapping[str, Any]) -> int:
    n = 0
    for entry in reversed(route_state.get("attempt_history") or []):
        if not entry.get(RETRY_MARK):
            break
        n += 1
    return n


def next_try_at(route_state: Optional[Mapping[str, Any]]) -> Optional[float]:
    """Time (epoch) of the next try of a model that is out of use; None: only the owner can bring it back."""
    if not is_out_of_use(route_state) or route_state.get("availability_status") != "TEMPORARILY_UNAVAILABLE":
        return None
    history = route_state.get("attempt_history") or []
    last = _epoch(history[-1].get("timestamp_utc")) if history else None
    if last is None:
        return None
    n = tries_since_outage(route_state)
    began = _epoch(history[-n - 1].get("timestamp_utc")) if n < len(history) else None
    lasted = last - began if began is not None else 0.0
    if lasted > GIVE_UP_AFTER_SECONDS:
        return None
    unknown = sum(1 for entry in history[-n:] if entry.get(COST_MARK)) if n else 0
    if lasted > LONG_PAUSE_AFTER_SECONDS or unknown >= UNKNOWN_COSTS_BEFORE_LONG_PAUSE:
        return last + LONG_PAUSE_SECONDS
    return last + FIRST_PAUSES_SECONDS[min(n, len(FIRST_PAUSES_SECONDS) - 1)]


def role_outlook(config: Any, store: Any, project_id: str, role: str) -> Dict[str, Any]:
    """{"usable": a model of this role is in use, "next_try_at": when a model that is out of use is asked again, or None}."""
    usable, times = False, []
    for model in config.get_role(role).enabled_route_chain():
        state = store.get_model_route_state(project_id, role, model.model_id)
        if not is_out_of_use(state):
            usable = True
            continue
        at = next_try_at(state)
        if at is not None:
            times.append(at)
    return {"usable": usable, "next_try_at": min(times) if times else None}
