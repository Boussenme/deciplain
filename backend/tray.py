"""Deciplain's small icon near the clock (Linux desktops with a system tray).

A little program of its own, started together with the window. The icon says whether work is running, waiting for the owner
or finished; a click opens the window; the menu can pause the work and quit. It holds no keys and no session: what it knows
and does goes through the launcher's socket (backend/tray_work.py), and opening the window goes through the launcher.
Without a tray, or without python3-dbus and python3-gi, there is simply no icon."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from backend.platform_support import LINUX, host_platform
from backend.platform_support.locks import lock_fd
from backend.platform_support.processes import command_of, detached_popen_kwargs, terminate_process

ROOT = Path(__file__).resolve().parent.parent
LOOK_EVERY_SECONDS = 4.0
GONE_AFTER_LOOKS = 3  # the server does not answer: Deciplain was stopped
WAIT_FOR_OLD_ICON_SECONDS = 25.0
LOCK_NAME = "tray.lock"

# One calm colour per state, shown as a dot on the logo. No dot: nothing is going on.
DOTS: Dict[str, Tuple[int, int, int]] = {
    "working": (143, 184, 255), "provider_busy": (190, 190, 200), "limit": (190, 190, 200), "no_internet": (190, 190, 200), "needs_you": (242, 192, 110),
    "finished": (134, 214, 170), "paused": (150, 150, 160),
}
_ORDER = ("needs_you", "working", "provider_busy", "limit", "no_internet", "paused", "finished", "idle")


@dataclass(frozen=True)
class Shown:
    state: str
    text: str
    lines: Tuple[str, ...] = ()
    can_pause: bool = False
    can_continue: bool = False
    works: bool = False


def _name(project: Dict[str, Any]) -> str:
    name = " ".join(str(project.get("name") or "").split()) or "Your project"
    return name if len(name) <= 40 else name[:39] + "…"


def line_for(project: Dict[str, Any]) -> str:
    name, total = _name(project), int(project.get("total") or 0)
    done = f" · {int(project.get('done') or 0)} of {total} tasks done" if total else ""
    state = project["state"]
    if state == "working":
        return f"{name}: " + (f"working{done}" if total else "making the plan")
    if state == "provider_busy":
        at = project.get("next_try_at_epoch")
        return f"{name}: the AI provider is busy" + (f", next try at {time.strftime('%H:%M', time.localtime(at))}" if at else "")
    if state == "no_internet":
        return f"{name}: no internet, goes on when it is back"
    if state == "limit":
        at = time.localtime(project.get("next_try_at_epoch") or 0)
        when = time.strftime("%H:%M" if at.tm_yday == time.localtime().tm_yday else "%a %H:%M", at)
        return f"{name}: your {project.get('tool') or 'coding tool'} limit is used up, goes on at {when}"
    return f"{name}: " + {"needs_you": "waiting for you", "paused": f"paused{done}", "finished": "finished"}[state]


def summary(projects: Sequence[Dict[str, Any]], finished_seen_at: float) -> Shown:
    """`finished_seen_at`: work that finished before this moment is old news."""
    shown = []
    for p in projects:
        new = p["state"] == "idle" and float(p.get("finished_at_epoch") or 0) > finished_seen_at
        shown.append({**p, "state": "finished"} if new else p)
    shown = sorted((p for p in shown if p["state"] != "idle"), key=lambda p: _ORDER.index(p["state"]))
    if not shown:
        return Shown("idle", "Nothing to do right now")
    lines = tuple(line_for(p) for p in shown[:5])
    works = any(p["state"] in ("working", "provider_busy", "limit", "no_internet") for p in shown)
    return Shown(shown[0]["state"], lines[0], lines, works, any(p.get("can_continue") for p in shown), works)


def menu_for(shown: Shown) -> List[Tuple[int, str, bool]]:
    """(number, text, can be clicked); an empty text is a line between groups."""
    items = [(10 + i, text, False) for i, text in enumerate(shown.lines or (shown.text,))]
    items += [(1, "", False), (2, "Open Deciplain", True)]
    if shown.can_pause:
        items.append((3, "Pause work", True))
    if shown.can_continue:
        items.append((4, "Continue work", True))
    return items + [(5, "", False), (6, "Stop the work and quit" if shown.works else "Quit", True)]


class Messages:
    """"Deciplain has a question" on the screen: once per question, and it stays until it is clicked, closed or answered.

    `put(title, text)` shows one and returns its number; `take_away(number)` removes it. What was already waiting when the
    window was opened is not announced: the owner is looking at it."""

    def __init__(self, put: Callable[[str, str], int], take_away: Callable[[int], None]) -> None:
        self.put, self.take_away = put, take_away
        self.first = True
        self.seen: Dict[str, str] = {}
        self.on_screen: Dict[str, int] = {}

    def look(self, projects: Sequence[Dict[str, Any]]) -> None:
        now = {str(p["project_id"]): p for p in projects if p.get("asks")}
        for pid in [pid for pid, key in self.seen.items() if pid not in now or now[pid]["ask_key"] != key]:
            self.seen.pop(pid)
            number = self.on_screen.pop(pid, None)
            if number is not None:
                self.take_away(number)
        for pid, p in now.items():
            if pid in self.seen:
                continue
            self.seen[pid] = p["ask_key"]
            if not self.first:
                self.on_screen[pid] = self.put(*message_for(p))
        self.first = False


def message_for(project: Dict[str, Any]) -> Tuple[str, str]:
    """The question itself is not shown here: the screen may be locked or shared."""
    if project["asks"] == "question":
        return "Deciplain has a question", f"{_name(project)} waits for your answer. One click is enough, then the work goes on."
    return "Deciplain needs your OK", f"{_name(project)} waits for your approval."


def draw_dot(rgba: bytes, size: int, colour: Optional[Tuple[int, int, int]]) -> bytes:
    """The picture as the tray wants it (ARGB), with a round dot in the lower right corner and a thin gap around it."""
    out = bytearray(len(rgba))
    r = size * 0.21
    cx = cy = size - r - 0.5
    for i in range(0, len(rgba), 4):
        red, green, blue, alpha = rgba[i:i + 4]
        if colour is not None:
            x, y = (i // 4) % size, (i // 4) // size
            far = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            alpha = int(alpha * min(1.0, max(0.0, far - r - size * 0.05)))
            cover = min(1.0, max(0.0, r + 0.5 - far))
            if cover > 0:
                red, green, blue, alpha = (*colour, int(255 * cover))
        out[i:i + 4] = bytes((alpha, red, green, blue))
    return bytes(out)


def pictures(state: str) -> List[Tuple[int, int, bytes]]:
    """Empty when the desktop's picture library is missing; the tray then shows the installed Deciplain icon by its name."""
    try:
        import gi  # type: ignore

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf  # type: ignore
    except (ImportError, ValueError):
        return []
    found = []
    for size in (24, 32, 48, 64):
        try:
            pic = GdkPixbuf.Pixbuf.new_from_file(str(ROOT / "brand" / "png" / "app-icon" / f"deciplain-{size}.png"))
        except Exception:  # noqa: BLE001  GLib.Error
            continue
        if not pic.get_has_alpha():
            pic = pic.add_alpha(False, 0, 0, 0)
        row, raw = pic.get_rowstride(), pic.get_pixels()
        rgba = b"".join(raw[y * row:y * row + size * 4] for y in range(size))
        found.append((size, size, draw_dot(rgba, size, DOTS.get(state))))
    return found


