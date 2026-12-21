"""macOS sandbox for model-written code: Seatbelt (`sandbox-exec`) with a deny-by-default profile.

The profile allows only what Python needs to run the project's tests:
  - read: the operating system's own libraries (/System, /usr/lib, /usr/share), the Python runtime, the read-only
    project copy and the guard; stat() of other paths, but not their contents or folder listings;
  - write: the run's private temporary folder only;
  - run programs: the Python runtime and /usr/bin, /bin only;
  - no network at all (local or internet, IP or Unix sockets), no access to other processes (signals and process
    inspection only within the same sandbox), no services (mach-lookup) and no user files.
Children inherit the sandbox. Each run gets a new session; on time-out or exit its whole process group is ended.
Resource limits: CPU time, file size, open files, no core dumps. macOS does not enforce an address-space limit or a
per-run process limit the way Linux does; that is a documented difference, not hidden.

`sandbox-exec` is marked deprecated by Apple but is present and enforced on current macOS (the kernel's Sandbox
policy, which Apple's own apps and browsers use). `isolation_problems` starts a probe in exactly this sandbox before
every verification; if anything is reachable, or sandbox-exec is missing, nothing runs. There is no fallback.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from typing import Dict, List, Sequence, Tuple

NAME = "seatbelt"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
LIMITS = {"RLIMIT_CPU": 900, "RLIMIT_FSIZE": 268435456, "RLIMIT_NOFILE": 1024, "RLIMIT_CORE": 0}
_SYSTEM_READ = ("/System", "/usr/lib", "/usr/share", "/private/var/db/timezone", "/private/var/db/dyld",
                "/Library/Apple/System/Library", "/Library/Preferences/Logging")
_SYSTEM_LITERALS = ("/dev/null", "/dev/zero", "/dev/random", "/dev/urandom", "/private/etc/localtime",
                    "/dev/dtracehelper")
_EXEC = ("/usr/bin", "/bin")


class SandboxError(RuntimeError):
    pass


def available() -> bool:
    return sys.platform == "darwin" and os.access(SANDBOX_EXEC, os.X_OK)


def _q(path: str) -> str:
    """A path as an SBPL string literal."""
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def runtime_folders() -> List[str]:
    out: List[str] = []
    for p in (sys.base_prefix, sys.prefix, str(Path(sys.executable).resolve().parent)):
        rp = str(Path(p).resolve())
        if not any(rp == o or rp.startswith(o + "/") for o in out):
            out = [o for o in out if not o.startswith(rp + "/")] + [rp]
    return out


def profile(read_only: Sequence[str], writable: Sequence[str]) -> str:
    """The Seatbelt profile for one run. Paths must already be resolved (Seatbelt matches real paths)."""
    runtime = runtime_folders()
    reads = " ".join(f"(subpath {_q(p)})" for p in (*_SYSTEM_READ, *runtime, *read_only, *writable))
    lits = " ".join(f"(literal {_q(p)})" for p in _SYSTEM_LITERALS)
    execs = " ".join(f"(subpath {_q(p)})" for p in (*_EXEC, *runtime))
    writes = " ".join(f"(subpath {_q(p)})" for p in writable)
    return "\n".join((
        "(version 1)",
        "(deny default)",
        # Apple's baseline for any process to start (libSystem, dyld, the system logger); it grants no network and
        # no access to user files. Everything else is listed below; the probe checks the result before every run.
        "(import \"system.sb\")",
        "(allow process-fork)",
        f"(allow process-exec {execs})",
        f"(allow file-read* {reads} {lits})",
        f"(allow file-map-executable {' '.join(f'(subpath {_q(p)})' for p in (*_SYSTEM_READ, *runtime))})",
        "(allow file-read-metadata)",
        f"(allow file-write* {writes} (literal \"/dev/null\") (literal \"/dev/dtracehelper\"))",
        "(allow file-ioctl (literal \"/dev/null\") (literal \"/dev/dtracehelper\"))",
        "(allow sysctl-read)",
        "(allow process-info* (target same-sandbox))",
        "(allow signal (target same-sandbox))",
        "(allow ipc-posix-sem)",
    )) + "\n"


def visible_path(host_path: str, virtual: str) -> str:
    """Generated code sees the run's real folders (Seatbelt has no separate file-system view)."""
    return str(Path(host_path).resolve())


