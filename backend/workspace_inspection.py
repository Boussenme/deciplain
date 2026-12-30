"""Bounded, owner-only workspace inspection; no agent commands or raw log access."""
from __future__ import annotations

from contextlib import ExitStack, closing, contextmanager
import difflib
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import threading
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from backend.orchestrator_security import sanitize_api_payload, sanitize_text_for_api
from backend.platform_support.file_security import nofollow_flag
from integration.project_verifier import DEFAULT_EXCLUDE_PATHS


MAX_PREVIEW = 64 * 1024
MAX_SCAN = 5000
MAX_GIT_OUTPUT = 1024 * 1024
MAX_HISTORY = 50
_PRIVATE_NAMES = frozenset({
    ".ssh", ".gnupg", ".aws", ".kube", ".docker", ".config", ".deciplain", ".codex",
    ".claude", ".gemini", ".antigravity", "system_orchestrator", "orchestrator_state", "keyrings", "keychains",
    ".npmrc", ".pypirc", ".netrc", ".git-credentials", ".credentials", "credentials",
    ".envrc", ".htpasswd", ".password-store", ".secrets", "secrets", "secret", ".token", ".tokens",
    "operator.key", "auth.json", "token.json", "tokens.json",
})
_PRIVATE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "*.kdbx", "id_rsa*", "id_ed25519*",
    "*credential*.json", "*secret*.json", "service-account*.json", "*.sqlite*", "*.log", "*.log.*",
    "service_account*.json", "*credential*.yml", "*credential*.yaml", "*credential*.toml",
    "secrets.*", "*.secret",
)
_EXCLUDED = tuple(p.lower() for p in DEFAULT_EXCLUDE_PATHS) + _PRIVATE_PATTERNS


def _parts(path: str, *, allow_root: bool = False) -> tuple[str, ...]:
    if allow_root and path == "":
        return ()
    parts = tuple(path.split("/"))
    if (
        len(path) > 2048 or any(p in ("", ".", "..") for p in parts)
        or "\\" in path or ":" in path
        or any(p.rstrip(" .") != p for p in parts)
        or any(ord(ch) < 32 or 0x7F <= ord(ch) <= 0x9F or 0xD800 <= ord(ch) <= 0xDFFF for ch in path)
    ):
        raise HTTPException(403, "Invalid workspace-relative path.")
    for part in parts:
        lower = part.lower()
        if lower in _PRIVATE_NAMES or any(fnmatch.fnmatchcase(lower, p) for p in _EXCLUDED):
            raise HTTPException(403, "This workspace path is private or excluded.")
    if sanitize_text_for_api(path) != path:
        raise HTTPException(403, "This workspace path is private or excluded.")
    return parts


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


