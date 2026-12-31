"""Commands and a view of the own pages for a coding tool, without a command line beside the owner's sign-in.

A coding tool needs its sign-in and the internet, so where it runs, a command (or a package it starts) could read the sign-in and send it away. That is why
its own command line stays off. Instead it gets two tools from a small MCP server (SERVER): `run`, a command, and `look`, pictures of its pages. The server
only puts the wish into .deciplain/calls/ and waits. Deciplain, outside, answers it: the command runs in a second closed room that has a copy of the project
and the installed packages, and nothing else: no sign-in, no internet, no file of the owner. What the command changed in the project comes back, as plain
text files only, never a link.

The packages of web/package.json are installed by Deciplain before a command, so a new one only has to be written into that file.
The limit is time, not a number of tries: the tool works until it is satisfied, and is told in good time to finish."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from backend.platform_support.processes import detached_popen_kwargs, kill_signal, signal_process_group
from integration import web_build
from integration.project_verifier import DEFAULT_EXCLUDE_PATHS, _walk_workspace_filtered

NAME = "workshop"
CALLS = ".deciplain/calls"
WORK_MINUTES, COMMAND_MINUTES, PAGES_OF_A_LOOK = 60, 10, 6
MOST_TEXT, MOST_FILE = 9000, 2_000_000
_ID = re.compile(r"[0-9a-f]{32}")

# Runs beside the coding tool, given as text on its command line, so that no file of the project can change it. It knows nothing and may do nothing special.
SERVER = r'''
import base64,json,os,sys,time,uuid
os.chdir(sys.argv[1]); C=".deciplain/calls"
RUN={"name":"run","description":"Runs a shell command in the project folder, in a closed copy of the project without internet: build it, test it, start it and ask it something, search, change files. File changes in the project come back to you. Packages of web/package.json are installed by themselves (write a new one into that file, then run again). Node, npm scripts, npx for installed packages, Python 3 and the usual Unix programs are there. Programs in the background end with the command.","inputSchema":{"type":"object","properties":{"command":{"type":"string","description":"for bash, for example: cd web && npm run build"},"minutes":{"type":"number","description":"at most 10; without it 3"}},"required":["command"]}}
LOOK={"name":"look","description":"Builds the website and shows its pages as pictures, as a visitor sees them. Also names build errors, failed tests and links that lead nowhere. Look, improve, and look again as often as the work needs.","inputSchema":{"type":"object","properties":{"pages":{"type":"array","items":{"type":"string"},"description":"at most 6 addresses, for example / and /articles/some-article/"},"device":{"type":"string","enum":["both","computer","phone"]}},"required":["pages"]}}
TOOLS=[RUN]+([LOOK] if "look" in sys.argv[2:] else [])
def say(o):
    sys.stdout.write(json.dumps(o)+"\n"); sys.stdout.flush()
def ask(name,args):
    i=uuid.uuid4().hex; p=os.path.join(C,i)
    with open(p+".part","w",encoding="utf-8") as f: json.dump({"tool":name,"arguments":args},f)
    os.rename(p+".part",p+".ask"); end=time.time()+1500
    while time.time()<end:
        if os.path.isfile(p+".answer"):
            with open(p+".answer",encoding="utf-8") as f: a=json.load(f)
            os.unlink(p+".answer"); out=[{"type":"text","text":a["text"]}]
            for n in a.get("pictures",[]):
                with open(n,"rb") as f: out.append({"type":"image","data":base64.b64encode(f.read()).decode(),"mimeType":"image/png"})
            return out
        time.sleep(0.2)
    return [{"type":"text","text":"No answer came. Go on without it."}]
for line in sys.stdin:
    try: m=json.loads(line)
    except ValueError: continue
    if not isinstance(m,dict) or "id" not in m: continue
    k,r=m.get("method"),None
    if k=="initialize": r={"protocolVersion":(m.get("params") or {}).get("protocolVersion","2025-06-18"),"capabilities":{"tools":{}},"serverInfo":{"name":"workshop","version":"1"}}
    elif k=="ping": r={}
    elif k=="tools/list": r={"tools":TOOLS}
    elif k=="tools/call":
        q=m.get("params") or {}
        try: r={"content":ask(q.get("name"),q.get("arguments") or {})}
        except Exception as e: r={"content":[{"type":"text","text":"This did not work: "+type(e).__name__}],"isError":True}
    if r is None: say({"jsonrpc":"2.0","id":m["id"],"error":{"code":-32601,"message":"unknown"}})
    else: say({"jsonrpc":"2.0","id":m["id"],"result":r})
'''


def possible() -> bool:
    return bool(shutil.which("bwrap")) and Path("/usr/bin/python3").exists()


def server(look: bool, folder: str = "/workspace") -> Dict[str, Any]:
    """The entry for a coding tool's list of MCP servers."""
    return {"command": "/usr/bin/python3", "args": ["-I", "-c", SERVER, folder, *(["look"] if look else [])]}


