"""Which isolation may run model-written code and external coding agents on this machine.

Only bubblewrap on Linux exists today. On Windows and macOS both are refused until a native sandbox (AppContainer and
Job Objects; Seatbelt) is implemented and passes the same isolation checks. Nothing ever runs without isolation."""
from __future__ import annotations

from backend.platform_support import LINUX, PlatformFeatureUnavailable, host_platform

CANDIDATE_CODE = "running model-written code"
EXTERNAL_AGENTS = "external coding agents"

_PLANNED = {"windows": "a Windows sandbox (AppContainer with a Job Object)", "macos": "a macOS sandbox (Seatbelt)",
            "other": "a sandbox for this system"}


def isolation_backend(purpose: str) -> str:
    """The sandbox to use for `purpose` ('bubblewrap'), or PlatformFeatureUnavailable. Callers still run their own
    isolation self-check before anything executes."""
    plat = host_platform()
    if plat == LINUX:
        return "bubblewrap"
    raise PlatformFeatureUnavailable(
        purpose,
        f"It needs {_PLANNED[plat]} that passes Deciplain's isolation checks; until then it is refused, never run "
        "without isolation.",
    )


def unisolated_test_runs_allowed() -> bool:
    """Test harnesses may run stand-in agents without bubblewrap on Linux only; never on a platform without a sandbox."""
    return host_platform() == LINUX
