"""Settings of Deciplain's window that are not part of a project. At the moment: locking after a time without use (off at first)."""

from __future__ import annotations

import json
import os
from pathlib import Path

AUTO_LOCK_CHOICES_MINUTES = (0, 15, 60, 240)  # 0: never
_FILE = "window_settings.json"


def read_auto_lock_minutes(state_root: Path) -> int:
    try:
        minutes = json.loads((Path(state_root) / _FILE).read_text(encoding="utf-8")).get("auto_lock_minutes")
    except (OSError, ValueError, AttributeError):
        return 0
    return minutes if minutes in AUTO_LOCK_CHOICES_MINUTES else 0


def save_auto_lock_minutes(state_root: Path, minutes: int) -> None:
    if minutes not in AUTO_LOCK_CHOICES_MINUTES:
        raise ValueError("AUTO_LOCK_CHOICE_UNKNOWN")
    path = Path(state_root) / _FILE
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"auto_lock_minutes": minutes}, f)
    os.replace(tmp, path)
