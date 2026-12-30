"""Pictures of well-known real websites of the same kind, to learn from and to judge against.

The plan names them ("Compare with: https://..."). Each is opened once in a browser that is closed off: no profile, no files, and no network of its own.
It reaches the internet only through a small door in this program, which opens nothing but https on public addresses, so a page can reach neither
this computer nor the home network. The pictures stay in the cache of this computer and never become part of a project."""

from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import select
import shlex
import shutil
import socket
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, List, Optional, Tuple
from urllib.parse import urlsplit

MOST_SITES, MOST_TRIED, KEEP_DAYS, SECONDS, MOST_BYTES = 3, 8, 14, 45, 80_000_000
_LINE = re.compile(r"(?im)^[\s*#-]*compare with[*\s]*:[*\s]*(.+)$")
# Advertising and measuring only make the page slower. A site that wants to check for robots is left out; the check is not worked around.
_LEFT_OUT = re.compile(r"(?i)(?:^|\.)(?:doubleclick\.net|googlesyndication\.com|google-analytics\.com|googletagmanager\.com|analytics\.google\.com|adservice\.google\.com|"
                       r"facebook\.net|hotjar\.com|clarity\.ms|criteo\.com|taboola\.com|outbrain\.com|amazon-adsystem\.com)$")
_ROBOT_CHECK = re.compile(r"(?i)^(?:challenges\.cloudflare\.com|.*captcha-delivery\.com|.*\.hcaptcha\.com|.*px-cloud\.net)$")
_NOTHING_TO_SEE = 45_000  # bytes of a picture that is only one colour or a short message


def named(description: str) -> List[str]:
    """Only the home pages, by their name: nothing a plan writes can ask for more."""
    out = []
    for line in _LINE.findall(description or ""):
        for raw in re.findall(r"https?://[^\s,;)>\]]+", line):
            try:
                host = (urlsplit(raw).hostname or "").lower()
            except ValueError:
                continue
            if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", host):
                out.append(f"https://{host}/")
    return list(dict.fromkeys(out))[:MOST_TRIED]


def public_address(host: str) -> Optional[str]:
    """An address of this name on the open internet; None when any of its addresses is not."""
    try:
        found = {row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        if found and all(ipaddress.ip_address(a).is_global and not ipaddress.ip_address(a).is_multicast for a in found):
            return sorted(found, key=lambda a: ":" in a)[0]
    except (OSError, ValueError):
        pass
    return None


class Door:
    """Takes CONNECT name:443 on a socket file, and LOOKUP name, which answers with its public address or with nothing.
    `for_a_program`: no limit for all together, long pauses, and no list of advertising sites (backend/control_page.py)."""

    def __init__(self, at: Path, *, find: Callable[[str], Optional[str]] = public_address, for_a_program: bool = False) -> None:
        self._find, self._open, self.robot_check, self._program = find, True, False, for_a_program
        self._left, self._quiet = (float("inf"), 900) if for_a_program else (MOST_BYTES, 20)
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(at))
        self._server.listen(64)
        threading.Thread(target=self._take, daemon=True, name="example-sites").start()

    def close(self) -> None:
        self._open = False
        self._server.close()

    def _take(self) -> None:
        while self._open:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        with conn:
            try:
                conn.settimeout(15)
                head = b""
                while b"\r\n\r\n" not in head and len(head) < 8192:
                    more = conn.recv(4096)
                    if not more:
                        return
                    head += more
                asked = re.match(rb"LOOKUP ([A-Za-z0-9.-]+)\r\n", head)
                if asked:
                    conn.sendall((self._find(asked.group(1).decode()) or "").encode())
                    return
                m = re.match(rb"CONNECT ([A-Za-z0-9.-]+):443 HTTP/1\.[01]\r\n", head)
                name = m.group(1).decode() if m else ""
                self.robot_check = self.robot_check or bool(_ROBOT_CHECK.match(name))
                ip = self._find(name) if name and (self._program or not _LEFT_OUT.search(name)) and not _ROBOT_CHECK.match(name) else None
                if ip is None:
                    conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                    return
                with socket.create_connection((ip, 443), timeout=15) as far:
                    conn.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                    while self._open and self._left > 0:
                        ready, _, _ = select.select([conn, far], [], [], self._quiet)
                        if not ready:
                            return
                        for s in ready:
                            data = s.recv(65536)
                            if not data:
                                return
                            self._left -= len(data)
                            (far if s is conn else conn).sendall(data)
            except (OSError, ValueError):
                return


