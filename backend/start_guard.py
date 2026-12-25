"""What the Windows shortcuts run: starts Deciplain and makes sure a failed start is never silent.

    pythonw.exe -I -X utf8 -m backend.start_guard

pythonw.exe has no console, so an error while Deciplain's own modules load would show nothing at all: the person
clicks and nothing happens. This module needs only the standard library. It notes each start in start.log, loads the
launcher (which reports its own errors in a dialog), and for anything the launcher cannot report it saves the reason in
start.log and shows a message that says where the file is.

start.log holds the versions of Deciplain, Windows and Python, the time of each start and error details. It never
holds keys, messages or project files."""
from __future__ import annotations

import datetime
import os
import platform
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Callable, List, Optional, Sequence, TextIO, Tuple

LOG_FILENAME = "start.log"
MAX_LOG_BYTES = 64 * 1024
TITLE = "Deciplain - Unable to Start"


def _log_folders() -> List[Path]:
    local = (os.environ.get("LOCALAPPDATA") or "").strip()
    return ([Path(local) / "Deciplain"] if local else []) + [Path(tempfile.gettempdir())]


def open_log() -> Tuple[Optional[TextIO], Optional[Path]]:
    """start.log, opened for adding; started afresh once it is large. (None, None) when no folder can be written."""
    for folder in _log_folders():
        path = folder / LOG_FILENAME
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if path.is_symlink():
                continue
            fresh = path.exists() and path.stat().st_size > MAX_LOG_BYTES
            return path.open("w" if fresh else "a", encoding="utf-8", errors="replace", buffering=1), path
        except OSError:
            continue
    return None, None


def _version() -> str:
    try:
        return (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown version"


def _show_message(text: str) -> None:
    if os.environ.get("LUNA_SOL_SUPPRESS_DESKTOP_DIALOG") == "1" or os.name != "nt":
        return
    try:  # pragma: no cover - Windows only
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10 | 0x40000)  # error, topmost
    except Exception:
        pass


def _launch(argv: Sequence[str]) -> int:
    from backend.orchestrator_launcher import main as launcher_main  # the whole application loads here

    return launcher_main(list(argv))


def main(argv: Optional[Sequence[str]] = None, *, launch: Callable[[Sequence[str]], int] = _launch,
         show: Callable[[str], None] = _show_message) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    log, path = open_log()

    def note(text: str) -> None:
        if log is not None:
            try:
                log.write(text.rstrip() + "\n")
            except (OSError, ValueError):
                pass

    note(f"--- {datetime.datetime.now().isoformat(timespec='seconds')} Deciplain {_version()}, {platform.platform()}, "
         f"{platform.machine()}, Python {platform.python_version()}")
    previous = sys.stderr
    try:
        if log is not None:
            import faulthandler

            faulthandler.enable(file=log)  # a crash inside a native library leaves its place in the log
            if sys.stderr is None:  # pythonw: the launcher's own error report goes to the log as well
                sys.stderr = log
        code = int(launch(args) or 0)
        note(f"start finished, exit code {code}")
        return code
    except SystemExit as exc:
        note(f"start ended, exit code {exc.code}")
        raise
    except BaseException as exc:
        note(traceback.format_exc())
        where = f"\n\nThe reason was saved in:\n{path}" if path is not None else ""
        show(f"Deciplain could not start ({type(exc).__name__}).{where}\n\n"
             "Please send this file with a problem report: https://deciplain.boussen.me/troubleshooting/")
        return 1
    finally:
        sys.stderr = previous
        if log is not None:
            import faulthandler

            faulthandler.disable()
            log.close()


if __name__ == "__main__":
    raise SystemExit(main())