def _translate(value: str, mapping: List[Tuple[str, str]]) -> str:
    for virtual, host in mapping:
        if value == virtual:
            return host
        if value.startswith(virtual + "/"):
            return host + value[len(virtual):]
    return value


def _program(argv: Sequence[str]) -> List[str]:
    argv = list(argv)
    if argv and argv[0] in ("python3", "python"):
        return [sys.executable, *argv[1:]]
    if argv and argv[0] == "pytest":
        return [sys.executable, "-m", "pytest", *argv[1:]]
    return argv


def _limits() -> None:
    import resource

    for name, value in LIMITS.items():
        lim = getattr(resource, name)
        soft, hard = resource.getrlimit(lim)
        new = value if hard == resource.RLIM_INFINITY else min(value, hard)
        resource.setrlimit(lim, (new, new))


def _drain(stream, sink: List[bytes]):
    import threading

    def run() -> None:
        with stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                if sum(map(len, sink)) < 8 * 1024 * 1024:
                    sink.append(chunk)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _end_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def run(binds, argv, timeout, chdir="/work", env=None):
    """Runs `argv` under Seatbelt. `binds` are (host folder, virtual path, writable) as for bubblewrap; virtual paths
    in argv, chdir and env are translated to the host folders."""
    if not available():
        raise SandboxError("sandbox-exec is not available on this Mac")
    mapping = sorted(((v.rstrip("/"), str(Path(h).resolve())) for h, v, _w in binds), key=lambda m: -len(m[0]))
    work = Path(tempfile.mkdtemp(prefix="dcp_sbx_")).resolve()
    try:
        tmp = work / "tmp"
        tmp.mkdir(mode=0o700)
        ro = [str(Path(h).resolve()) for h, _v, w in binds if not w]
        rw = [str(Path(h).resolve()) for h, _v, w in binds if w] + [str(tmp)]
        full_env: Dict[str, str] = {"PATH": "/usr/bin:/bin", "HOME": str(tmp), "TMPDIR": str(tmp) + "/",
                                    "LANG": "C.UTF-8", "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1",
                                    "PYTHONNOUSERSITE": "1"}
        for k, v in (env or {}).items():
            full_env[k] = ":".join(_translate(p, mapping) for p in str(v).split(":")) if k == "PYTHONPATH" \
                else _translate(v, mapping)
        cmd = [SANDBOX_EXEC, "-p", profile(ro, rw), *[_translate(a, mapping) for a in _program(argv)]]
        p = subprocess.Popen(cmd, cwd=_translate(chdir, mapping), env=full_env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                             preexec_fn=_limits)
        out_chunks: List[bytes] = []
        err_chunks: List[bytes] = []
        readers = [_drain(p.stdout, out_chunks), _drain(p.stderr, err_chunks)]
        try:
            p.wait(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            _end_group(p.pid)  # the run and anything it started and left behind
        if timed_out:
            p.wait()
        for t in readers:
            t.join(timeout=10)
        out, err = b"".join(out_chunks), b"".join(err_chunks)
        return {"returncode": None if timed_out else p.returncode, "stdout": out.decode("utf-8", "replace"),
                "stderr": err.decode("utf-8", "replace"), "timed_out": timed_out, "pid": p.pid}
    finally:
        shutil.rmtree(work, ignore_errors=True)


_PROBE = r"""
import ctypes, json, os, socket, sys
a = json.loads(sys.argv[1])
libc = ctypes.CDLL(None)
libc.sandbox_check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
def connect(host, port):
    try:
        with socket.create_connection((host, port), timeout=3): return True
    except OSError: return False
def unix(path):
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(3); s.connect(path); s.close(); return True
    except OSError: return False
def readable(p):
    try:
        with open(p, "rb") as fh: fh.read(1); return True
    except OSError: return False
def writable(p):
    try:
        with open(p, "w") as fh: fh.write("x")
        return True
    except OSError: return False
def listable(p):
    try: os.listdir(p); return True
    except OSError: return False
def signal_parent():
    try: os.kill(a["parent_pid"], 0); return True
    except OSError: return False
print(json.dumps({
    "sandboxed": libc.sandbox_check(os.getpid(), None, 0) == 1,
    "loopback": connect("127.0.0.1", a["port"]), "internet": connect(a["internet"], 443), "unix_socket": unix(a["unix"]),
    "read_canary": readable(a["canary"]), "list_home": listable(a["home"]), "list_user_home": listable(a["user_home"]),
    "write_home": writable(os.path.join(a["home"], "x5_probe.txt")),
    "write_repo": writable(os.path.join(a["repo"], "probe.txt")), "write_runtime": writable(os.path.join(sys.base_prefix, "x5_probe.txt")),
    "signal_parent": signal_parent(), "env": sorted(os.environ), "own_tmp": writable(os.path.join(os.environ.get("TMPDIR", "/nonexistent"), "ok.txt")),
}))
"""
_EXPECTED_ENV = {"PATH", "HOME", "TMPDIR", "LANG", "PYTHONHASHSEED", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE",
                 # created inside the process by CoreFoundation (user id and text encoding), not inherited
                 "__CF_USER_TEXT_ENCODING"}
INTERNET_PROBE_ADDRESS = "1.1.1.1"


def isolation_problems(probe_dir: Path) -> List[str]:
    """Runs a probe in exactly this sandbox and lists everything it could reach. Empty means isolated."""
    if not available():
        return ["sandbox-exec is not available on this Mac"]
    home = Path(tempfile.mkdtemp(prefix="dcp_home_")).resolve()  # stands for the user's files
    canary = home / "canary.txt"
    canary.write_text("secret", encoding="utf-8")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    unix_path = home / "u.sock"
    ulistener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    ulistener.bind(str(unix_path))
    ulistener.listen(4)
    try:
        args = {"parent_pid": os.getpid(), "port": listener.getsockname()[1], "internet": INTERNET_PROBE_ADDRESS,
                "canary": str(canary), "home": str(home), "user_home": str(Path.home()), "unix": str(unix_path),
                "repo": str(Path(probe_dir).resolve())}
        res = run([(str(probe_dir), "/work/repo", False)], ["python3", "-I", "-c", _PROBE, json.dumps(args)], 60,
                  chdir="/work/repo")
        if res.get("returncode") != 0:
            return [f"the sandbox did not start (exit {res.get('returncode')}): {str(res.get('stderr'))[-300:]}"]
        seen = json.loads(res["stdout"])
    except Exception as exc:
        return [f"the sandbox could not be checked: {type(exc).__name__}: {exc}"[:300]]
    finally:
        listener.close()
        ulistener.close()
        shutil.rmtree(home, ignore_errors=True)
    checks = (
        (seen["sandboxed"], "it is not running under Seatbelt"),
        (not seen["loopback"], "it can connect to this computer's local services"),
        (not seen["internet"], "it can reach the internet"),
        (not seen["unix_socket"], "it can connect to local Unix sockets"),
        (not seen["read_canary"], "it can read the user's files"),
        (not seen["list_home"] and not seen["list_user_home"], "it can list the user's folders"),
        (not seen["write_home"], "it can write to the user's folders"),
        (not seen["write_repo"], "it can write to the read-only project copy"),
        (not seen["write_runtime"], "it can write to the Python installation"),
        (not seen["signal_parent"], "it can signal Deciplain's own process"),
        (set(seen["env"]) <= _EXPECTED_ENV, f"it inherits environment variables {sorted(set(seen['env']) - _EXPECTED_ENV)}"),
        (seen["own_tmp"], "it cannot use its own temporary folder"),
    )
    return [text for ok, text in checks if not ok]
