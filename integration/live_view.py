"""What is happening now in work that a chat started: who works on which task, the last steps, and the files so far.

Reads only what is already on record (tasks, requests, the coding tool's events) and the files on disk. A step is shown after
it happened; nothing is guessed. A coding tool works in a copy of the project (its staging folder), so its files are shown
from there while it works, and from the project's folder once a task has passed.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from integration.project_store import ProjectStateStore
from integration.role_names import ARCHITECT, GUIDE, with_public_names

TOOL_NAMES = {"codex": "Codex", "claude_code": "Claude Code", "antigravity": "Antigravity"}
MAX_STEPS = 8
MAX_FILES = 60
MAX_FILE_BYTES = 200_000
_MAX_WORDS = 240
_ACTIVE = ("IN_PROGRESS", "AWAITING_VERIFICATION", "NEEDS_CORRECTION")
_SKIPPED_DIRS = {"node_modules", "__pycache__", "venv"}
_BY_TURN = {
    "plan": "is making the task list", "plan_correction": "is correcting the task list", "oneshot": "is writing the code",
    "correction": "is correcting the code", "sol_review": "is checking the work", "post_execution_eval": "is checking what is still missing",
    "luna_relay": "is reading the finished work for the Architect",
}


def _epoch(utc: Any) -> float:
    try:
        return datetime.fromisoformat(str(utc).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _name(path: Any, root: str) -> str:
    p = str(path or "").replace("\\", "/")
    for start in (root, "/workspace"):
        if start and p.startswith(start.rstrip("/") + "/"):
            return p[len(start.rstrip("/")) + 1:]
    return p.rsplit("/", 1)[-1] if p.startswith("/") else p  # never an address outside the project


def _words(text: Any) -> str:
    t = re.sub(r"\s+", " ", with_public_names(str(text or ""))).strip()
    return t if len(t) <= _MAX_WORDS else t[: _MAX_WORDS - 1].rstrip() + "…"


def _steps_of(raw: Dict[str, Any], root: str) -> Iterator[Tuple[str, str]]:
    """(kind, text) of one event. Claude Code reports messages with parts, Codex items; other events carry no step."""
    message = raw.get("message")
    parts = message.get("content") if isinstance(message, dict) and raw.get("type") == "assistant" else None
    for part in parts if isinstance(parts, list) else ():
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text" and str(part.get("text") or "").strip():
            yield "says", _words(part["text"])
        elif part.get("type") == "tool_use":
            tool, given = str(part.get("name") or ""), part.get("input") if isinstance(part.get("input"), dict) else {}
            name = _name(given.get("file_path") or given.get("notebook_path"), root)
            if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit", "Read") and name:
                yield "does", f"{'Wrote' if tool == 'Write' else 'Read' if tool == 'Read' else 'Changed'} {name}"
            elif tool in ("Glob", "Grep", "LS"):
                yield "does", "Looked through the files"
            elif tool == "Bash":
                yield "does", "Ran a command"
            elif tool == "mcp__workshop__run":
                yield "does", _words(f"Ran: {given.get('command') or 'a command'}")
            elif tool == "mcp__workshop__look":
                pages = given.get("pages") if isinstance(given.get("pages"), list) else []
                yield "does", _words(f"Looked at its pages: {', '.join(str(p) for p in pages)}" if pages else "Looked at its pages")
    item = raw.get("item")
    if raw.get("type") == "item.completed" and isinstance(item, dict):
        if item.get("type") == "agent_message" and str(item.get("text") or "").strip():
            yield "says", _words(item["text"])
        elif item.get("type") == "command_execution":
            yield "does", "Ran a command"
        elif item.get("type") == "file_change":
            for change in item.get("changes") if isinstance(item.get("changes"), list) else ():
                if isinstance(change, dict) and _name(change.get("path"), root):
                    word = {"add": "Wrote", "delete": "Removed"}.get(str(change.get("kind")), "Changed")
                    yield "does", f"{word} {_name(change.get('path'), root)}"


def _last_steps(store: ProjectStateStore, run: Dict[str, Any]) -> List[Dict[str, str]]:
    steps: List[Dict[str, str]] = []
    for ev in store.list_external_agent_events(run["run_id"], last_steps=60):
        for kind, text in _steps_of(ev["raw_redacted"] if isinstance(ev["raw_redacted"], dict) else {}, str(run.get("staging_dir_path") or "")):
            if steps and steps[-1]["text"] == text:
                steps[-1]["at_utc"] = ev["created_at_utc"]
            else:
                steps.append({"at_utc": ev["created_at_utc"], "kind": kind, "text": text})
    return steps[-MAX_STEPS:]


def staging_folder(run: Optional[Dict[str, Any]], state_dir: Path) -> Optional[Path]:
    """The copy the coding tool works in; only inside this project's own state folder."""
    if not run or not run.get("staging_dir_path"):
        return None
    try:
        folder = Path(run["staging_dir_path"]).resolve(strict=True)
    except OSError:
        return None
    return folder if folder.is_dir() and folder.is_relative_to(Path(state_dir).resolve()) else None