class Workspace:
    def __init__(self, root: Path, protected: tuple[Path, ...] = ()) -> None:
        root = Path(root)
        try:
            self.root = root.resolve(strict=True)
            if root.absolute() != self.root or not self.root.is_dir():
                raise OSError("Invalid workspace")
        except OSError as exc:
            raise HTTPException(404, "The registered workspace is unavailable.") from exc
        self.protected = tuple(
            p.resolve() for p in protected if p.resolve().is_relative_to(self.root)
        )

    def validate(self, parts: tuple[str, ...], *, allow_missing: bool = False) -> Path:
        """Reject all symlink/junction components, including aliases to protected paths."""
        path = self.root.joinpath(*parts)
        if any(path.is_relative_to(p) for p in self.protected):
            raise HTTPException(403, "This workspace path is private or excluded.")
        current = self.root
        for part in parts:
            current /= part
            try:
                info = current.lstat()
            except FileNotFoundError:
                if allow_missing:
                    return path
                raise HTTPException(404, "Workspace path not found.") from None
            except OSError as exc:
                raise HTTPException(403, "Workspace path is unavailable.") from exc
            if _is_link(info):
                raise HTTPException(403, "Linked workspace paths cannot be inspected.")
        return path

    @contextmanager
    def open(self, parts: tuple[str, ...], *, directory: bool):
        path = self.validate(parts)
        # Linux/macOS: open relative to already opened directory descriptors so a concurrent path
        # replacement cannot redirect us outside the workspace between validation and open.
        if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"):
            with ExitStack() as stack:
                try:
                    dir_flags = os.O_RDONLY | nofollow_flag() | os.O_DIRECTORY
                    fd = os.open(self.root, dir_flags)
                    stack.callback(os.close, fd)
                    for index, part in enumerate(parts):
                        flags = dir_flags if directory or index < len(parts) - 1 else (
                            os.O_RDONLY | nofollow_flag() | os.O_NONBLOCK
                        )
                        fd = os.open(part, flags, dir_fd=fd)
                        stack.callback(os.close, fd)
                    info = os.fstat(fd)
                    self._check_type(info, directory=directory)
                except OSError as exc:
                    raise HTTPException(403, "Workspace path is unavailable.") from exc
                yield fd, info
            return
        # Windows has no openat. Reject reparse points before opening and verify the opened
        # file identity; a directory is scanned from its canonical path.
        if directory:
            info = path.lstat()
            self._check_type(info, directory=True)
            yield path, info
            return
        try:
            with path.open("rb") as handle:
                info = os.fstat(handle.fileno())
                self._check_type(info, directory=False)
                if path != self.validate(parts) or not os.path.samestat(info, path.lstat()):
                    raise HTTPException(403, "Workspace path changed during inspection.")
                yield handle.fileno(), info
        except OSError as exc:
            raise HTTPException(403, "Workspace path is unavailable.") from exc

    @staticmethod
    def _check_type(info: os.stat_result, *, directory: bool) -> None:
        allowed = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
        # A hard link could expose a private file under a harmless workspace name.
        if not allowed or _is_link(info) or (not directory and info.st_nlink > 1):
            raise HTTPException(403, "Workspace path is not an inspectable file or directory.")

    def files(self, path: str, offset: int, limit: int) -> dict[str, Any]:
        parts = _parts(path, allow_root=True)
        entries: list[dict[str, Any]] = []
        truncated = False
        with self.open(parts, directory=True) as (directory, _):
            with os.scandir(directory) as items:
                for index, item in enumerate(items):
                    if index >= MAX_SCAN:
                        truncated = True
                        break
                    rel = "/".join((*parts, item.name))
                    try:
                        self.validate(_parts(rel))
                        info = item.stat(follow_symlinks=False)
                        directory_item = stat.S_ISDIR(info.st_mode)
                        self._check_type(info, directory=directory_item)
                    except (OSError, HTTPException):
                        continue
                    entries.append({
                        "name": item.name, "path": rel, "kind": "directory" if directory_item else "file",
                        "size": None if directory_item else info.st_size,
                    })
        entries.sort(key=lambda e: (e["kind"] != "directory", e["name"].casefold(), e["name"]))
        return {"path": path, **_page(entries, offset, limit, truncated)}

    def file(self, path: str) -> dict[str, Any]:
        parts = _parts(path)
        with self.open(parts, directory=False) as (fd, info):
            # fd may be nonblocking for special-file protection; regular files return immediately.
            with os.fdopen(os.dup(fd), "rb") as handle:
                raw = handle.read(MAX_PREVIEW + 1)
        truncated = len(raw) > MAX_PREVIEW or info.st_size > MAX_PREVIEW
        text = _decode_text(raw[:MAX_PREVIEW], truncated)
        return {"path": path, "text": text, "binary": text is None, "truncated": truncated, "size": info.st_size}

    def allowed_change(self, name: str) -> bool:
        try:
            path = self.validate(_parts(name), allow_missing=True)
            if path.exists():
                self._check_type(path.lstat(), directory=False)
            return True
        except (OSError, HTTPException):
            return False

    def is_git(self) -> bool:
        git_path = self.root / ".git"
        if not shutil.which("git"):
            return False
        try:
            info = git_path.lstat()
        except OSError:
            return False
        if _is_link(info):
            return False
        if stat.S_ISDIR(info.st_mode):
            # Standard repository; a commondir redirect is only valid for a registered Git worktree.
            return not (git_path / "commondir").exists()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 2048:
            return False
        # A linked worktree legitimately keeps metadata outside its working directory. Require
        # Git's reciprocal worktree pointer so a project cannot point at an unrelated repository.
        try:
            with git_path.open("rb") as handle:
                directive = handle.read(2049).decode("utf-8").strip()
            if not directive.startswith("gitdir: "):
                return False
            gitdir = (self.root / directive.removeprefix("gitdir: ")).resolve(strict=True)
            backlink = gitdir / "gitdir"
            if not backlink.is_file() or backlink.is_symlink() or backlink.stat().st_size > 2048:
                return False
            with backlink.open("rb") as handle:
                linked_path = Path(handle.read(2049).decode("utf-8").strip())
            return (gitdir / linked_path).resolve(strict=True) == git_path
        except (OSError, ValueError, UnicodeDecodeError):
            return False


