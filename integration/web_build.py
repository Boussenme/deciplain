"""Installs the packages of a web project and builds it: what "npm install" and "npm run build" do, without a risk for the owner.

Only for a project whose rules allow it (`permitted_capabilities` contains "packages": every new project on a computer where this works). Two separate sandboxes, because no step may have both the internet and foreign code:
  1. install: has the internet, and runs only npm itself. Packages come from the public npm registry and none of their own programs
     run (`--ignore-scripts`). It sees package.json and the lock file, nothing else: no key, no home folder, no other project.
  2. build: runs the project's code and its packages, without any network.

The result is kept under the hash of what it was made from, so checking a task and opening the page build the same files only once.
Linux only (bubblewrap). Elsewhere `find_node` says None, and the project is planned without packages."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

PACKAGES = "packages"  # the capability
WEB_DIR = "web"
REGISTRY = "https://registry.npmjs.org/"
MIN_NODE = 20
INSTALL_SECONDS, BUILD_SECONDS = 1200, 420  # a slow connection only makes the first project wait
KEEP_INSTALLS, KEEP_SITES = 3, 12
SITE_DIRS = ("out", "dist", "build", "_site", ".output/public")
_NOT_SOURCE = frozenset({"node_modules", ".next", "out", "dist", "build", "_site", ".output", ".astro", ".svelte-kit", ".cache", ".git", ".npmrc", ".env", ".env.local"})
_WRITES_HERE = (".cache", ".vite", ".vite-temp", ".astro", ".tmp")  # where build tools write inside node_modules
_VERSION_RE = re.compile(r"^(?:npm:(?:@[a-z0-9._~-]+/)?[a-z0-9._~-]+@)?[\w.^~<>=|*+ -]{0,100}$", re.IGNORECASE)
_NAME_RE = re.compile(r"^(?:@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*$", re.IGNORECASE)
_LIMITS = ["--nproc=2048", "--cpu=1200", "--fsize=536870912", "--nofile=8192", "--core=0"]


@dataclass(frozen=True)
class Node:
    root: Path  # shown read-only inside the sandbox
    node: str
    npm: str
    major: int


@dataclass(frozen=True)
class Built:
    ok: bool
    text: str  # for the coding tool: what went wrong, or what was built
    site: Optional[Path] = None  # the finished pages, if the build made plain files
    seconds: float = 0.0


@lru_cache(maxsize=1)
def find_node() -> Optional[Node]:
    """The newest usable Node.js with npm on this computer. A program started from the menu has no nvm in its PATH, so it is looked for."""
    if os.name != "posix" or not shutil.which("bwrap") or os.uname().sysname != "Linux":
        return None
    found: List[Node] = []
    spots = [Path(shutil.which("node") or "/nonexistent"), Path("/usr/local/bin/node"), Path("/usr/bin/node"),
             *Path.home().glob(".nvm/versions/node/*/bin/node"), *Path.home().glob(".local/share/fnm/node-versions/*/installation/bin/node")]
    for spot in dict.fromkeys(spots):
        if not spot.is_file():
            continue
        real = spot.resolve()
        root = real.parent.parent
        npm = next((p for p in (root / "lib/node_modules/npm/bin/npm-cli.js", root / "share/nodejs/npm/bin/npm-cli.js") if p.is_file()), None)
        if npm is None:
            continue
        try:
            said = subprocess.run([str(real), "--version"], capture_output=True, text=True, timeout=10).stdout
            major = int(said.strip().lstrip("v").split(".")[0])
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if major >= MIN_NODE:
            found.append(Node(root, str(real), str(npm.resolve()), major))
    return max(found, key=lambda n: n.major, default=None)


def cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "deciplain" / "web"


def web_root(project: Path) -> Optional[Path]:
    """The folder with package.json: web/, else the project itself."""
    for d in (Path(project) / WEB_DIR, Path(project)):
        if (d / "package.json").is_file() and not (d / "package.json").is_symlink():
            return d
    return None


def package_problems(folder: Path) -> List[str]:
    """Why these packages are not installed. Only names and versions from the public registry are."""
    try:
        doc = json.loads((folder / "package.json").read_text(encoding="utf-8"))
        assert isinstance(doc, dict)
    except (OSError, ValueError, AssertionError):
        return ["package.json is not valid JSON."]
    out: List[str] = []

    def versions(where: str, deps: Any, depth: int = 0) -> None:
        if deps is None:
            return
        if not isinstance(deps, dict) or depth > 4:
            out.append(f"package.json: {where} is not a list of names and versions.")
            return
        for name, version in deps.items():
            if isinstance(version, dict) and where == "overrides":
                versions(where, version, depth + 1)
            elif not isinstance(version, str) or not _VERSION_RE.match(version) or (where != "overrides" and not _NAME_RE.match(name)):
                out.append(f"package.json: {name} in {where} must be a version from the public npm registry, not {str(version)[:80]!r}.")

    for where in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "overrides"):
        versions(where, doc.get(where))
    if doc.get("workspaces"):
        out.append("package.json: workspaces are not supported here.")
    if not str((doc.get("scripts") or {}).get("build") or "").strip():
        out.append('package.json needs a "build" script; Deciplain runs "npm run build".')
    lock = folder / "package-lock.json"
    if lock.is_file():
        try:
            packages = json.loads(lock.read_text(encoding="utf-8")).get("packages") or {}
            foreign = [n for n, p in packages.items() if p.get("link") or not str(p.get("resolved") or REGISTRY).startswith(REGISTRY)]
        except (OSError, ValueError, AttributeError):
            foreign = ["(unreadable)"]
        if foreign:
            out.append(f"package-lock.json has entries from outside the public npm registry: {', '.join(foreign[:5])}. Leave the file out.")
    return out


def _sources(folder: Path) -> Iterator[Tuple[str, Path]]:
    for base, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in _NOT_SOURCE and not (Path(base) / d).is_symlink())
        for name in sorted(files):
            p = Path(base) / name
            if name not in _NOT_SOURCE and p.is_file() and not p.is_symlink():
                yield p.relative_to(folder).as_posix(), p


def _hash(folder: Path, only: Optional[Sequence[str]] = None, extra: str = "") -> str:
    h = hashlib.sha256(extra.encode())
    for rel, p in _sources(folder):
        if only is None or rel in only:
            h.update(f"\0{rel}\0".encode())
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()[:32]


def _box(node: Optional[Node], binds: Sequence[Tuple[Path, str, bool]], *, internet: bool, masks: Sequence[str] = ()) -> List[str]:
    cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin",
           "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/work"]
    if internet:
        cmd.append("--share-net")
        for name in ("resolv.conf", "hosts", "nsswitch.conf", "ssl", "ca-certificates"):
            real = Path("/etc") / name
            if real.exists():
                cmd += ["--ro-bind", str(real.resolve()), f"/etc/{name}"]
    if node is not None and not str(node.root).startswith("/usr"):
        cmd += ["--ro-bind", str(node.root), "/opt/node"]
    for src, dst, writable in binds:
        cmd += ["--bind" if writable else "--ro-bind", str(src), dst]
    for m in masks:
        cmd += ["--tmpfs", m]
    for k, v in {"PATH": "/opt/node/bin:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8", "CI": "1", "NO_COLOR": "1", "NODE_ENV": "production",
                 "NEXT_TELEMETRY_DISABLED": "1", "ASTRO_TELEMETRY_DISABLED": "1", "NODE_OPTIONS": "--max-old-space-size=3072"}.items():
        cmd += ["--setenv", k, v]
    return cmd


def _inside(node: Node, path: str) -> str:
    return path if str(node.root).startswith("/usr") else "/opt/node/" + Path(path).relative_to(node.root).as_posix()


def _run(cmd: List[str], seconds: int) -> Tuple[bool, str]:
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        return False, f"It did not finish within {seconds // 60} minutes."
    text = (p.stdout + b"\n" + p.stderr).decode("utf-8", "replace")
    return p.returncode == 0, re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).strip()


def _short(text: str, limit: int = 3500) -> str:
    """The first errors matter most, and the end says how it finished."""
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text if len(text) <= limit else text[: limit - 900] + "\n[…]\n" + text[-880:]


def _keep_newest(folder: Path, keep: int) -> None:
    done = sorted((p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in done[keep:]:
        shutil.rmtree(old, ignore_errors=True)
    for part in folder.glob(".part-*"):  # left by a computer that was turned off
        if time.time() - part.stat().st_mtime > 3600:
            shutil.rmtree(part, ignore_errors=True)


def _install(node: Node, folder: Path, cache: Path) -> Tuple[Optional[Path], str]:
    home = cache / "packages"
    home.mkdir(parents=True, exist_ok=True)
    (cache / "npm").mkdir(exist_ok=True)
    done = home / _hash(folder, ("package.json", "package-lock.json"), f"node{node.major}")
    if (done / "node_modules").is_dir():
        os.utime(done)
        return done, ""
    part = Path(tempfile.mkdtemp(prefix=".part-", dir=home))
    try:
        for name in ("package.json", "package-lock.json"):
            if (folder / name).is_file():
                shutil.copyfile(folder / name, part / name)
        ok, said = _run([*_box(node, [(part, "/work/app", True), (cache / "npm", "/work/npm", True)], internet=True), "--chdir", "/work/app",
                         "prlimit", *_LIMITS, "--", _inside(node, node.node), _inside(node, node.npm), "install", "--ignore-scripts", "--include=dev",
                         "--no-audit", "--no-fund", "--no-update-notifier", f"--registry={REGISTRY}", "--cache=/work/npm", "--loglevel=error"],
                        INSTALL_SECONDS)
        if not ok:
            return None, said
        for name in _WRITES_HERE:
            (part / "node_modules" / name).mkdir(parents=True, exist_ok=True)
        shutil.rmtree(done, ignore_errors=True)
        os.replace(part, done)
        _keep_newest(home, KEEP_INSTALLS)
        return done, ""
    finally:
        shutil.rmtree(part, ignore_errors=True)


def build(project: Path, *, cache: Optional[Path] = None, node: Optional[Node] = None) -> Built:
    """Installs and builds. Reads the project, never writes to it."""
    t0 = time.monotonic()
    folder = web_root(project)
    if folder is None:
        return Built(False, "There is no package.json.")
    node = node or find_node()
    if node is None:
        return Built(False, "Node.js is not installed on this computer, so the web project cannot be built.")
    problems = package_problems(folder)
    if problems:
        return Built(False, "\n".join(problems))
    cache = cache or cache_root()
    sites = cache / "sites"
    sites.mkdir(parents=True, exist_ok=True)
    done = sites / _hash(folder, None, f"node{node.major}")
    if (done / "said.txt").is_file():
        os.utime(done)
        return Built(True, (done / "said.txt").read_text(encoding="utf-8"), done / "site" if (done / "site").is_dir() else None, 0.0)
    packages, said = _install(node, folder, cache)
    if packages is None:
        return Built(False, "npm install failed:\n" + _short(said), None, time.monotonic() - t0)
    part = Path(tempfile.mkdtemp(prefix=".part-", dir=sites))
    try:
        app = part / "app"
        for rel, src in _sources(folder):
            (app / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, app / rel)
        (app / "node_modules").mkdir()
        scripts = json.loads((app / "package.json").read_text(encoding="utf-8")).get("scripts") or {}
        (part / "hosts").write_text("127.0.0.1 localhost\n::1 localhost\n", encoding="utf-8")  # build tools ask for this name; there is no network
        for script in ("build", *(["test"] if str(scripts.get("test") or "").strip() else [])):
            masks = [f"/work/app/node_modules/{n}" for n in _WRITES_HERE]
            ok, said = _run([*_box(node, [(app, "/work/app", True), (packages / "node_modules", "/work/app/node_modules", False),
                                         (part / "hosts", "/etc/hosts", False)], internet=False, masks=masks),
                             "--chdir", "/work/app", "prlimit", *_LIMITS, "--", _inside(node, node.node), _inside(node, node.npm), "run", script], BUILD_SECONDS)
            if not ok:
                return Built(False, f"npm run {script} failed:\n" + _short(said), None, time.monotonic() - t0)
        shutil.rmtree(app / "node_modules", ignore_errors=True)
        site = next((app / d for d in SITE_DIRS if (app / d / "index.html").is_file()), None)
        text = f"The web project was installed and built ({site.relative_to(app)}/)." if site else (
            "The web project was installed and built, but it did not make plain files with an index.html, so Deciplain cannot open it for the owner.")
        if site:
            os.replace(site, part / "site")
        shutil.rmtree(app, ignore_errors=True)
        (part / "hosts").unlink()
        (part / "said.txt").write_text(text, encoding="utf-8")
        shutil.rmtree(done, ignore_errors=True)
        os.replace(part, done)
        _keep_newest(sites, KEEP_SITES)
        return Built(True, text, done / "site" if site else None, time.monotonic() - t0)
    finally:
        shutil.rmtree(part, ignore_errors=True)


# ---------------------------------------------------------------- pictures of the finished pages

PICTURE_SIZES = (("desktop", 1280, 1800), ("phone", 390, 1500))
_BROWSERS = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser", "brave-browser", "microsoft-edge-stable")


def find_browser() -> Optional[Path]:
    for name in _BROWSERS:
        at = shutil.which(name)
        if at:
            return Path(at).resolve()
    return None


def browser_room(browser: Path) -> List[str]:
    """The browser alone: no network, no profile, no files of the owner."""
    cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv", "--ro-bind", "/usr", "/usr",
           "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin", "--ro-bind", str(browser.parent), "/opt/browser",
           "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/work"]
    return [*cmd, *(["--ro-bind", "/etc/fonts", "/etc/fonts"] if Path("/etc/fonts").is_dir() else [])]


def rendered_home(site: Path) -> Optional[str]:
    """Read the live DOM after the homepage scripts run in the isolated browser."""
    browser = find_browser()
    if browser is None or not shutil.which("bwrap"):
        return None
    script = ("python3 -m http.server 8080 --bind 127.0.0.1 --directory /work/site >/dev/null 2>&1 &\nsleep 1\n"
              f"{shlex.quote('/opt/browser/' + browser.name)} --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage --no-first-run "
              "--user-data-dir=/tmp/profile --virtual-time-budget=4000 --dump-dom http://127.0.0.1:8080/ 2>/dev/null")
    cmd = [*browser_room(browser), "--ro-bind", str(site), "/work/site", "--setenv", "PATH", "/usr/bin:/bin",
           "--setenv", "HOME", "/tmp", "--", "sh", "-c", script]
    ok, output = _run(cmd, 35)
    return output if ok and re.search(r"<html\b", output, re.I) else None


def pictures(site: Path, into: Path, *, pages: Sequence[str] = ("/",), sizes: Sequence[Tuple[str, int, int]] = PICTURE_SIZES) -> List[str]:
    """Pictures of the pages as people see them, on a computer and on a phone. The browser runs without a network and without the
    owner's profile. [] when there is no browser, or it did not work: a picture is a help, never a check."""
    browser = find_browser()
    if browser is None or not shutil.which("bwrap"):
        return []
    into.mkdir(parents=True, exist_ok=True)
    shots = []
    for i, page in enumerate(pages):
        for name, width, height in sizes:
            shots.append((f"{name}{f'-{i + 1}' if i else ''}.png", width, height, page))
    script = "python3 -m http.server 8080 --bind 127.0.0.1 --directory /work/site >/dev/null 2>&1 &\nsleep 1\n" + "\n".join(
        f"timeout 25 {shlex.quote('/opt/browser/' + browser.name)} --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage --hide-scrollbars --no-first-run "
        f"--user-data-dir=/tmp/profile-{n} --window-size={w},{h} --virtual-time-budget=4000 --screenshot=/work/shots/{n} {shlex.quote('http://127.0.0.1:8080' + p)} >/dev/null 2>&1"
        for n, w, h, p in shots)
    cmd = [*browser_room(browser), "--ro-bind", str(site), "/work/site", "--bind", str(into), "/work/shots"]
    _run([*cmd, "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8", "--", "sh", "-c", script], 30 * len(shots) + 10)
    return [n for n, *_ in shots if (into / n).is_file() and (into / n).stat().st_size > 1000]