def window_process(state_root: Path) -> Optional[int]:
    """The browser process that shows Deciplain's window, by the lock Chromium keeps in Deciplain's own profile."""
    profile = Path(state_root) / "browser_profile"
    try:
        pid = int(os.readlink(profile / "SingletonLock").rpartition("-")[2])
    except (OSError, ValueError):
        return None
    return pid if f" --user-data-dir={profile} " in command_of(pid) + " " else None


class Actions:
    """What a click does. Every step that can take a moment runs outside the icon's own thread."""

    def __init__(self, state_root: Path, host: str, port: int) -> None:
        self.state_root, self.host, self.port = Path(state_root), host, int(port)

    def ask(self, op: str) -> Dict[str, Any]:
        from backend.orchestrator_server import launcher_socket_path, send_launcher_ipc_request

        res = send_launcher_ipc_request(launcher_socket_path(self.state_root), {"op": op}, timeout=15.0)
        if not res.get("ok"):
            raise RuntimeError(str(res.get("error") or op))
        return res

    def open(self, activation_token: str = "") -> None:
        from backend.desktop_focus import raise_window

        if window_process(self.state_root) is not None and raise_window():
            return
        env = {**os.environ, **({"XDG_ACTIVATION_TOKEN": activation_token} if activation_token else {})}
        subprocess.Popen(
            [sys.executable, "-m", "backend.orchestrator_launcher", "--state-root", str(self.state_root), "--host", self.host, "--port", str(self.port)],
            cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **detached_popen_kwargs())

    def quit(self) -> None:
        """The work first, then the window, then the server. A step that is running now is still finished and saved."""
        from backend.orchestrator_launcher import stop_verified_server

        self.ask("tray_stop")
        pid = window_process(self.state_root)
        if pid is not None:
            terminate_process(pid)
        stop_verified_server(state_root=self.state_root, host=self.host, port=self.port)


