"""Where Deciplain keeps what it needs about a project: in the owner's home folder, as ~/.claude and ~/.codex do, not in the project.

    ~/.deciplain/projects/<folder name>-<short hash of its path>/verification_contract.json   the rules of that project

A coding tool works in the project (a copy of it), so it cannot even see this place. Projects from before 0.1.0-rc.9 have the file in
their own folder, and it keeps working there. The signed permission names the hash of the file, so a changed one is noticed in both."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Union

CONTRACT_FILE = "verification_contract.json"
HOME_VARIABLE = "DECIPLAIN_HOME"


def deciplain_home() -> Path:
    given = os.environ.get(HOME_VARIABLE, "").strip()
    return Path(given) if given and Path(given).is_absolute() else Path.home() / ".deciplain"


def project_home(workspace: Union[str, Path]) -> Path:
    """Not created here. Two projects with the same folder name have different places."""
    real = Path(workspace).expanduser().resolve()
    shown = real.parent.name if real.name == "workspace" else real.name  # projects Deciplain makes itself live in <name>/workspace
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", shown).strip("_")[:60] or "project"
    return deciplain_home() / "projects" / f"{name}-{hashlib.sha256(os.fsencode(str(real))).hexdigest()[:8]}"


def contract_path(workspace: Union[str, Path]) -> Path:
    """The rules in force: those in Deciplain's own place, else the file in the project folder (whether or not it exists)."""
    own = project_home(workspace) / CONTRACT_FILE
    old = Path(workspace) / CONTRACT_FILE
    return own if own.exists() or own.is_symlink() or not (old.exists() or old.is_symlink()) else old


def write_contract(workspace: Union[str, Path], doc: Union[Dict[str, Any], bytes]) -> Path:
    data = doc if isinstance(doc, bytes) else (json.dumps(doc, indent=2) + "\n").encode("utf-8")
    place = project_home(workspace)
    place.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = place / f".{CONTRACT_FILE}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, place / CONTRACT_FILE)
    return place / CONTRACT_FILE