# Inside the closed-off browser's room: from its only network address to the socket file.
_BRIDGE = """
import socket, threading
def pipe(a, b):
    try:
        while True:
            d = a.recv(65536)
            if not d: break
            b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(("127.0.0.1", 3128)); srv.listen(64)
while True:
    c, _ = srv.accept()
    try:
        f = socket.socket(socket.AF_UNIX); f.connect("/work/door/door.sock")
    except OSError:
        c.close(); continue
    threading.Thread(target=pipe, args=(c, f), daemon=True).start(); threading.Thread(target=pipe, args=(f, c), daemon=True).start()
"""


def _picture(url: str, to: Path) -> bool:
    from integration import web_build

    browser = web_build.find_browser()
    if browser is None or not shutil.which("bwrap"):
        return False
    with tempfile.TemporaryDirectory(prefix="ex_") as td:
        room, shots = Path(td) / "door", Path(td) / "shots"
        room.mkdir()
        shots.mkdir()
        (room / "bridge.py").write_text(_BRIDGE, encoding="utf-8")
        door = Door(room / "door.sock")
        try:
            script = ("python3 -I /work/door/bridge.py >/dev/null 2>&1 &\nsleep 1\n"
                      f"timeout {SECONDS} {shlex.quote('/opt/browser/' + browser.name)} --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage "
                      "--hide-scrollbars --no-first-run --disable-background-networking --disable-sync --disable-component-update --lang=en-US "
                      "--proxy-server=http://127.0.0.1:3128 '--proxy-bypass-list=<-loopback>' --user-data-dir=/tmp/profile --window-size=1280,1800 "
                      f"--virtual-time-budget=9000 --screenshot=/work/shots/1.png {shlex.quote(url)} >/dev/null 2>&1")
            web_build._run([*web_build.browser_room(browser), "--ro-bind", str(room), "/work/door", "--bind", str(shots), "/work/shots",
                            "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8", "--", "sh", "-c", script], SECONDS + 10)
        finally:
            door.close()
        made = shots / "1.png"
        if door.robot_check or not made.is_file() or made.is_symlink() or made.stat().st_size < _NOTHING_TO_SEE:
            return False
        to.parent.mkdir(parents=True, exist_ok=True)
        part = to.with_suffix(f".part{os.getpid()}")
        shutil.copyfile(made, part)
        os.replace(part, to)
        return True


def pictures(description: str, into: Path, *, cache: Optional[Path] = None) -> List[str]:
    """One picture for each of the first three sites that can be opened: "1-name.png". Kept for two weeks, so tool and judge see the same ones; a site
    that did not open is not tried again for a day."""
    from integration import web_build

    kept = (cache or web_build.cache_root()) / "examples"
    todo = named(description)

    def one(url: str) -> Optional[Path]:
        at = kept / f"{hashlib.sha256(url.encode()).hexdigest()[:24]}.png"
        try:
            if at.is_file() and time.time() - at.stat().st_mtime < KEEP_DAYS * 86400:
                return at
            no = at.with_suffix(".none")
            if no.is_file() and time.time() - no.stat().st_mtime < 86400:
                return None
            if _picture(url, at):
                return at
            kept.mkdir(parents=True, exist_ok=True)
            no.touch()
        except (OSError, ValueError):
            pass
        return None

    names: List[str] = []
    found: List[Tuple[str, Optional[Path]]] = []
    for part in (todo[i:i + MOST_SITES] for i in range(0, len(todo), MOST_SITES)):
        if sum(at is not None for _u, at in found) < MOST_SITES:
            with ThreadPoolExecutor(MOST_SITES) as pool:
                found += zip(part, pool.map(one, part))
    for url, at in [(u, a) for u, a in found if a is not None][:MOST_SITES]:
        if at is not None:
            into.mkdir(parents=True, exist_ok=True)
            name = f"{len(names) + 1}-{urlsplit(url).hostname}.png"
            shutil.copyfile(at, into / name)
            names.append(name)
    return names