class Watcher(threading.Thread):
    """Asks the server how the work is going and carries out the clicks, one after the other."""

    def __init__(self, actions: Actions, show: Callable[[Shown], None], end: Callable[[], None], *, every: float = LOOK_EVERY_SECONDS,
                 tell: Callable[[Sequence[Dict[str, Any]]], None] = lambda projects: None) -> None:
        super().__init__(name="tray-watcher", daemon=True)
        self.actions, self.show, self.end, self.every = actions, show, end, every
        self.tell = tell
        self.finished_seen_at = time.time()
        self._wake = threading.Event()
        self._todo: List[Tuple[str, str]] = []
        self._code: Optional[str] = None
        self._missed = 0

    def click(self, what: str, token: str = "") -> None:
        self._todo.append((what, token))
        self._wake.set()

    def _do(self, what: str, token: str) -> bool:
        if what == "open":
            self.finished_seen_at = time.time()
            self.actions.open(token)
        elif what == "quit":
            self.actions.quit()
            return False
        else:
            self.actions.ask({"pause": "tray_pause", "continue": "tray_continue"}[what])
        return True

    def step(self) -> bool:
        """False when the icon has to go."""
        while self._todo:
            try:
                if not self._do(*self._todo.pop(0)):
                    return False
            except Exception as exc:  # noqa: BLE001  the icon stays, and the next look shows what is true
                sys.stderr.write(f"[tray] {type(exc).__name__}: {exc}\n")
        try:
            res = self.actions.ask("tray_look")
        except Exception:  # noqa: BLE001
            self._missed += 1
            return self._missed < GONE_AFTER_LOOKS
        self._missed = 0
        code = str(res.get("backend_code_fingerprint"))
        if self._code not in (None, code):
            return False  # Deciplain was updated; the new version brings its own icon
        self._code = code
        self.show(summary(res["projects"], self.finished_seen_at))
        self.tell(res["projects"])
        return True

    def run(self) -> None:
        while self.step():
            self._wake.wait(self.every)
            self._wake.clear()
        self.end()


def _only_one(state_root: Path, wait_seconds: float) -> Optional[int]:
    path = Path(state_root) / LOCK_NAME
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0), 0o600)
    end = time.monotonic() + wait_seconds
    while True:
        try:
            lock_fd(fd, blocking=False)
            return fd
        except BlockingIOError:
            if time.monotonic() >= end:
                os.close(fd)
                return None
            time.sleep(0.5)