def _stamp(at: Path) -> Tuple[int, int]:
    s = at.lstat()
    return s.st_mtime_ns, s.st_size


class Workshop:
    """Answers the wishes of one run, one after the other, until the run ends."""

    def __init__(self, folder: Path, *, exclude: Sequence[str] = DEFAULT_EXCLUDE_PATHS, look: Optional[Callable[[Sequence[str], str], Tuple[str, List[str]]]] = None,
                 may_change: Callable[[str], bool] = lambda rel: True, minutes: float = WORK_MINUTES,
                 beside: Optional[Path] = None) -> None:
        self._folder, self._exclude, self._look, self._until, self._minutes = Path(folder), tuple(exclude), look, time.monotonic() + minutes * 60, minutes
        self._room = Path(tempfile.mkdtemp(prefix="workshop_", dir=beside))  # `beside`: the folder of the run, which is cleaned also after a crash
        self._copy = self._room / "project"
        self._copy.mkdir()
        self._stop, self._proc = threading.Event(), None  # type: ignore[var-annotated]
        self._run_state = threading.Lock()
        self._running = False
        self._thread = threading.Thread(target=self._watch, daemon=True, name="workshop")
        self._may_change, self._from_before = may_change, set(self._files(self._folder))
        self.used = {"run": 0, "look": 0}

    def __enter__(self) -> "Workshop":
        (self._folder / CALLS).mkdir(parents=True, exist_ok=True)
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self._stop.set()
        self._end_command()
        self._thread.join(timeout=10.0)
        with self._run_state:
            if not self._running:
                shutil.rmtree(self._room, ignore_errors=True)

    def _end_command(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                signal_process_group(proc.pid, kill_signal())
            except OSError:
                pass

    # ---- the wishes
    def _watch(self) -> None:
        calls = self._folder / CALLS
        while not self._stop.wait(0.2):
            if calls.is_symlink() or calls.parent.is_symlink():
                continue
            for at in sorted(calls.glob("*.ask"), key=lambda p: p.name):
                name = at.name[:-4]
                if at.is_symlink() or not at.is_file() or not _ID.fullmatch(name):
                    continue
                try:
                    wish = json.loads(at.read_text(encoding="utf-8")[:60_000])
                    text, pictures = self.answer(str(wish.get("tool")), wish.get("arguments") or {})
                except Exception as exc:  # noqa: BLE001 - the tool waits for an answer, whatever happened here
                    text, pictures = f"This did not work ({type(exc).__name__}). Go on without it.", []
                try:
                    at.unlink()
                    (calls / f"{name}.half").write_text(json.dumps({"text": text, "pictures": pictures}), encoding="utf-8")
                    os.replace(calls / f"{name}.half", calls / f"{name}.answer")
                except OSError:
                    pass

    def _time_left(self) -> str:
        left = int((self._until - time.monotonic()) // 60)
        return f"[{left} of {self._minutes:g} minutes left]" if left > 10 else f"[{max(left, 0)} minutes left: bring the work to a good end now]"

    def answer(self, tool: str, args: Dict[str, Any]) -> Tuple[str, List[str]]:
        if time.monotonic() > self._until:
            return "The time is over. Do not start anything new: make sure that the files are complete, and end with your summary.", []
        if tool == "look" and self._look is not None:
            self.used["look"] += 1
            pages = args.get("pages")
            pages = [str(p) for p in pages if isinstance(p, str)] if isinstance(pages, list) else ["/"]
            text, pictures = self._look(pages[:PAGES_OF_A_LOOK], str(args.get("device") or "both"))
            return f"{text}\n{self._time_left()}", pictures
        if tool == "run" and str(args.get("command") or "").strip():
            self.used["run"] += 1
            try:
                minutes = min(max(float(args.get("minutes") or 3), 0.2), COMMAND_MINUTES)
            except (TypeError, ValueError):
                minutes = 3.0
            return f"{self.run(str(args['command'])[:50_000], minutes)}\n{self._time_left()}", []
        return "There is no such tool, or the command is empty.", []

    # ---- the room
    def _files(self, root: Path) -> Dict[str, Path]:
        """Plain files only: links are never followed, in no direction."""
        made = web_build._NOT_SOURCE  # what a build leaves behind is no part of the project
        web = f"{web_build.WEB_DIR}/" if (root / web_build.WEB_DIR / "package.json").is_file() else "" if (root / "package.json").is_file() else None
        return {rel: at for rel, at in _walk_workspace_filtered(root, exclude_paths=self._exclude)[1]
                if not rel.startswith(".deciplain/") and not rel.endswith(".tsbuildinfo") and not (web is not None and rel.startswith(web) and made & set(rel.split("/")))}

    def _without_links(self) -> List[str]:
        """A link made by a command could lead out of the project, so none stays. Those among the installed packages are not the project's."""
        gone = []
        for here, dirs, files in os.walk(self._copy, followlinks=False):
            for name in [*dirs, *files]:
                at = Path(here) / name
                if at.is_symlink():
                    at.unlink()
                    gone.append(at.relative_to(self._copy).as_posix())
            dirs[:] = [d for d in dirs if d != "node_modules"]
        return [rel for rel in gone if not web_build._NOT_SOURCE & set(rel.split("/"))]

    def _bring_in(self) -> Dict[str, Tuple[int, int]]:
        """The room's copy becomes the project as it is now; what was built there stays. How each file of the project looked."""
        now = self._files(self._folder)
        for rel, at in self._files(self._copy).items():
            if rel not in now:
                at.unlink()
        seen = {}
        for rel, at in now.items():
            to, seen[rel] = self._copy / rel, _stamp(at)
            parent = to.parent
            while parent != self._copy and not parent.is_symlink() and not parent.exists():
                parent = parent.parent
            if not parent.resolve().is_relative_to(self._copy.resolve()):
                continue  # an earlier command put a link there
            if to.is_symlink() or not to.is_file() or _stamp(to) != seen[rel]:
                shutil.rmtree(to) if to.is_dir() and not to.is_symlink() else to.unlink(missing_ok=True)
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(at, to, follow_symlinks=False)
        return seen

    def _bring_back(self, seen: Dict[str, Tuple[int, int]]) -> List[str]:
        """What the command changed, into the project. What does not come back is said."""
        notes, root = [f"NOT taken over, it is a link: {rel}" for rel in self._without_links()], self._folder.resolve()
        after = self._files(self._copy)
        for rel in sorted(set(seen) - set(after)):
            at = self._folder / rel
            if rel in self._from_before:
                notes.append(f"NOT removed, files of the project cannot be deleted here: {rel}")
            elif at.is_file() and not at.is_symlink() and _stamp(at) == seen[rel]:
                at.unlink()
                notes.append(f"removed {rel}")
        for rel, at in sorted(after.items()):
            to = self._folder / rel
            if seen.get(rel) == _stamp(at):
                continue
            if not self._may_change(rel):
                notes.append(f"NOT taken over, outside your task: {rel}")
                continue
            if to.is_symlink() or not to.parent.resolve().is_relative_to(root) or at.stat().st_size > MOST_FILE:
                notes.append(f"NOT taken over: {rel}")
                continue
            raw = at.read_bytes()
            if to.is_file() and hashlib.sha256(to.read_bytes()).digest() == hashlib.sha256(raw).digest():
                continue
            if to.is_file() and rel in seen and _stamp(to) != seen[rel]:
                notes.append(f"NOT taken over, you changed it at the same time: {rel}")
                continue
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                notes.append(f"NOT taken over, only text files can be: {rel}")
                continue
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(raw)
            notes.append(f"changed {rel}")
        return notes

    def _argv(self, command: str) -> Tuple[List[str], str]:
        """The closed room: `web_build` has the same one for the build. A second value says what is missing."""
        node, binds, masks, said = web_build.find_node(), [(self._copy, "/work/project", True)], [], ""
        web = web_build.web_root(self._copy)
        if web is not None and node is not None:
            problems = web_build.package_problems(web)
            packages, why = (None, "\n".join(problems)) if problems else web_build._install(node, web, web_build.cache_root())
            if packages is None:
                said = f"The packages of {web.relative_to(self._copy).as_posix()}/package.json could not be installed:\n{web_build._short(why)}\n"
            else:
                at = web / "node_modules"
                if at.is_symlink():
                    at.unlink()
                at.mkdir(exist_ok=True)
                inside = f"/work/project/{at.relative_to(self._copy).as_posix()}"
                binds.append((packages / "node_modules", inside, False))
                masks = [f"{inside}/{n}" for n in web_build._WRITES_HERE]
        hosts = self._room / "hosts"
        hosts.write_text("127.0.0.1 localhost\n::1 localhost\n", encoding="utf-8")
        binds.append((hosts, "/etc/hosts", False))
        box = web_build._box(node, binds, internet=False, masks=masks)
        # not "production": then a test tool or a type checker would behave differently from the owner's computer
        return [*box, "--unsetenv", "NODE_ENV", "--chdir", "/work/project", "prlimit", *web_build._LIMITS, "--", "bash", "-c", command], said

    def run(self, command: str, minutes: float) -> str:
        with self._run_state:
            if self._stop.is_set():
                return "The workshop is closed."
            if self._running:
                return "A command is already running in the workshop."
            self._running = True
        try:
            return self._run_command(command, minutes)
        finally:
            with self._run_state:
                self._proc = None
                self._running = False
                if self._stop.is_set():
                    shutil.rmtree(self._room, ignore_errors=True)

    def _run_command(self, command: str, minutes: float) -> str:
        seen = self._bring_in()
        argv, said = self._argv(command)
        if self._stop.is_set():
            return "The workshop is closed."
        out = self._room / "said.txt"
        with open(out, "wb") as f:
            self._proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, **detached_popen_kwargs())
            if self._stop.is_set():
                self._end_command()
            try:
                code = self._proc.wait(timeout=minutes * 60)
                end = f"exit code {code}"
            except subprocess.TimeoutExpired:
                self._end_command()
                self._proc.wait()
                end = f"stopped after {minutes:g} minutes"
        with open(out, "rb") as f:
            size = out.stat().st_size
            raw = f.read(400_000)
            if size > len(raw):
                f.seek(max(len(raw), size - 20_000))
                raw += b"\n" + f.read()
        text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw.decode("utf-8", "replace")).strip()
        notes = self._bring_back(seen)
        shown = [*notes[:40], *([f"and {len(notes) - 40} more files"] if len(notes) > 40 else [])]
        return "\n".join(filter(None, [said + web_build._short(text, MOST_TEXT), f"[{end}]", *(["Files: " + "; ".join(shown)] if shown else [])]))