def _decode_text(raw: bytes, truncated: bool) -> str | None:
    if b"\x00" in raw or any(b < 9 or (13 < b < 32) for b in raw):
        return None
    try:
        return sanitize_text_for_api(raw.decode("utf-8"))
    except UnicodeDecodeError as exc:
        if truncated and exc.reason == "unexpected end of data":
            return sanitize_text_for_api(raw[:exc.start].decode("utf-8"))
        return None


def _page(entries: list[dict[str, Any]], offset: int, limit: int, truncated: bool) -> dict[str, Any]:
    stop = offset + limit
    return {"entries": entries[offset:stop], "next_offset": stop if stop < len(entries) else None, "truncated": truncated}


def _git(workspace: Workspace, args: list[str], *, maximum: int, filters_disabled: bool = False) -> tuple[bytes, bool]:
    executable = shutil.which("git")
    if executable is None:
        raise HTTPException(503, "Git is unavailable.")
    env = {k: v for k, v in os.environ.items() if k in {
        "PATH", "HOME", "SYSTEMROOT", "SystemRoot", "WINDIR", "LANG", "LC_ALL", "TEMP", "TMP", "TMPDIR",
    }}
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0",
        "GIT_CEILING_DIRECTORIES": str(workspace.root.parent),
        "GIT_NO_LAZY_FETCH": "1",
    })
    command = [
        executable, "--no-pager", "--literal-pathspecs", "-c", "core.fsmonitor=false",
        "-c", "core.untrackedCache=false", "-c", "diff.external=", "-c", "core.hooksPath=" + os.devnull,
        "-c", "core.attributesFile=" + os.devnull, "-c", "protocol.allow=never",
        "-C", str(workspace.root), "--work-tree", str(workspace.root),
    ]
    # A repository may define external clean filters, which even read-only status/diff
    # can invoke. Determine the configured names with command-free config plumbing and
    # override all filter commands. No checkout or caller-supplied Git arguments.
    if not filters_disabled:
        names, cut = _git(workspace, ["config", "--list", "--name-only", "-z", "--includes"],
                          maximum=MAX_PREVIEW, filters_disabled=True)
        if cut:
            raise HTTPException(503, "Git configuration is too large to inspect safely.")
        filters = set()
        for raw_name in names.split(b"\x00"):
            try:
                name = raw_name.decode("utf-8")
            except UnicodeDecodeError:
                raise HTTPException(503, "Git configuration cannot be inspected safely.") from None
            if name.lower().startswith("filter.") and "." in name[7:]:
                filters.add(name.rsplit(".", 1)[0])
        for name in sorted(filters):
            command.extend(["-c", name + ".clean=", "-c", name + ".smudge=", "-c", name + ".process=",
                            "-c", name + ".required=false"])
    command.extend(args)
    captured = bytearray()
    try:
        with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            assert process.stdout is not None

            def read() -> None:
                captured.extend(process.stdout.read(maximum + 1))
                if len(captured) > maximum:
                    try:
                        process.kill()
                    except OSError:
                        pass

            reader = threading.Thread(target=read, daemon=True)
            reader.start()
            try:
                code = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise HTTPException(503, "Git inspection timed out.") from None
            finally:
                reader.join(timeout=1)
            truncated = len(captured) > maximum
            if reader.is_alive() or (code != 0 and not truncated):
                raise HTTPException(503, "Git could not inspect this workspace.")
    except OSError as exc:
        raise HTTPException(503, "Git could not inspect this workspace.") from exc
    return bytes(captured[:maximum]), truncated


