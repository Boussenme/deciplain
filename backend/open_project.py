"""Shows the owner what was built: the pages of a project in their browser, without a command to type.

- A web project (web/package.json) is built first, in the sandboxes of integration/web_build.py. A build that was already made for the
  task checks is used again.
- Otherwise the folder with the project's own index.html is shown.
- A project without pages has nothing to show here; the caller opens its folder.

The pages come from a small server of Deciplain on this computer only. It reads files of that one folder and runs nothing. It is
reached as `localhost`, while Deciplain itself is `127.0.0.1`, so the pages never get Deciplain's session, and they may not send
anything to other programs on this computer."""

from __future__ import annotations

import http.server
import os
import re
import threading
import urllib.parse
import zlib
from pathlib import Path
from typing import Any, Dict, Optional

from integration import web_build

FOLDERS = ("site", "dist", "out", "build", "public", "docs", "src", "")
RULES = ("default-src 'self' https: data: blob: 'unsafe-inline' 'unsafe-eval'; connect-src 'self' https: data: blob:; "
         "form-action 'self' https:; frame-ancestors 'none'")
_OPEN_RE = re.compile(
    r"^(?:(?:hi|hey|hello|ok|okay|so|now|great|good|nice|and|please|guide|architect)[\s,!.]+)*(?:(?:can|could|would|will)\s+(?:you|u|i)\s+|i\s+want\s+(?:you\s+)?to\s+|let\s+me\s+)?"
    r"(?:please\s+)?(?:just\s+)?(?:open|see|show|view|launch)\s+(?:me\s+)?(?:it|this|(?:(?:the|my|this)\s+)?(?:new\s+)?(?:result|project|website|web\s?site|site|page|blog|app|shop|store|game))"
    r"(?:\s+(?:up|now|please|pls|for me|to me|in (?:my|the|a) browser|so i can (?:see|look at|check|test|try) (?:it|this)))*\s*[.!?]*$", re.IGNORECASE)


def asks_to_open(text: str) -> bool:
    """Only a short message that asks for nothing else, like "open it" or "can you open my website please?"."""
    clean = " ".join(str(text or "").split())
    return len(clean) <= 120 and bool(_OPEN_RE.match(clean))


_CONTROL_RE = re.compile(r"^(?:(?:please|can you|could you|now|ok|okay)[\s,]+)*(?:open|show|start|launch)\s+(?:me\s+)?(?:the|my)\s+(?:control|automation)\s?(?:page|panel)?"
                         r"(?:\s+(?:now|please))*\s*[.!?]*$", re.IGNORECASE)


def asks_for_control(text: str) -> bool:
    return bool(_CONTROL_RE.match(" ".join(str(text or "").split())[:120]))


def pages_folder(workspace: Path) -> Optional[Path]:
    """The folder whose index.html is the project's start page."""
    root = Path(workspace).resolve()
    for name in FOLDERS:
        d = root / name
        start = d / "index.html"
        if start.is_file() and start.resolve().is_relative_to(root):
            return d.resolve()
    return None


def has_pages(workspace: Path) -> bool:
    return web_build.web_root(workspace) is not None or pages_folder(workspace) is not None


class _Pages(http.server.SimpleHTTPRequestHandler):
    server_version, sys_version = "Deciplain", ""

    def translate_path(self, path: str) -> str:
        """The file for an address, or a path that does not exist."""
        root = self.server.root  # type: ignore[attr-defined]
        rel = urllib.parse.unquote(path.split("?", 1)[0].split("#", 1)[0], errors="replace").strip("/")
        parts = [p for p in rel.split("/") if p]
        nothing = str(root / ".nothing")
        if any(p.startswith(".") or "\\" in p or "\0" in p or ":" in p for p in parts):
            return nothing
        at = root.joinpath(*parts)
        if not at.exists() and at.name and at.with_name(at.name + ".html").is_file():
            at = at.with_name(at.name + ".html")  # /about is about.html
        if not at.exists() or not at.resolve().is_relative_to(root):
            return nothing
        return str(at) + ("/" if at.is_dir() else "")

    def list_directory(self, path: Any) -> None:
        self.send_error(404)

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}"):
            self.send_error(403)
            return False
        return True

    def send_error(self, code: int, message: Optional[str] = None, explain: Optional[str] = None) -> None:
        own = self.server.root / "404.html"  # type: ignore[attr-defined]
        if code == 404 and own.is_file() and not own.is_symlink():
            body = own.read_bytes()
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return
        super().send_error(code, message, explain)

    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", RULES)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *_: Any) -> None:
        return


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name == "posix"  # on Windows this would let two programs share the port

    def __init__(self, port: int, root: Path) -> None:
        self.root = root
        super().__init__(("127.0.0.1", port), _Pages)


_running: Dict[str, _Server] = {}
_lock = threading.Lock()


def serve(project_key: str, root: Path) -> str:
    """The address of these pages. Each project keeps its address, so what a page remembers in the browser is there again."""
    with _lock:
        server = _running.get(project_key)
        if server is None:
            wanted = 41000 + zlib.crc32(project_key.encode()) % 6000
            for port in (wanted, wanted + 6000, 0):
                try:
                    server = _Server(port, root)
                    break
                except OSError:
                    continue
            assert server is not None
            threading.Thread(target=server.serve_forever, daemon=True, name="project-pages").start()
            _running[project_key] = server
        server.root = root.resolve()
        return f"http://localhost:{server.server_address[1]}/"


def stop_all() -> None:
    with _lock:
        for server in _running.values():
            server.shutdown()
            server.server_close()
        _running.clear()


def show(project_key: str, workspace: Path) -> Dict[str, Any]:
    """{"url"} of the pages, {"problem"} when they cannot be built, or {} for a project without pages."""
    if web_build.web_root(workspace) is not None:
        built = web_build.build(workspace)
        if built.site is not None:
            return {"url": serve(project_key, built.site)}
        found = pages_folder(workspace)
        if found is None:
            return {"problem": built.text}
        return {"url": serve(project_key, found)}
    folder = pages_folder(workspace)
    return {"url": serve(project_key, folder)} if folder is not None else {}
