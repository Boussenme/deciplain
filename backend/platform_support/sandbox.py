"""Which isolation may run model-written code and external coding agents on this machine.

Linux: bubblewrap for both. Windows: an AppContainer inside a Job Object (`sandbox_windows`); macOS: Seatbelt
(`sandbox_macos`), for model-written code only. Coding agents stay refused on Windows and macOS until their sandbox is
tested with real agents on real computers. Every sandbox must pass its own isolation probe before anything runs in
it, and nothing ever runs without isolation."""
from __future__ import annotations

from backend.platform_support import LINUX, MACOS, WINDOWS, PlatformFeatureUnavailable, host_platform

CANDIDATE_CODE = "running model-written code"
EXTERNAL_AGENTS = "external coding agents"

_PLANNED = {"windows": "a Windows sandbox (AppContainer with a Job Object)", "macos": "a macOS sandbox (Seatbelt)",
            "other": "a sandbox for this system"}
_AGENTS_NOT_YET = ("Model-written code already runs in {native} here, but coding agents also need the internet and "
                   "their own sign-in files, and that sandbox has not been tested with real agents on a real computer "
                   "yet; until then they are refused, never run without isolation.")


def _native_module(plat: str):
    """The native sandbox module for model-written code on this system, or None where it cannot run."""
    if plat == WINDOWS:
        from backend.platform_support import sandbox_windows as mod
    elif plat == MACOS:
        from backend.platform_support import sandbox_macos as mod
    else:
        return None
    return mod if mod.available() else None


def isolation_backend(purpose: str) -> str:
    """The sandbox to use for `purpose` ('bubblewrap', 'appcontainer' or 'seatbelt'), or PlatformFeatureUnavailable.
    Callers still run that sandbox's isolation self-check before anything executes."""
    plat = host_platform()
    if plat == LINUX:
        return "bubblewrap"
    native = _native_module(plat)
    if purpose == CANDIDATE_CODE and native is not None:
        return native.NAME
    if purpose == EXTERNAL_AGENTS and native is not None:
        raise PlatformFeatureUnavailable(purpose, _AGENTS_NOT_YET.format(native=_PLANNED[plat]))
    raise PlatformFeatureUnavailable(
        purpose,
        f"It needs {_PLANNED[plat]} that passes Deciplain's isolation checks; until then it is refused, never run "
        "without isolation.",
    )


def candidate_sandbox_module():
    """The module that runs model-written code here: `run(binds, argv, timeout, chdir, env)`. Raises
    PlatformFeatureUnavailable where there is none."""
    name = isolation_backend(CANDIDATE_CODE)
    if name == "bubblewrap":
        from integration import candidate_sandbox

        return candidate_sandbox
    return _native_module(host_platform())


def is_native_sandbox(module) -> bool:
    """True only for Deciplain's own Windows and macOS sandbox modules (compared by identity, so that a replaced or
    mocked sandbox can never vouch for itself)."""
    from backend.platform_support import sandbox_macos, sandbox_windows

    return module is sandbox_windows or module is sandbox_macos


def unisolated_test_runs_allowed() -> bool:
    """Test harnesses may run stand-in agents without bubblewrap on Linux only; never on a platform without a sandbox."""
    return host_platform() == LINUX