def _git_changes(workspace: Workspace) -> tuple[list[dict[str, Any]], bool]:
    raw, truncated = _git(workspace, [
        "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=all", "--no-renames",
    ], maximum=MAX_GIT_OUTPUT)
    entries = []
    for record in raw.split(b"\x00")[:-1]:
        try:
            status, name = record[:2].decode("ascii"), record[3:].decode("utf-8")
        except UnicodeDecodeError:
            continue
        if workspace.allowed_change(name):
            entries.append({"path": name, "status": status.strip()})
    return entries[:MAX_SCAN], truncated or len(entries) > MAX_SCAN


def _connection(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    connection.row_factory = sqlite3.Row
    return connection


def _agent_changes(workspace: Workspace, db_path: Path, project_id: str) -> tuple[list[dict[str, Any]], bool]:
    changes: dict[str, dict[str, Any]] = {}
    truncated = False
    sources = (
        ("promotion_journals", "file_manifest_json", "AND status = 'COMMITTED'"),
        ("external_agent_runs", "modified_files_json", ""),
    )
    with closing(_connection(db_path)) as conn:
        for table, column, condition in sources:
            rows = conn.execute(
                f"SELECT substr({column}, 1, ?) AS data, length({column}) AS size FROM {table} "
                f"WHERE project_id = ? {condition} ORDER BY rowid DESC LIMIT ?",
                (MAX_PREVIEW + 1, project_id, MAX_HISTORY + 1),
            ).fetchall()
            truncated |= len(rows) > MAX_HISTORY
            for row in rows[:MAX_HISTORY]:
                if row["size"] > MAX_PREVIEW:
                    truncated = True
                    continue
                try:
                    paths = json.loads(row["data"] or "[]")
                except (TypeError, ValueError):
                    continue
                if (table == "promotion_journals" and not isinstance(paths, dict)) or (
                    table == "external_agent_runs" and not isinstance(paths, list)
                ):
                    continue
                for path in paths:
                    if len(changes) >= MAX_SCAN:
                        return list(changes.values()), True
                    if not isinstance(path, str) or path in changes or not workspace.allowed_change(path):
                        continue
                    status = "reported"
                    if table == "promotion_journals":
                        if not isinstance(paths[path], dict):
                            continue
                        status = "M" if paths[path].get("existed_before") else "A"
                    changes[path] = {"path": path, "status": status}
    return list(changes.values()), truncated


def _changes(workspace: Workspace, db_path: Path, project_id: str, offset: int, limit: int) -> dict[str, Any]:
    source = "git" if workspace.is_git() else "agent"
    if source == "git":
        entries, truncated = _git_changes(workspace)
    else:
        entries, truncated = _agent_changes(workspace, db_path, project_id)
    return {"source": source, **_page(entries, offset, limit, truncated)}


def _new_file_diff(workspace: Workspace, path: str, *, source: str) -> dict[str, Any]:
    preview = workspace.file(path)
    text = preview["text"]
    diff = None if text is None else "".join(difflib.unified_diff(
        [], text.splitlines(keepends=True), fromfile="/dev/null", tofile=f"b/{path}",
    ))
    truncated = preview["truncated"] or (diff is not None and len(diff) > MAX_PREVIEW)
    return {"path": path, "text": diff[:MAX_PREVIEW] if diff is not None else None,
            "truncated": truncated, "source": source}


def _agent_diff(workspace: Workspace, path: str, db_path: Path, project_id: str, state_dir: Path) -> dict[str, Any]:
    result = {"path": path, "text": None, "truncated": False, "source": "agent"}
    # A committed promotion may retain an exact pre-image. Only read that particular verified backup;
    # external-agent reported paths by themselves do not establish a historical baseline.
    with closing(_connection(db_path)) as conn:
        rows = conn.execute(
            "SELECT substr(file_manifest_json, 1, ?) AS manifest, length(file_manifest_json) AS size "
            "FROM promotion_journals WHERE project_id = ? AND status = 'COMMITTED' ORDER BY rowid DESC LIMIT ?",
            (MAX_PREVIEW + 1, project_id, MAX_HISTORY),
        ).fetchall()
    for row in rows:
        if row["size"] > MAX_PREVIEW:
            continue
        try:
            manifest = json.loads(row["manifest"])
        except (TypeError, ValueError):
            continue
        record = manifest.get(path) if isinstance(manifest, dict) else None
        if not isinstance(record, dict):
            continue
        if record.get("existed_before") is False:
            if not workspace.root.joinpath(*_parts(path)).exists():
                return result
            return _new_file_diff(workspace, path, source="agent")
        if record.get("existed_before") is not True:
            return result
        try:
            backup_root = state_dir / "promotion_backups"
            relative_backup = Path(record["backup_path"]).relative_to(backup_root).as_posix()
            backup = Workspace(backup_root)
            with backup.open(_parts(relative_backup), directory=False) as (fd, info):
                with os.fdopen(os.dup(fd), "rb") as handle:
                    before_raw = handle.read(MAX_PREVIEW + 1)
        except (HTTPException, KeyError, TypeError, ValueError, OSError):
            return result
        if info.st_size > MAX_PREVIEW or len(before_raw) > MAX_PREVIEW:
            return {**result, "truncated": True}
        if hashlib.sha256(before_raw).hexdigest() != record.get("backup_sha256"):
            return result
        before = _decode_text(before_raw, False)
        if workspace.root.joinpath(*_parts(path)).exists():
            preview = workspace.file(path)
            if preview["truncated"]:
                return {**result, "truncated": True}
            after = preview["text"]
        else:
            after = ""
        if before is None or after is None:
            return result
        patch = "".join(difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True),
            fromfile=f"a/{path}", tofile=f"b/{path}",
        ))
        return {**result, "text": patch[:MAX_PREVIEW], "truncated": len(patch) > MAX_PREVIEW}
    return result


