"""Keeps the computer from falling asleep by itself while work is running. The owner can still put it to sleep, or close the lid.

Everything here is best effort: without a desktop, or when the system refuses, the work simply goes on without it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Optional

from backend.platform_support import LINUX, MACOS, WINDOWS, host_platform

APP = "Deciplain"
REASON = "Deciplain is working on your project"
WORK_IS_REAL_AFTER_SECONDS = 10.0  # a quick look for new work does not count


def _hold_linux() -> Optional[Callable[[], None]]:
    """Asks the desktop. The request ends with this connection, so a crash never leaves the computer awake."""
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return None
    import dbus  # type: ignore  # python3-dbus, which the keyring needs too

    bus = dbus.bus.BusConnection(dbus.bus.BusConnection.TYPE_SESSION)
    for name, path, iface, args in (
        ("org.freedesktop.PowerManagement.Inhibit", "/org/freedesktop/PowerManagement/Inhibit",
         "org.freedesktop.PowerManagement.Inhibit", (APP, REASON)),
        ("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
         (APP, dbus.UInt32(0), REASON, dbus.UInt32(4))),  # 4: do not suspend; the screen may still turn off
    ):
        try:
            if not bus.name_has_owner(name):
                continue
            bus.call_blocking(name, path, iface, "Inhibit", None, args, timeout=5.0)
            return bus.close
        except dbus.DBusException:
            continue
    bus.close()
    return None


def _hold_macos() -> Optional[Callable[[], None]]:
    tool = shutil.which("caffeinate")
    if not tool:
        return None
    proc = subprocess.Popen([tool, "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def end() -> None:
        proc.terminate()
        proc.wait(timeout=5)

    return end


def _hold_windows() -> Optional[Callable[[], None]]:
    import ctypes

    set_state = ctypes.windll.kernel32.SetThreadExecutionState  # type: ignore[attr-defined]
    if not set_state(0x80000000 | 0x00000001):  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED, for as long as this thread lives
        return None
    return lambda: set_state(0x80000000)


_HOLD = {LINUX: _hold_linux, MACOS: _hold_macos, WINDOWS: _hold_windows}


class KeepAwake:
    """`hold()` while work may be running, `release()` when there is none. One thread of its own talks to the system."""

    def __init__(self, hold: Optional[Callable[[], Optional[Callable[[], None]]]] = None, *, after_seconds: float = WORK_IS_REAL_AFTER_SECONDS) -> None:
        self._hold = hold or _HOLD.get(host_platform())
        self._after = after_seconds
        self._wanted_since: Optional[float] = None
        self._closed = False
        self._changed = threading.Condition()
        self._thread: Optional[threading.Thread] = None
        self.active = False

    def hold(self) -> None:
        with self._changed:
            if self._hold is None or self._closed or self._wanted_since is not None:
                return
            self._wanted_since = time.monotonic()
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="keep-awake", daemon=True)
                self._thread.start()
            self._changed.notify()

    def release(self) -> None:
        with self._changed:
            self._wanted_since = None
            self._changed.notify()

    def close(self) -> None:
        with self._changed:
            self._closed, self._wanted_since = True, None
            self._changed.notify()
            thread = self._thread
        if thread is not None:
            thread.join(timeout=5.0)

    def _run(self) -> None:
        end: Any = None
        while True:
            with self._changed:
                while True:
                    since = self._wanted_since
                    left = None if since is None else since + self._after - time.monotonic()
                    if since is None and (self.active or self._closed) or left is not None and left <= 0 and not self.active:
                        break
                    self._changed.wait(left if left is not None and left > 0 else None)
                want, closing = since is not None, self._closed
            try:
                if want:
                    end = self._hold()  # type: ignore[misc]
                elif end is not None:
                    end()
                    end = None
            except Exception:  # noqa: BLE001  the work matters more than the computer staying awake
                end = None
            self.active = want
            if closing and not want:
                return
