"""A second coding tool starts its big task while the first one still builds the pages.

30 Dec 2026: the pages of a blog took 14 minutes, the automatic writer behind them 52, and it began only when the pages were finished. Of its
23 files, 20 had nothing to do with the pages. So it now writes these while the pages are being built, in a copy of its own.

Nothing of it goes into the project by itself. When the pages are finished, the second task gets its normal turn: the same tool goes on in the same
conversation, sees the real pages, brings both together, and then all checks run as always. A head start that fails costs nothing but its time."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from integration.file_content import FileContent, file_bytes, regular_file_path

MODE = "HEAD_START"  # how such a run is marked in the project's records
FOLDER = "head_start"

START_NOTE = (
    "\n\nYOU HAVE A HEAD START. The task this one depends on is being built by another coding tool at this moment, in a copy that you do not see. Afterwards you get a "
    "second run on the finished site, in this same conversation, to bring both together. So do now everything that does not need its files, completely and well:\n"
    "- Write your own parts in files of your own (the programs behind the site, the control page, their tests).\n"
    "- Leave what both of you would write to the second run: README.md, package.json, and files of the pages.\n"
    "- Where the order below says how something is stored (folders, file names, fields), keep to it exactly. Where it leaves that open, keep reading and writing of it in "
    "one small file of yours, because you will adapt it to the real files.\n"
    "- Try your parts with example files in a temporary folder. The site cannot be built yet; that is no fault of yours. Do not write pages or a replacement for the site.\n"
    "- End with a short list of what is still to be connected.\n"
    "The order the other tool works on, for your information only:\n---\n%s\n---"
)


def order_for_information(description: str) -> str:
    """The first task's description without the lines that are only for its designer."""
    return re.sub(r"(?im)^[\s*#-]*(?:photos?|photo style|compare with)[*\s]*:.*$\n?", "", description or "").strip()[:9000]


def connect_note(files: int, *, finished: bool, left_out: Sequence[str]) -> str:
    return (
        "This is the second run after your head start. The site you depend on is finished now and is in the workspace, made by another coding tool. "
        f"Your own {files} files are in the workspace too{'' if finished else ', but your first run was cut off, so look at what is still missing in them'}. "
        "Now make one thing of both: read the real files of the site first (its package.json, README.md, how the content is stored and read), adapt yours to them and not the other way "
        "round, and do everything you left open. "
        + (f"These files of yours were not taken, because the site has its own: {', '.join(left_out[:20])}. Put what yours needs into those of the site, and take nothing away. " if left_out else "")
        + "Then run the tests and the build, use your part as the owner would, and look at its pages. In the end everything in your task must work with the real site."
    )


def _place(state_dir: Path, task_id: str) -> Path:
    return Path(state_dir) / FOLDER / f"{re.sub(r'[^A-Za-z0-9_-]', '_', task_id)}.json"


def keep(state_dir: Path, task: Mapping[str, Any], files: Mapping[str, FileContent], *, finished: bool, run_id: str, began_with: Mapping[str, str] = {}) -> None:
    """Written down, so that turning the computer off loses nothing. `began_with`: the hashes of the project's files when it began."""
    at = _place(state_dir, task["task_id"])
    at.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = at.with_suffix(".new")
    new.write_text(json.dumps({"task_revision": int(task["task_revision"]), "scope_hash": str(task["scope_hash"]), "run_id": run_id,
                               "finished": finished, "files": dict(files),
                               "began_with": {rel: h for rel, h in began_with.items() if rel in files}}, ensure_ascii=False), encoding="utf-8")
    new.replace(at)


def take(state_dir: Path, task: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """The kept result. None when there is none or the task is a different one now."""
    try:
        kept = json.loads(_place(state_dir, task["task_id"]).read_text(encoding="utf-8"))
        right = kept["task_revision"] == int(task["task_revision"]) and kept["scope_hash"] == str(task["scope_hash"]) and isinstance(kept["files"], dict)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return kept if right and kept["files"] else None


def forget(state_dir: Path, task_id: str) -> None:
    """After the task's own run: from then on its files are kept as those of every task."""
    _place(state_dir, task_id).unlink(missing_ok=True)


def beside_the_site(files: Mapping[str, FileContent], workspace: Path, began_with: Mapping[str, str] = {}) -> Tuple[Dict[str, FileContent], List[str]]:
    """(what can be laid beside the finished site, what the other tool has made or changed in its own way)."""
    mine: Dict[str, FileContent] = {}
    theirs: List[str] = []
    for rel, text in sorted(files.items()):
        try:
            at = regular_file_path(workspace, rel)
            data = file_bytes(rel, text)
            if not at.exists() or at.read_bytes() == data or hashlib.sha256(at.read_bytes()).hexdigest() == began_with.get(rel):
                mine[rel] = text
                continue
        except (OSError, ValueError):
            pass
        theirs.append(rel)
    return mine, theirs


def left_in(staging: Path, workspace: Path, *, scope: Sequence[str], contract: Any, git_head: Optional[str]) -> Dict[str, FileContent]:
    """The files of a head start that was cut off with the computer: read from its copy, with the same checks as every run."""
    from integration.external_agent_controller import _hash_workspace_tree, collect_and_validate_staging_modifications

    if not Path(staging).is_dir():
        return {}
    now = _hash_workspace_tree(Path(workspace), exclude_paths=contract.exclude_paths)
    same = {rel: h for rel, h in _hash_workspace_tree(Path(staging), exclude_paths=contract.exclude_paths).items() if now.get(rel) == h}
    files, outside, _head, committed = collect_and_validate_staging_modifications(
        staging_dir=Path(staging), baseline_hashes=same, git_head_before=git_head, task_scope_paths=scope, contract=contract)
    return {} if outside or committed else dict(files)