def _diff(workspace: Workspace, path: str, db_path: Path, project_id: str, state_dir: Path) -> dict[str, Any]:
    if not workspace.allowed_change(path):
        raise HTTPException(403, "This workspace path is not inspectable.")
    if not workspace.is_git():
        return _agent_diff(workspace, path, db_path, project_id, state_dir)
    entries, _ = _git_changes(workspace)
    change = next((item for item in entries if item["path"] == path), None)
    if change and change["status"] == "??":
        return _new_file_diff(workspace, path, source="git")
    options = ["diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all"]
    try:
        _git(workspace, ["rev-parse", "--verify", "HEAD"], maximum=128)
    except HTTPException:
        # Initial branch: staged and working-tree patches are the only available baselines.
        staged, cut1 = _git(workspace, [*options, "--cached", "--", path], maximum=MAX_PREVIEW)
        unstaged, cut2 = _git(workspace, [*options, "--", path], maximum=MAX_PREVIEW)
        raw = (staged + unstaged)[:MAX_PREVIEW]
        truncated = cut1 or cut2 or len(staged) + len(unstaged) > MAX_PREVIEW
    else:
        raw, truncated = _git(workspace, [*options, "HEAD", "--", path], maximum=MAX_PREVIEW)
    return {"path": path, "source": "git", "text": _decode_text(raw, truncated), "truncated": truncated}


