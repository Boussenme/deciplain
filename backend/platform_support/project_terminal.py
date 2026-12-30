"""Owner-only interactive terminal sessions (the POSIX PTY platform adapter).

The owner's shell has the normal permissions of the local account. It is separate
from the coding-agent sandbox. Terminal input/output is held only in bounded memory.
"""
from __future__ import annotations

import base64
import errno
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
from typing import Callable, Optional

from backend.platform_support import LINUX, MACOS, host_platform


MAX_SESSIONS = 8
MAX_OWNER_SESSIONS = 4
MAX_OUTPUT_BYTES = 1024 * 1024
MAX_READ_BYTES = 64 * 1024
MAX_PENDING_INPUT_BYTES = 256 * 1024
IDLE_SECONDS = 10 * 60
EXIT_RETENTION_SECONDS = 60

# A fresh subprocess can safely establish a controlling terminal. Using preexec_fn
# or pty.fork in the threaded API server would run Python after fork in the server.
_CHILD_SETUP = """
import fcntl, os, sys, termios
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
os.tcsetpgrp(0, os.getpgrp())
os.execv(sys.argv[1], [sys.argv[1], '-i'])
"""


class TerminalError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _shell_environment() -> dict[str, str]:
    # Do not give the owner's shell the API server's provider credentials or
    # internal authorization environment. The shell can load the owner's own rc.
    keep = {"HOME", "USER", "LOGNAME", "SHELL", "PATH", "LANG", "LANGUAGE",
            "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME",
            "XDG_DATA_HOME", "XDG_CACHE_HOME", "DBUS_SESSION_BUS_ADDRESS",
            "SSH_AUTH_SOCK", "TMPDIR"}
    env = {k: v for k, v in os.environ.items() if k in keep or k.startswith("LC_")}
    env.setdefault("HOME", str(Path.home()))
    env.setdefault("PATH", os.defpath)
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    return env


def _terminal_shell(env: dict[str, str]) -> str:
    import pwd

    configured = env.get("SHELL") or pwd.getpwuid(os.getuid()).pw_shell
    if configured and Path(configured).is_absolute() and os.access(configured, os.X_OK):
        return configured
    return "/bin/sh"


def _resize_fd(fd: int, cols: int, rows: int) -> None:
    import fcntl
    import struct
    import termios

    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


class TerminalSession:
    def __init__(self, *, owner: str, session_id: str, project_id: str, cwd: Path,
                 session_active: Callable[[], bool], cols: int, rows: int):
        import pty

        self.id = "term_" + secrets.token_urlsafe(24)
        self.owner = owner
        self.session_id = session_id
        self.project_id = project_id
        self.cwd = cwd
        self._session_active = session_active
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._buffer = bytearray()
        self._input = bytearray()
        self._base_offset = 0
        self._last_contact = time.monotonic()
        self._ended_at: Optional[float] = None
        self._exit_code: Optional[int] = None

        master, slave = pty.openpty()
        try:
            _resize_fd(slave, cols, rows)
            os.set_blocking(master, False)
            env = _shell_environment()
            shell = _terminal_shell(env)
            self._process = subprocess.Popen(
                [sys.executable, "-I", "-c", _CHILD_SETUP, shell],
                cwd=str(cwd), env=env, stdin=slave, stdout=slave, stderr=slave,
                close_fds=True, start_new_session=True,
            )
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        self._fd: Optional[int] = master
        self._thread = threading.Thread(target=self._run, name=f"owner-{self.id}", daemon=True)
        try:
            self._thread.start()
        except RuntimeError:
            self._terminate()
            raise

    def _append_output(self, value: bytes) -> None:
        with self._lock:
            self._buffer.extend(value)
            discard = len(self._buffer) - MAX_OUTPUT_BYTES
            if discard > 0:
                del self._buffer[:discard]
                self._base_offset += discard

    def read(self, offset: int) -> dict:
        with self._lock:
            self._last_contact = time.monotonic()
            end = self._base_offset + len(self._buffer)
            if offset > end:
                raise TerminalError(400, "TERMINAL_OFFSET_INVALID: output offset exceeds available output.")
            start = max(offset, self._base_offset)
            finish = min(end, start + MAX_READ_BYTES)
            data = self._buffer[start - self._base_offset:finish - self._base_offset]
            exited = self._ended_at is not None and finish == end
            return {"data": base64.b64encode(data).decode("ascii"), "next_offset": finish,
                    "exited": exited, "exit_code": self._exit_code if exited else None,
                    "truncated": offset < self._base_offset}

    def write(self, data: str) -> None:
        try:
            encoded = data.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise TerminalError(400, "TERMINAL_INPUT_INVALID: input is not valid UTF-8.") from exc
        with self._lock:
            self._require_open()
            if len(self._input) + len(encoded) > MAX_PENDING_INPUT_BYTES:
                raise TerminalError(429, "TERMINAL_INPUT_BUSY: wait for the terminal to accept queued input.")
            self._input.extend(encoded)
            self._last_contact = time.monotonic()

    def resize(self, cols: int, rows: int) -> None:
        with self._lock:
            self._require_open()
            try:
                _resize_fd(self._fd, cols, rows)
            except OSError as exc:
                raise TerminalError(409, "TERMINAL_CLOSED: shell is no longer running.") from exc
            self._last_contact = time.monotonic()

    def _require_open(self) -> None:
        if self._fd is None or self._stop.is_set() or self._ended_at is not None:
            raise TerminalError(409, "TERMINAL_CLOSED: shell is no longer running.")

    def expired(self, now: float) -> bool:
        with self._lock:
            return self._ended_at is not None and now - max(self._ended_at, self._last_contact) > EXIT_RETENTION_SECONDS

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)

    def _terminate(self) -> None:
        # Stop an active job while the shell can still reap it. Closing the
        # controlling PTY also sends SIGHUP to the foreground process group.
        with self._lock:
            fd, self._fd = self._fd, None
            self._input.clear()
        if fd is not None:
            try:
                foreground = os.tcgetpgrp(fd)
                if foreground > 0 and foreground != self._process.pid:
                    os.killpg(foreground, signal.SIGHUP)
                    deadline = time.monotonic() + 0.25
                    while time.monotonic() < deadline and os.tcgetpgrp(fd) == foreground:
                        time.sleep(0.025)
                    # Some programs ignore SIGHUP. The group still controls this
                    # PTY, so terminate it before disconnecting the shell.
                    if os.tcgetpgrp(fd) == foreground:
                        os.killpg(foreground, signal.SIGKILL)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass
        if self._process.poll() is None:
            try:
                os.killpg(self._process.pid, signal.SIGHUP)
            except ProcessLookupError:
                pass
            try:
                self._process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self._process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self._process.wait()
        with self._lock:
            self._exit_code = self._process.returncode
            self._ended_at = time.monotonic()

    def _run(self) -> None:
        import select

        fd = self._fd
        next_auth_check = 0.0
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                with self._lock:
                    idle = now - self._last_contact > IDLE_SECONDS
                    has_input = bool(self._input)
                if idle:
                    break
                if now >= next_auth_check:
                    # Passive validation respects the owner's lock, browser key
                    # revocation, and both idle and absolute authentication TTLs.
                    if not self._session_active():
                        break
                    next_auth_check = now + 1.0
                readable, writable, _ = select.select([fd], [fd] if has_input else [], [], 0.1)
                if readable:
                    try:
                        data = os.read(fd, MAX_READ_BYTES)
                    except BlockingIOError:
                        data = None
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                        break  # Linux signals PTY EOF with EIO.
                    if data == b"":
                        break
                    if data:
                        self._append_output(data)
                if writable:
                    with self._lock:
                        if self._input:
                            try:
                                count = os.write(fd, self._input)
                            except BlockingIOError:
                                count = 0
                            del self._input[:count]
                if not readable and self._process.poll() is not None:
                    break
        except Exception:
            # The terminal may disappear concurrently (including project removal,
            # revoked authorization, and PTY failure). Do not log terminal data.
            pass
        finally:
            self._terminate()


class ProjectTerminalManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, TerminalSession] = {}
        self._shutdown = False

    def _prune(self) -> None:
        now = time.monotonic()
        for key in list(self._sessions):
            if self._sessions[key].expired(now):
                del self._sessions[key]

    def start(self, *, owner: str, session_id: str, project_id: str, cwd: Path,
              session_active: Callable[[], bool], cols: int, rows: int) -> TerminalSession:
        if host_platform() not in (LINUX, MACOS):
            raise TerminalError(501, "TERMINAL_UNSUPPORTED: integrated terminal is available on Linux and macOS.")
        try:
            if cwd.resolve(strict=True) != cwd or not cwd.is_dir():
                raise TerminalError(409, "TERMINAL_FOLDER_UNAVAILABLE: the registered project folder has changed.")
        except OSError as exc:
            raise TerminalError(409, "TERMINAL_FOLDER_UNAVAILABLE: the registered project folder is unavailable.") from exc
        with self._lock:
            self._prune()
            if self._shutdown:
                raise TerminalError(503, "TERMINAL_SHUTTING_DOWN: Deciplain is shutting down.")
            if len(self._sessions) >= MAX_SESSIONS or sum(s.owner == owner for s in self._sessions.values()) >= MAX_OWNER_SESSIONS:
                raise TerminalError(429, "TERMINAL_SESSION_LIMIT: close an existing terminal first.")
            if not session_active():
                raise TerminalError(401, "OWNER_SESSION_REQUIRED: unlock Deciplain locally.")
            try:
                terminal = TerminalSession(owner=owner, session_id=session_id, project_id=project_id, cwd=cwd,
                                           session_active=session_active, cols=cols, rows=rows)
            except (OSError, ValueError, RuntimeError) as exc:
                raise TerminalError(503, "TERMINAL_START_FAILED: unable to start the local shell.") from exc
            self._sessions[terminal.id] = terminal
            return terminal

    def get(self, *, terminal_id: str, owner: str, session_id: str, project_id: str, cwd: Path) -> TerminalSession:
        with self._lock:
            self._prune()
            session = self._sessions.get(terminal_id)
            if (session is None or session.owner != owner or session.session_id != session_id
                    or session.project_id != project_id or session.cwd != cwd):
                raise TerminalError(404, "TERMINAL_NOT_FOUND: no terminal for this project and browser session.")
            return session

    def close(self, session: TerminalSession) -> None:
        with self._lock:
            self._sessions.pop(session.id, None)
        session.close()

    def close_owner(self, owner: str) -> None:
        with self._lock:
            sessions = [session for session in self._sessions.values() if session.owner == owner]
            for session in sessions:
                del self._sessions[session.id]
        self._close_many(sessions)

    def close_all(self) -> None:
        with self._lock:
            self._shutdown = True
            sessions = list(self._sessions.values())
            self._sessions.clear()
        self._close_many(sessions)

    @staticmethod
    def _close_many(sessions: list[TerminalSession]) -> None:
        for session in sessions:
            session._stop.set()
        for session in sessions:
            session.close()
