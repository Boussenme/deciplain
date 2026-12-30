"""The control page of a project that does something by itself: on and off, run now, live steps, results.

A project brings its own small program for this (package script "control" in web/, integration/skills/automations-people-can-see.md). It is code
that a coding tool wrote, so it runs in a sandbox: it sees only the project's web/ folder and no other file of the owner, and ends with Deciplain.
It has the internet, always (the owner's decision of 29 Dec 2026: an AI writer without it writes nothing), through the same small door as the pictures
of example sites: https to public addresses only, so it reaches neither this computer nor the home network. The browser reaches it through a small door of Deciplain on this computer only, which lets in requests of the page itself
and of nobody else. Linux only, like the web projects themselves."""

from __future__ import annotations

import http.client
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from integration import web_build
from integration.example_sites import Door, public_address

SCRIPT = "control"
STARTS_WITHIN_SECONDS = 20.0
MOST_BYTES = 2_000_000
RULES = "default-src 'self' data: blob: 'unsafe-inline'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
_COMMAND = re.compile(r"^node ([A-Za-z0-9_][A-Za-z0-9_./-]*\.m?js)$")


# Loaded before the project's program. Its only network is itself: names and connections go to the door's socket file.
_NET = """
const net = require("node:net"), dns = require("node:dns"), DOOR = "/work/door/net.sock";
const real = dns.lookup;
function lookup(name, options, done) {
  if (typeof options === "function") { done = options; options = {}; }
  if (typeof options === "number") options = { family: options };
  options = options || {};
  if (!name || net.isIP(name) || name === "localhost") return real(name, options, done);
  let said = "", over = false;
  const end = () => {
    if (over) return; over = true;
    const family = net.isIP(said);
    if (!family || (options.family && options.family !== family && options.family !== "IPv" + family)) {
      return done(Object.assign(new Error("getaddrinfo ENOTFOUND " + name), { code: "ENOTFOUND", errno: -3008, syscall: "getaddrinfo", hostname: name }));
    }
    options.all ? done(null, [{ address: said, family }]) : done(null, said, family);
  };
  const s = net.connect(DOOR, () => s.write("LOOKUP " + String(name).replace(/[^A-Za-z0-9.-]/g, "_") + "\\r\\n\\r\\n"));
  s.on("data", (d) => { said += d; }).on("error", end).on("close", end);
}
dns.lookup = lookup;
dns.promises.lookup = (name, options) => new Promise((ok, no) => lookup(name, options, (e, address, family) => e ? no(e) : ok(options && options.all ? address : { address, family })));
require("node:module").syncBuiltinESMExports();
if (require("node:worker_threads").isMainThread) {
  const bridge = net.createServer((c) => {
    const f = net.connect(DOOR);
    c.on("error", () => f.destroy()).on("close", () => f.destroy());
    f.on("error", () => c.destroy()).on("close", () => c.destroy());
    c.pipe(f); f.pipe(c);
  });
  bridge.on("error", () => {});
  bridge.listen(3128, "127.0.0.1").unref();
}
"""
_NODE_WITH_PROXY = 24  # fetch() and https of older ones know no proxy


def program(workspace: Path) -> Optional[str]:
    """The project's control program, as a path in web/; None when it has none. Only a plain "node <file>" is started."""
    root = web_build.web_root(workspace)
    if root is None:
        return None
    try:
        said = (json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts") or {}).get(SCRIPT)
        m = _COMMAND.match(str(said or "").strip())
        at = (root / m.group(1)) if m else None
        return m.group(1) if at is not None and at.is_file() and at.resolve().is_relative_to(root.resolve()) else None
    except (OSError, ValueError, AttributeError):
        return None


def _version(workspace: Path, name: str) -> float:
    """Changes when the program was changed; what it saves itself (control/data) does not count."""
    root = web_build.web_root(workspace)
    files = [p for p in (root / name).parent.rglob("*") if "data" not in p.parts and p.suffix in (".mjs", ".js", ".json")] if root is not None else []
    return max((p.stat().st_mtime for p in files if p.is_file()), default=0.0)


class _Through(http.client.HTTPConnection):
    def __init__(self, at: str) -> None:
        super().__init__("localhost", timeout=60)
        self._at = at

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(60)
        self.sock.connect(self._at)


class _Door(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = "Deciplain", "", "HTTP/1.0"

    def _pass(self) -> None:
        port = self.server.server_address[1]
        mine = {f"localhost:{port}", f"127.0.0.1:{port}"}
        origin, changes = self.headers.get("Origin"), self.command not in ("GET", "HEAD")
        if self.headers.get("Host") not in mine or (origin is None and changes) or (origin is not None and origin.removeprefix("http://") not in mine) \
                or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MOST_BYTES:
            self.send_error(413)
            return
        body = self.rfile.read(length) if length else None
        keep = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "keep-alive", "upgrade", "transfer-encoding", "accept-encoding")}
        far = _Through(self.server.room.address)  # type: ignore[attr-defined]
        try:
            far.request(self.command, self.path, body=body, headers=keep)
            r = far.getresponse()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("connection", "keep-alive", "transfer-encoding", "content-security-policy", "server", "date"):
                    self.send_header(k, v)
            self.send_header("Content-Security-Policy", RULES)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            while chunk := r.read1(65536):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (OSError, http.client.HTTPException):
            if not self.wfile.closed:
                try:
                    self.send_error(502)
                except OSError:
                    pass
        finally:
            far.close()

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = _pass

    def log_message(self, *_: Any) -> None:
        return


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, True