def _activity(db_path: Path, project_id: str, after: int, limit: int, *, problems: bool) -> dict[str, Any]:
    if problems:
        columns = ("a.rowid AS cursor, a.alert_id AS id, a.created_at_utc, a.alert_code AS kind, "
                   "substr(a.summary, 1, 4096) AS summary, a.task_id, a.severity")
        source = "operator_alerts a"
        extra = "AND upper(a.severity) NOT IN ('INFO', 'DEBUG')"
    else:
        columns = ("a.rowid AS cursor, a.event_id AS id, a.created_at_utc, a.event_type AS kind, "
                   "substr(a.summary, 1, 4096) AS summary, r.task_id, r.agent_kind")
        source = "external_agent_events a LEFT JOIN external_agent_runs r ON a.run_id = r.run_id AND a.project_id = r.project_id"
        extra = ""
    direction = "DESC" if after == 0 else "ASC"
    with closing(_connection(db_path)) as conn:
        rows = conn.execute(
            f"SELECT {columns} FROM {source} WHERE a.project_id = ? AND a.rowid > ? {extra} "
            f"ORDER BY a.rowid {direction} LIMIT ?",
            (project_id, after, limit + 1),
        ).fetchall()
    entries = [dict(r) for r in rows[:limit]]
    if after == 0:
        entries.reverse()
    return {"entries": entries, "next_cursor": entries[-1]["cursor"] if entries else after,
            "has_more": after != 0 and len(rows) > limit}


def mount_workspace_inspection(router: APIRouter, require_runtime: Any) -> None:
    prefix = "/projects/{project_id}/workspace"

    def context(project_id: str, request: Request):
        runtime = require_runtime()
        runtime.session_manager.require_session(request, require_csrf=False, touch_activity=False)
        return runtime, runtime.registry.resolve_project(project_id)

    def inspect(project_id: str, request: Request):
        runtime, entry = context(project_id, request)
        return entry, Workspace(entry.workspace_path, (runtime.state_root, entry.state_dir))

    def response(data: dict[str, Any]) -> JSONResponse:
        return JSONResponse(sanitize_api_payload(data), headers={"Cache-Control": "no-store"})

    @router.get(prefix + "/files")
    def files(project_id: str, request: Request, path: str = "", offset: int = Query(0, ge=0),
              limit: int = Query(100, ge=1, le=200)):
        _, workspace = inspect(project_id, request)
        return response(workspace.files(path, offset, limit))

    @router.get(prefix + "/file")
    def file(project_id: str, request: Request, path: str):
        _, workspace = inspect(project_id, request)
        return response(workspace.file(path))

    @router.get(prefix + "/changes")
    def changes(project_id: str, request: Request, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
        entry, workspace = inspect(project_id, request)
        return response(_changes(workspace, entry.db_path, entry.project_id, offset, limit))

    @router.get(prefix + "/diff")
    def diff(project_id: str, request: Request, path: str):
        entry, workspace = inspect(project_id, request)
        return response(_diff(workspace, path, entry.db_path, entry.project_id, entry.state_dir))

    @router.get(prefix + "/output")
    def output(project_id: str, request: Request, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
        _, entry = context(project_id, request)
        return response(_activity(entry.db_path, entry.project_id, after, limit, problems=False))

    @router.get(prefix + "/problems")
    def problems(project_id: str, request: Request, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
        _, entry = context(project_id, request)
        return response(_activity(entry.db_path, entry.project_id, after, limit, problems=True))
