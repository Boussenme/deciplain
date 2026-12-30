"""What the Architect sees of a project when it plans: all files by name, and as many texts as fit.

It plans, the coding tool reads the files. Sending a whole website for "make the header blue" would cost a lot, and above a certain size
it was not possible at all."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Sequence

SHARE_FOR_NAMES = 0.6  # of the room; a longer list is shortened to folders
LONGEST_TEXT = 6000


def _size(item: Any) -> int:
    return len(json.dumps(item, sort_keys=True).encode("utf-8")) + 2


def _tells_most(item: Dict[str, Any]) -> tuple:
    """The README says what the project is, package files with what it is built, then the first pages and small files."""
    name = item["path"].rsplit("/", 1)[-1].lower()
    rank = (0 if name.startswith("readme") else 1 if name in ("package.json", "pyproject.toml", "requirements.txt") else 2 if name.split(".")[0] in ("page", "index", "layout", "app", "main")
            else 4 if "test" in item["path"].lower() or name.endswith((".json", ".svg", ".lock")) else 3)
    return rank, item["path"].count("/"), item["bytes"], item["path"]


def _as_folders(items: Sequence[Dict[str, Any]], depth: int) -> List[Dict[str, Any]]:
    folders: Dict[str, Dict[str, Any]] = {}
    out: List[Dict[str, Any]] = []
    for item in items:
        parts = item["path"].split("/")
        if len(parts) <= depth:
            out.append(item)
            continue
        folder = folders.setdefault("/".join(parts[:depth]) + "/", {"files": 0, "bytes": 0})
        folder["files"] += 1
        folder["bytes"] += item["bytes"]
    return out + [{"path": path, **sums} for path, sums in sorted(folders.items())]


def fit(inventory: List[Dict[str, Any]], *, room: int) -> List[Dict[str, Any]]:
    """The same list when it fits into `room` bytes. Files the owner named as context keep their whole text in any case."""
    if _size(inventory) <= room:
        return inventory
    named = [i for i in inventory if i["context_role"] == "read_only_context"]
    others = [i for i in inventory if i["context_role"] != "read_only_context"]
    room -= sum(_size(i) for i in named)
    names = [{"path": i["path"], "bytes": i["bytes"]} for i in others]
    depth = max((n["path"].count("/") for n in names), default=0)
    shown = names
    while _size(shown) > room * SHARE_FOR_NAMES and depth > 0:
        shown, depth = _as_folders(names, depth), depth - 1
    if _size(shown) > room * SHARE_FOR_NAMES:  # thousands of files in one folder
        keep = int(len(shown) * room * SHARE_FOR_NAMES / _size(shown)) if room > 0 else 0
        shown = [*shown[:keep], {"path": "(more)", "files": len(shown) - keep, "bytes": sum(i["bytes"] for i in shown[keep:])}]
    room -= _size(shown)
    texts: Dict[str, Dict[str, Any]] = {}
    for item in sorted(others, key=_tells_most):
        full = item if len(item["content"]) <= LONGEST_TEXT else {**item, "content": item["content"][:LONGEST_TEXT], "truncated": True}
        if _size(full) <= room:
            texts[item["path"]] = full
            room -= _size(full)
    listed = [texts.pop(n["path"], n) for n in shown]
    return sorted([*named, *listed, *texts.values()], key=lambda i: i["path"])