def run_icon(actions: Actions) -> int:
    import dbus  # type: ignore
    import dbus.service  # type: ignore
    from dbus.mainloop.glib import DBusGMainLoop  # type: ignore
    from gi.repository import GLib  # type: ignore

    ITEM, MENU, PROPS, WATCHER = "org.kde.StatusNotifierItem", "com.canonical.dbusmenu", dbus.PROPERTIES_IFACE, "org.kde.StatusNotifierWatcher"
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    loop = GLib.MainLoop()

    class Menu(dbus.service.Object):
        def __init__(self) -> None:
            self.items, self.revision = menu_for(Shown("idle", "Starting…")), 1
            super().__init__(bus, "/MenuBar")

        def props(self, number: int) -> Any:
            for num, text, clickable in self.items:
                if num == number:
                    if not text:
                        return dbus.Dictionary({"type": "separator"}, signature="sv")
                    return dbus.Dictionary({"label": text.replace("_", "__"), "enabled": clickable, "visible": True}, signature="sv")
            return dbus.Dictionary({"children-display": "submenu"} if number == 0 else {}, signature="sv")

        def update(self, items: List[Tuple[int, str, bool]]) -> None:
            if items != self.items:
                self.items, self.revision = items, self.revision + 1
                self.LayoutUpdated(self.revision, 0)

        @dbus.service.method(MENU, in_signature="iias", out_signature="u(ia{sv}av)")
        def GetLayout(self, parent: int, depth: int, names: Any) -> Any:
            children = [] if int(parent) or int(depth) == 0 else [
                dbus.Struct((dbus.Int32(n), self.props(n), dbus.Array([], signature="v")), signature="ia{sv}av") for n, _, _ in self.items]
            return dbus.UInt32(self.revision), dbus.Struct((dbus.Int32(parent), self.props(int(parent)), dbus.Array(children, signature="v")), signature="ia{sv}av")

        @dbus.service.method(MENU, in_signature="aias", out_signature="a(ia{sv})")
        def GetGroupProperties(self, ids: Any, names: Any) -> Any:
            return dbus.Array([dbus.Struct((dbus.Int32(i), self.props(int(i))), signature="ia{sv}") for i in (ids or [n for n, _, _ in self.items])], signature="(ia{sv})")

        @dbus.service.method(MENU, in_signature="is", out_signature="v")
        def GetProperty(self, number: int, name: str) -> Any:
            return self.props(int(number)).get(str(name), "")

        @dbus.service.method(MENU, in_signature="isvu", out_signature="")
        def Event(self, number: int, event: str, data: Any, when: int) -> None:
            what = {2: "open", 3: "pause", 4: "continue", 6: "quit"}.get(int(number))
            if str(event) == "clicked" and what and any(n == int(number) for n, _, _ in self.items):
                watcher.click(what, item.take_token())

        @dbus.service.method(MENU, in_signature="a(isvu)", out_signature="ai")
        def EventGroup(self, events: Any) -> Any:
            for e in events:
                self.Event(*e)
            return dbus.Array([], signature="i")

        @dbus.service.method(MENU, in_signature="i", out_signature="b")
        def AboutToShow(self, number: int) -> bool:
            return False

        @dbus.service.method(MENU, in_signature="ai", out_signature="aiai")
        def AboutToShowGroup(self, ids: Any) -> Any:
            return dbus.Array([], signature="i"), dbus.Array([], signature="i")

        @dbus.service.signal(MENU, signature="ui")
        def LayoutUpdated(self, revision: int, parent: int) -> None: ...

        @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
        def Get(self, iface: str, name: str) -> Any:
            return self.GetAll(iface)[name]

        @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
        def GetAll(self, iface: str) -> Any:
            return dbus.Dictionary({"Version": dbus.UInt32(3), "Status": "normal", "TextDirection": "ltr",
                                    "IconThemePath": dbus.Array([], signature="s")}, signature="sv")

    class Item(dbus.service.Object):
        def __init__(self) -> None:
            self.shown, self.token, self.cache = Shown("idle", "Starting…"), "", {}
            super().__init__(bus, "/StatusNotifierItem")

        def take_token(self) -> str:
            token, self.token = self.token, ""
            return token

        def update(self, shown: Shown) -> bool:
            before, self.shown = self.shown, shown
            if before.state != shown.state:
                self.NewIcon()
                self.NewAttentionIcon()
                self.NewStatus(self.status())
            if before.text != shown.text or before.lines != shown.lines:
                self.NewToolTip()
            menu.update(menu_for(shown))
            return False

        def status(self) -> str:
            return "NeedsAttention" if self.shown.state == "needs_you" else "Active"

        def picture(self) -> Any:
            if self.shown.state not in self.cache:
                self.cache[self.shown.state] = dbus.Array(
                    [dbus.Struct((dbus.Int32(w), dbus.Int32(h), dbus.ByteArray(data)), signature="iiay") for w, h, data in pictures(self.shown.state)],
                    signature="(iiay)")
            return self.cache[self.shown.state]

        @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
        def Get(self, iface: str, name: str) -> Any:
            return self.GetAll(iface)[name]

        @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
        def GetAll(self, iface: str) -> Any:
            pics = self.picture()
            name = "" if pics else "deciplain"
            none = dbus.Array([], signature="(iiay)")
            return dbus.Dictionary({
                "Category": "ApplicationStatus", "Id": "deciplain", "Title": "Deciplain", "Status": self.status(), "WindowId": dbus.Int32(0),
                "IconName": name, "IconPixmap": pics, "AttentionIconName": name, "AttentionIconPixmap": pics, "AttentionMovieName": "",
                "OverlayIconName": "", "OverlayIconPixmap": none, "IconThemePath": "", "ItemIsMenu": False,
                "ToolTip": dbus.Struct(("deciplain", none, "Deciplain", "<br>".join(_plain(t) for t in (self.shown.lines or (self.shown.text,)))), signature="sa(iiay)ss"),
                "Menu": dbus.ObjectPath("/MenuBar"),
            }, signature="sv")

        @dbus.service.method(ITEM, in_signature="ii")
        def Activate(self, x: int, y: int) -> None:
            watcher.click("open", self.take_token())

        @dbus.service.method(ITEM, in_signature="ii")
        def SecondaryActivate(self, x: int, y: int) -> None:
            watcher.click("open", self.take_token())

        @dbus.service.method(ITEM, in_signature="ii")
        def ContextMenu(self, x: int, y: int) -> None: ...

        @dbus.service.method(ITEM, in_signature="is")
        def Scroll(self, delta: int, orientation: str) -> None: ...

        @dbus.service.method(ITEM, in_signature="s")
        def ProvideXdgActivationToken(self, token: str) -> None:
            self.token = str(token)

        @dbus.service.signal(ITEM)
        def NewIcon(self) -> None: ...

        @dbus.service.signal(ITEM)
        def NewAttentionIcon(self) -> None: ...

        @dbus.service.signal(ITEM)
        def NewToolTip(self) -> None: ...

        @dbus.service.signal(ITEM, signature="s")
        def NewStatus(self, status: str) -> None: ...

    NOTES, notes_at = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"
    tokens: Dict[int, str] = {}

    def put(title: str, text: str) -> int:
        hints = dbus.Dictionary({"desktop-entry": "luna-sol-orchestrator", "urgency": dbus.Byte(1)}, signature="sv")
        try:  # 0 = it stays until it is clicked, closed or answered
            return int(bus.call_blocking(NOTES, notes_at, NOTES, "Notify", "susssasa{sv}i", (
                "Deciplain", dbus.UInt32(0), "deciplain", title, _plain(text), ["default", "Open Deciplain", "open", "Open Deciplain"], hints, 0), timeout=5))
        except dbus.DBusException as exc:
            sys.stderr.write(f"[tray] {exc.get_dbus_name()}\n")
            return 0

    def take_away(number: int) -> None:
        if number:
            bus.call_async(NOTES, notes_at, NOTES, "CloseNotification", "u", (dbus.UInt32(number),), lambda *a: None, lambda exc: None)

    messages = Messages(put, take_away)

    def message_token(number: int, token: str) -> None:
        tokens[int(number)] = str(token)

    def message_clicked(number: int, action: str) -> None:
        token = tokens.pop(int(number), "")
        if int(number) in messages.on_screen.values():
            watcher.click("open", token)

    bus.add_signal_receiver(message_token, "ActivationToken", NOTES, path=notes_at)
    bus.add_signal_receiver(message_clicked, "ActionInvoked", NOTES, path=notes_at)
    menu, item = Menu(), Item()
    watcher = Watcher(actions, lambda shown: GLib.idle_add(item.update, shown), lambda: GLib.idle_add(loop.quit),
                      tell=lambda projects: GLib.idle_add(lambda: bool(messages.look(projects))))
    own_name = dbus.service.BusName(f"{ITEM}-{os.getpid()}-1", bus)

    def register(owner: str) -> None:
        if owner:  # also after the desktop's panel was restarted
            bus.call_async(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem", "s", (own_name.get_name(),),
                           lambda *a: None, lambda exc: sys.stderr.write(f"[tray] {exc.get_dbus_name()}\n"))

    bus.watch_name_owner(WATCHER, register)
    watcher.start()
    loop.run()
    return 0


def _plain(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def start_icon(state_root: Path, host: str, port: int) -> bool:
    """Called by the launcher after the window. Never stands in the way of opening Deciplain."""
    from integration.desktop_notifications import DesktopNotificationDispatcher

    if host_platform() != LINUX or not os.environ.get("DBUS_SESSION_BUS_ADDRESS") or not DesktopNotificationDispatcher()._is_enabled_env():
        return False
    try:
        subprocess.Popen([sys.executable, "-m", "backend.tray", "--state-root", str(state_root), "--host", host, "--port", str(port)],
                         cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True, **detached_popen_kwargs())
        return True
    except OSError:
        return False


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Deciplain's icon near the clock.")
    p.add_argument("--state-root", required=True)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    root = Path(a.state_root).expanduser().resolve()
    lock = _only_one(root, WAIT_FOR_OLD_ICON_SECONDS)
    if lock is None:
        return 0
    try:
        return run_icon(Actions(root, a.host, a.port))
    except ImportError as exc:
        sys.stderr.write(f"[tray] no icon: {exc}\n")
        return 0
    finally:
        os.close(lock)


if __name__ == "__main__":
    raise SystemExit(main())
