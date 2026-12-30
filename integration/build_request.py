"""The "Build this" button: what a project still needs before work can start, and the owner's request to build one text.

A request is recorded from the owner's own confirmation, a single-use step-up for exactly this text (the button), or from the
owner's own chat message in a project that may be changed (backend/chat_build_start.py). It says WHAT to build. What may be changed stays in
the workspace's verification contract, and what may run stays in the owner-signed project policy.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from integration.chat_build import RUN_KEY, open_runs
from integration.project_store import ProjectStateStore
from integration.project_verifier import ProjectVerificationContract
from integration.deciplain_home import CONTRACT_FILE, contract_path
from integration.web_build import PACKAGES, WEB_DIR, find_node
from integration.work_backlog import ACTIVE_WORK_ITEM_STATUSES, MAX_OBJECTIVE_CHARS, WorkBacklog, sanitize_intake_text

APPROVE_BUILD_ACTION = "approve_build_request"
OWNER_TESTS_DIR = "tests"  # the owner's tests; never writable for a model
DEFAULT_SOURCE_DIR = "src/"
MAX_ENTRIES = 3000
MAX_SUGGESTED_PATHS = 12

_SKIPPED_DIRS = frozenset({"node_modules", "venv", "env", "__pycache__", "dist", "build", "target", "vendor", "site-packages"})
_CODE_SUFFIXES = frozenset({
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".html", ".css", ".scss", ".vue", ".svelte", ".go", ".rs", ".java", ".kt", ".c",
    ".h", ".cpp", ".cs", ".php", ".rb", ".swift", ".sh", ".sql",
})


class BuildRequestError(Exception):
    """A request that cannot be recorded. `message` is written for the owner."""

    def __init__(self, code: str, message: str, *, http_status: int = 409) -> None:
        super().__init__(f"{code}: {message}")
        self.http_status = http_status


def build_text(raw: str) -> Tuple[str, str]:
    """The cleaned text and its SHA-256. The owner's confirmation names this hash, so it covers exactly this text."""
    text, truncated = sanitize_intake_text(raw)
    if not text:
        raise BuildRequestError("EMPTY_BUILD_REQUEST", "Write what you want to build.", http_status=400)
    if truncated:
        raise BuildRequestError("BUILD_REQUEST_TOO_LONG", f"Use at most {MAX_OBJECTIVE_CHARS} characters.", http_status=400)
    return text, hashlib.sha256(raw.encode("utf-8")).hexdigest()


def inspect_folder(workspace: Path) -> Dict[str, Any]:
    """Names only, never contents: is the folder empty, does it have Python tests, which folders hold code."""
    root = Path(workspace)
    seen = 0
    files = 0
    owner_tests = has_code = False
    suggested: List[str] = []
    top_files: List[str] = []
    try:
        top = sorted(os.scandir(root), key=lambda e: e.name)
    except OSError:
        top = []
    for entry in top:
        if entry.name.startswith(".") or entry.is_symlink() or entry.name == CONTRACT_FILE:
            continue
        if entry.is_file(follow_symlinks=False):
            files += 1
            if Path(entry.name).suffix.lower() in _CODE_SUFFIXES:
                has_code = True
                top_files.append(entry.name)
            continue
        if not entry.is_dir(follow_symlinks=False) or entry.name.lower() in _SKIPPED_DIRS:
            continue
        code_here = False
        for cur, dirs, names in os.walk(entry.path, followlinks=False):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in _SKIPPED_DIRS]
            for n in names:
                seen += 1
                files += 1
                if Path(n).suffix.lower() in _CODE_SUFFIXES:
                    code_here = True
                if entry.name.lower() == OWNER_TESTS_DIR and n.startswith("test") and n.endswith(".py"):
                    owner_tests = True
            if seen > MAX_ENTRIES:
                break
        if entry.name.lower() == OWNER_TESTS_DIR:
            continue
        if code_here:
            has_code = True
            suggested.append(entry.name + "/")
    paths = (suggested + top_files)[:MAX_SUGGESTED_PATHS] or [*([f"{WEB_DIR}/"] if files == 0 and find_node() is not None else []), DEFAULT_SOURCE_DIR]
    # New tests go where everybody looks for them. A folder with that name that is there already is the owner's.
    checks = next(d for d in (OWNER_TESTS_DIR, "checks", "deciplain_checks") if d == "deciplain_checks" or not (root / d).exists()) + "/"
    return {
        "folder_empty": files == 0,
        "has_code": has_code,
        "has_python_tests": owner_tests,
        "has_javascript_project": (root / "package.json").is_file(),
        "suggested_write_paths": paths,
        "new_tests_dir": checks,
    }