class Room:
    """The running control program of one project."""

    def __init__(self, workspace: Path, name: str, node: web_build.Node) -> None:
        self.name, self.version, self._dir = name, _version(workspace, name), Path(tempfile.mkdtemp(prefix="control_"))
        self.address = str(self._dir / "control.sock")
        self._said = open(self._dir / "said.txt", "wb")
        root = web_build.web_root(workspace)
        assert root is not None
        online: List[str] = []
        self._net: Optional[Door] = None
        if node.major >= _NODE_WITH_PROXY:
            (self._dir / "net.cjs").write_text(_NET, encoding="utf-8")
            self._net = Door(self._dir / "net.sock", find=public_address, for_a_program=True)
            for k, v in {"NODE_OPTIONS": "--max-old-space-size=3072 --require=/work/door/net.cjs", "NODE_USE_ENV_PROXY": "1", "HTTPS_PROXY": "http://127.0.0.1:3128",
                         "HTTP_PROXY": "http://127.0.0.1:3128", "NO_PROXY": "127.0.0.1,localhost", "CONTROL_INTERNET": "1"}.items():
                online += ["--setenv", k, v]
        cmd = [*web_build._box(node, [(root, "/work/app", True), (self._dir, "/work/door", True)], internet=False), *online,
               "--setenv", "CONTROL_SOCKET", "/work/door/control.sock", "--chdir", "/work/app", "prlimit", "--nproc=2048", "--fsize=536870912", "--nofile=8192",
               "--core=0", "--", web_build._inside(node, node.node), name]
        self._proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=self._said, stderr=subprocess.STDOUT)
        self.server: Optional[_Server] = None

    def runs(self) -> bool:
        return self._proc.poll() is None

    def ready(self) -> bool:
        until = time.monotonic() + STARTS_WITHIN_SECONDS
        while time.monotonic() < until and self.runs():
            try:
                with socket.socket(socket.AF_UNIX) as s:
                    s.connect(self.address)
                return True
            except OSError:
                time.sleep(0.1)
        return False

    def said(self) -> str:
        try:
            return (self._dir / "said.txt").read_text(encoding="utf-8", errors="replace")[-600:].strip()
        except OSError:
            return ""

    def open_door(self, key: str) -> str:
        wanted = 53000 + zlib.crc32(key.encode()) % 6000
        for port in (wanted, wanted + 6000, 0):
            try:
                self.server = _Server(("127.0.0.1", port), _Door)
                break
            except OSError:
                continue
        assert self.server is not None
        self.server.room = self  # type: ignore[attr-defined]
        threading.Thread(target=self.server.serve_forever, daemon=True, name="control-page").start()
        return self.url()

    def url(self) -> str:
        assert self.server is not None
        return f"http://localhost:{self.server.server_address[1]}/"

    def close(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        if self.runs():
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
        if self._net is not None:
            self._net.close()
        self._said.close()
        shutil.rmtree(self._dir, ignore_errors=True)


_rooms: Dict[str, Room] = {}
_lock = threading.Lock()


def show(project_key: str, workspace: Path) -> Dict[str, Any]:
    """{"url"} of the control page, {"problem"} when it does not start, or {} for a project without one."""
    name = program(workspace)
    if name is None or os.name != "posix":
        return {}
    with _lock:
        room = _rooms.get(project_key)
        if room is not None and room.runs() and (room.name, room.version) == (name, _version(workspace, name)):
            return {"url": room.url()}
        if room is not None:
            _rooms.pop(project_key).close()
        node = web_build.find_node()
        if node is None:
            return {"problem": "Node.js is not installed on this computer, so the control page cannot start."}
        room = Room(workspace, name, node)
        if not room.ready():
            problem = room.said() or "The program did not answer."
            room.close()
            return {"problem": problem}
        _rooms[project_key] = room
        return {"url": room.open_door(project_key)}


def stop_all() -> List[str]:
    with _lock:
        rooms = dict(_rooms)
        _rooms.clear()
    for room in rooms.values():
        room.close()
    return sorted(rooms)
