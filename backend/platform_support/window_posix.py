"""Owner-only activation for the native window on Linux and macOS."""
from __future__ import annotations

import os
import socket
import stat
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Full, Queue
from typing import Callable, Optional

from backend.platform_support.file_security import open_nofollow
from backend.platform_support.local_ipc import peer_credentials, private_socket_path
from backend.platform_support.locks import lock_fd


@dataclass(frozen=True)
class WindowHandle:
    path: Path
    origin: str


def _request(path: Path, command: bytes) -> bytes:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(0.3)
            conn.connect(str(path))
            if peer_credentials(conn)[1] != os.getuid():
                return b""
            conn.sendall(command)
            return conn.recv(128)
    except OSError:
        return b""


def find_window(state_root: Path) -> Optional[WindowHandle]:
    path = private_socket_path(state_root, "desktop.sock", create=False)
    reply = _request(path, b"?")
    if not reply:
        return None
    try:
        return WindowHandle(path, reply.decode("ascii"))
    except UnicodeError:
        return None


def window_is_ready(window: WindowHandle) -> bool:
    return _request(window.path, b"?") == window.origin.encode("ascii")


def window_starting(state_root: Path) -> bool:
    """The profile is held by a window, including one that is still starting its web view."""
    try:
        fd = open_nofollow(state_root / "desktop-window.lock", os.O_RDWR)
    except FileNotFoundError:
        return False
    try:
        try:
            lock_fd(fd, exclusive=True, blocking=False)
        except BlockingIOError:
            return True
        return False
    finally:
        os.close(fd)


def show_window(window: WindowHandle) -> bool:
    return _request(window.path, b"+") == b"ok"


def close_window(state_root: Path, wait_seconds: float = 10) -> bool:
    window = find_window(state_root)
    if window is None or _request(window.path, b"-") != b"ok":
        return False
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if not window_starting(state_root):
            return True
        time.sleep(0.05)
    raise TimeoutError(f"Deciplain's window did not close within {wait_seconds:.0f} seconds.")


class WindowControl:
    """Reserve the profile before opening it and publish the socket when the web view can load."""

    def __init__(self, state_root: Path, origin: str):
        state_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = state_root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("Deciplain's window needs a private state folder owned by this user.")
        self.path = private_socket_path(state_root, "desktop.sock")
        self.origin = origin.encode("ascii")
        self._lock: Optional[int] = open_nofollow(state_root / "desktop-window.lock", os.O_RDWR | os.O_CREAT)
        try:
            lock_fd(self._lock, exclusive=True, blocking=False)
        except BaseException:
            os.close(self._lock)
            self._lock = None
            raise
        self._server: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._closed = threading.Event()
        self._actions: Queue[bytes] = Queue(maxsize=8)

    def start(self) -> None:
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise PermissionError("Refusing to replace an unexpected desktop control socket.")
            self.path.unlink()

        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            server.bind(str(self.path))
            self._server = server
            os.chmod(self.path, 0o600)
            server.listen(8)
            server.settimeout(0.2)
            self._thread = threading.Thread(target=self._listen, args=(server,), daemon=True)
            self._thread.start()
        except BaseException:
            server.close()
            raise

    def _listen(self, server: socket.socket) -> None:
        while not self._closed.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(0.2)
                    if peer_credentials(conn)[1] != os.getuid():
                        continue
                    action = conn.recv(1)
                    if action == b"?":
                        conn.sendall(self.origin)
                    elif action in (b"+", b"-"):
                        self._actions.put_nowait(action)
                        conn.sendall(b"ok")
                except (OSError, Full):
                    continue

    def poll(self, on_show: Callable[[], None], on_close: Callable[[], None]) -> None:
        """Run a queued action on the UI thread."""
        try:
            action = self._actions.get_nowait()
        except Empty:
            return
        if action == b"+":
            on_show()
        elif action == b"-":
            on_close()

    def close(self) -> None:
        if self._lock is None:
            return
        self._closed.set()
        try:
            if self._server is not None:
                self._server.close()
                if self._thread is not None and self._thread.is_alive():
                    self._thread.join(0.5)
                self.path.unlink(missing_ok=True)
        finally:
            if self._lock is not None:
                os.close(self._lock)
                self._lock = None