def _written_since(folder: Path, since: float) -> List[str]:
    found: List[Tuple[float, str]] = []
    for cur, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in _SKIPPED_DIRS)
        for n in names:
            p = Path(cur) / n
            try:
                at = p.lstat().st_mtime
            except OSError:
                continue
            if not n.startswith(".") and not p.is_symlink() and at >= since:
                found.append((at, p.relative_to(folder).as_posix()))
    return [name for _, name in sorted(found)]


def _running(store: ProjectStateStore, project_id: str, tasks: Sequence[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    task = next((t for t in tasks if t["status"] in _ACTIVE), None)
    runs = store.list_external_agent_runs(project_id, task_id=task["task_id"]) if task else []
    return task, next((r for r in reversed(runs) if r["status"] == "RUNNING"), None)


def live_files(
    store: ProjectStateStore, project_id: str, tasks: Sequence[Dict[str, Any]], *, state_dir: Path, workspace: Path, finished_files: Sequence[str],
) -> Dict[str, Tuple[Path, bool]]:
    """name -> (folder it is read from, True when its task has passed). Only these files can be opened."""
    out = {name: (Path(workspace), True) for name in finished_files}
    _task, run = _running(store, project_id, tasks)
    folder = staging_folder(run, state_dir)
    if folder is not None:
        out.update({name: (folder, False) for name in _written_since(folder, _epoch(run["started_at_utc"]))})
    return out


def describe_now(store: ProjectStateStore, project_id: str, tasks: Sequence[Dict[str, Any]], files: Dict[str, Tuple[Path, bool]]) -> Dict[str, Any]:
    task, run = _running(store, project_id, tasks)
    out: Dict[str, Any] = {
        "task_id": task["task_id"] if task else None, "who": None, "model": None, "doing": None, "since_utc": None, "steps": [],
        "files": [{"path": n, "ready": ready} for n, (_f, ready) in list(files.items())[::-1][:MAX_FILES]],  # newest first
        "files_total": len(files),
    }
    beside = next((r for t in tasks if t is not task and t["status"] == "PENDING" for r in store.list_external_agent_runs(project_id, task_id=t["task_id"])
                   if r["status"] == "RUNNING"), None)  # a head start (integration/head_start.py)
    if beside is not None:
        out["also"] = {"who": TOOL_NAMES.get(beside["agent_kind"], beside["agent_kind"]), "since_utc": beside["started_at_utc"],
                       "title": next(t["title"] for t in tasks if t["task_id"] == beside["task_id"])}
    waiting = next((o for o in reversed(store.list_external_outcomes(project_id))
                    if o["outcome_status"] == "DISPATCH_PENDING" and o["details"].get("turn_type") != "conversation"), None)
    if run is not None:
        out.update(who=TOOL_NAMES.get(run["agent_kind"], run["agent_kind"]), doing="is writing the code",
                   model=run.get("reported_model_id") or store.external_agent_reported_model(run["run_id"]) or run.get("requested_model_id"),
                   since_utc=run["started_at_utc"], steps=_last_steps(store, run))
    elif waiting is not None:
        out.update(who=f"The {GUIDE if waiting['role'] == 'luna' else ARCHITECT}", since_utc=waiting["created_at_utc"], model=waiting["model_id"],
                   doing=_BY_TURN.get(str(waiting["details"].get("turn_type")), "is thinking"))
    elif task is not None:
        started = store.last_orchestrator_event_at(project_id, "PICTURES_STARTED", task["task_id"])
        if started and not any(r["started_at_utc"] > started for r in store.list_external_agent_runs(project_id, task_id=task["task_id"]) if r["started_at_utc"]):
            out.update(who="Deciplain", doing="is getting pictures and good examples for the pages", since_utc=started)
        else:
            out.update(who="Deciplain", doing="is testing the work", since_utc=task["updated_at_utc"])
    return out


def read_file(folder: Path, name: str) -> Dict[str, Any]:
    """The text of one listed file. Raises FileNotFoundError when it is gone or not a plain file inside `folder`."""
    root = Path(folder).resolve()
    p = root / name
    if p.is_symlink() or not p.resolve().is_relative_to(root) or not p.is_file():
        raise FileNotFoundError(name)
    with p.open("rb") as fh:
        raw = fh.read(MAX_FILE_BYTES + 1)
    if b"\0" in raw:
        return {"path": name, "text": None, "shortened": False}
    return {"path": name, "text": raw[:MAX_FILE_BYTES].decode("utf-8", "replace"), "shortened": len(raw) > MAX_FILE_BYTES}