_SMALLER = """<!doctype html><body>IMAGES<script>
onload = () => {
  const said = [];
  for (const i of document.images) {
    if (!i.naturalWidth) continue;
    const k = Math.min(1, 1600 / Math.max(i.naturalWidth, i.naturalHeight)), c = document.createElement("canvas");
    c.width = Math.round(i.naturalWidth * k); c.height = Math.round(i.naturalHeight * k);
    c.getContext("2d").drawImage(i, 0, 0, c.width, c.height);
    said.push("@" + i.alt + " " + c.toDataURL("image/webp", 0.84) + "@");
  }
  document.body.textContent = said.join(" ");
};
</script>"""


def smaller_pictures(files: Dict[str, bytes]) -> Dict[str, bytes]:
    """The same pictures as WebP, at most 1600 pixels: about a fifth of the size. Made by the browser in its closed-off room; it also drops all data hidden in
    a photo, such as a place. Only the ones that became smaller; {} without a browser."""
    browser = find_browser()
    if browser is None or not shutil.which("bwrap") or not files:
        return {}
    out: Dict[str, bytes] = {}
    names = [n for n in files if re.fullmatch(r"[a-z0-9-]+\.(?:jpg|png)", n)]
    with tempfile.TemporaryDirectory(prefix="small_") as td:
        for n in names:
            (Path(td) / n).write_bytes(files[n])
        for part in (names[i:i + 6] for i in range(0, len(names), 6)):
            (Path(td) / "index.html").write_text(_SMALLER.replace("IMAGES", "".join(f'<img src="/{n}" alt="{n}">' for n in part)), encoding="utf-8")
            script = ("python3 -m http.server 8080 --bind 127.0.0.1 --directory /work/site >/dev/null 2>&1 &\nsleep 1\n"
                      f"timeout 40 {shlex.quote('/opt/browser/' + browser.name)} --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage --no-first-run "
                      "--user-data-dir=/tmp/profile --virtual-time-budget=5000 --dump-dom http://127.0.0.1:8080/ 2>/dev/null")
            _ok, said = _run([*browser_room(browser), "--ro-bind", td, "/work/site", "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp", "--", "sh", "-c", script], 50)
            for name, data in re.findall(r"@([a-z0-9-]+\.(?:jpg|png)) data:image/webp;base64,([A-Za-z0-9+/=]+)@", said):
                raw = base64.b64decode(data)
                if name in files and 1000 < len(raw) < len(files[name]):
                    out[name] = raw
    return out