def contract_summary(workspace: Path) -> Optional[Dict[str, Any]]:
    """What the workspace's contract allows, or None without one. An unreadable contract is said, never replaced."""
    path = contract_path(workspace)
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file():
        return {"valid": False, "allowed_write_paths": [], "test_commands": []}
    try:
        c = ProjectVerificationContract.from_json_file(path)
    except Exception:  # noqa: BLE001 - any unreadable contract is shown the same way
        return {"valid": False, "allowed_write_paths": [], "test_commands": []}
    return {"valid": True, "allowed_write_paths": list(c.allowed_write_paths), "test_commands": [" ".join(cmd) for cmd in c.test_commands],
            "web_packages": PACKAGES in c.permitted_capabilities}


def model_written_test_rules(checks_dir: str, *, packages: bool = False) -> List[str]:
    """Acceptance criteria for a project without tests of its own. `packages`: a web project may use npm packages, and its
    build is the check. Otherwise each task has to bring the tests for what it adds."""
    if packages:
        return [
            "A web project lives in web/ (web/package.json). After every task Deciplain installs its packages from the public npm registry and "
            "runs \"npm run build\", and \"npm test\" if there is one. The build itself has no internet (no fonts or data loaded while building). "
            "It has to make plain files, for Next.js with output: \"export\", so that Deciplain can open the result for the owner.",
            f"If there is Python code, it uses the standard library and comes with unittest files named test_*.py directly in {checks_dir}.",
        ]
    return [
        f"This project has no tests written by the owner. Every task must create or extend a Python unittest file named "
        f"test_*.py directly in {checks_dir} that checks what the task adds, and must list {checks_dir} in its scope_paths.",
        "Code and tests run with Python's standard library only, without internet access. Do not import packages that need "
        "installing. Check HTML, CSS and JavaScript files by reading them in a Python test.",
    ]


def starter_contract(
    *, project_name: str, write_paths: List[str], new_tests_dir: Optional[str], test_command: Optional[List[str]] = None, packages: bool = False,
) -> Dict[str, Any]:
    """The rules of a project that has none yet. `new_tests_dir`: where the Architect writes the tests, if the owner has none."""
    if new_tests_dir is not None:
        test_command = ["python3", "-m", "unittest", "discover", "-s", new_tests_dir.rstrip("/"), "-v"]
    return {
        "project_name": project_name,
        "allowed_write_paths": list(dict.fromkeys([*([f"{WEB_DIR}/"] if packages else []), *write_paths, *([new_tests_dir] if new_tests_dir else [])])),
        "forbidden_paths": [*([f"{OWNER_TESTS_DIR}/"] if new_tests_dir != f"{OWNER_TESTS_DIR}/" else []), CONTRACT_FILE, "FROZEN_MODEL_SELECTION_MANIFEST.json"],
        "acceptance_criteria": [
            "Modify only files inside owner-approved allowed_write_paths.",
            "All deterministic verification tests must pass with zero regressions.",
            *(model_written_test_rules(new_tests_dir, packages=packages) if new_tests_dir else []),
        ],
        "test_commands": [test_command or ["python3", "-m", "unittest", "discover", "-s", OWNER_TESTS_DIR, "-v"]],
        "regression_commands": [],
        "command_timeout_seconds": 60,
        "verify_freeze_manifest_on_promote": False,
        **({"permitted_capabilities": ["network", PACKAGES]} if packages else {}),
    }


def record_build_request(
    store: ProjectStateStore, *, project_id: str, text: str, text_sha256: str, actor: str, provenance: str = "OWNER_BUILD_BUTTON"
) -> Dict[str, Any]:
    """Records the confirmed text as the project's first objective, or as the next item of its queue."""
    proj = store.get_project(project_id)
    if proj is None:
        raise BuildRequestError("PROJECT_NOT_FOUND", "This project is not set up yet.", http_status=404)
    if store.get_active_global_rejection_hold(project_id) is not None:
        raise BuildRequestError("PROJECT_ON_HOLD", "This project is on hold. Answer the open question first.")
    backlog = WorkBacklog(store)
    items = backlog.list(project_id)
    # A first request that is being planned right now is never overwritten: the next one waits behind it.
    first_is_open = proj.get("status") != "HALTED_ESCALATED" and str(proj.get("objective") or "").strip() not in ("", text) \
        and any(not m["metadata"][RUN_KEY].get("work_item_id") for m in open_runs(store, project_id))
    if int(proj.get("plan_revision") or 0) == 0 and not store.list_tasks(project_id) and not items and not first_is_open:
        store.update_project_objective(project_id, text)
        return {"recorded_as": "objective", "work_item_id": None}
    ref = f"build:{text_sha256[:32]}"
    same = [i for i in items if i["source"] == "chat" and str(i["source_ref"]).startswith(ref)]
    for i in same:
        if i["status"] in ACTIVE_WORK_ITEM_STATUSES:
            return {"recorded_as": "already_queued", "work_item_id": i["work_item_id"]}
    res = backlog.enqueue(
        project_id=project_id, source="chat", source_ref=f"{ref}:{len(same) + 1}", title=text.splitlines()[0][:120], objective_text=text,
        approval={"provenance": provenance, "actor": actor, "text_sha256": text_sha256},
    )
    return {"recorded_as": "queued", "work_item_id": res["work_item"]["work_item_id"]}
