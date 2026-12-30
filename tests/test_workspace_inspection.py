"""Offline regression tests for owner-only workspace browsing and activity."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.orchestrator_api import create_orchestrator_router
from backend.orchestrator_security import ExplicitProjectRegistry, OwnerSessionManager
from backend.workspace_inspection import MAX_PREVIEW
from integration.project_store import ProjectStateStore


class WorkspaceInspectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.state = self.root / "state"
        self.registry = ExplicitProjectRegistry(self.state)
        self.entry = self.registry.register_project(
            project_id="demo", workspace_path=self.workspace, db_path=self.state / "demo" / "orchestrator.db",
            read_only_workspace=True,
        )
        self.store = ProjectStateStore(self.entry.db_path, enable_orchestrator_v2_schema=True)
        self.store.create_or_load_project(
            project_id="demo", objective="Inspect project", constraints=[], workspace_path=str(self.workspace),
            active_luna_model="guide", active_sol_model="architect",
        )
        self.sessions = OwnerSessionManager(owner_actor="local_owner", allow_testclient=True)
        runtime = SimpleNamespace(
            session_manager=self.sessions, registry=self.registry, state_root=self.state,
        )
        app = FastAPI()
        app.include_router(create_orchestrator_router(lambda: runtime))
        self.client = TestClient(app, base_url="http://127.0.0.1:8000")
        self.addCleanup(self.client.close)
        self.prefix = "/api/orchestrator/projects/demo/workspace/"

    def unlock(self):
        token, _ = self.sessions.issue_unlock_token(owner_actor="local_owner")
        response = self.client.post("/api/orchestrator/auth/unlock", json={"unlock_token": token},
                                    headers={"Origin": "http://127.0.0.1:8000"})
        self.assertEqual(response.status_code, 200, response.text)

    def get(self, route, **params):
        response = self.client.get(self.prefix + route, params=params)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()

    def test_owner_boundary_and_private_paths(self):
        (self.workspace / "app.py").write_text("print('ok')\n")
        (self.workspace / ".env").write_text("DO_NOT_EXPOSE")
        (self.workspace / "credentials.json").write_text("DO_NOT_EXPOSE")
        (self.workspace / "nested").mkdir()
        (self.workspace / "nested" / "file.txt").write_text("nested\n")
        outside = self.root / "outside.txt"
        outside.write_text("DO_NOT_EXPOSE")
        if hasattr(os, "symlink") and os.name != "nt":
            (self.workspace / "linked").symlink_to(outside)
            (self.workspace / "linked-dir").symlink_to(self.root, target_is_directory=True)
            os.link(outside, self.workspace / "hardlinked")
        self.assertEqual(self.client.get(self.prefix + "files").status_code, 401)
        self.unlock()
        self.assertEqual(self.client.get(self.prefix + "files", headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.get("/api/orchestrator/projects/unknown/workspace/files").status_code, 403)
        result = self.get("files")
        self.assertEqual([item["path"] for item in result["entries"]], ["nested", "app.py"])
        self.assertEqual(self.get("file", path="nested/file.txt")["text"], "nested\n")
        for path in ("../outside.txt", str(outside), ".env", "credentials.json", "C:/Windows/secret",
                     r"..\outside.txt", "linked", "linked-dir/outside.txt", "hardlinked"):
            response = self.client.get(self.prefix + "file", params={"path": path})
            self.assertIn(response.status_code, (403, 404), path)
            self.assertNotIn("DO_NOT_EXPOSE", response.text)

    def test_bounded_preview_binary_paging_and_redaction(self):
        self.unlock()
        (self.workspace / "large.txt").write_bytes(b"x" * (MAX_PREVIEW + 200))
        (self.workspace / "binary.png").write_bytes(b"\x89PNG\x00")
        (self.workspace / "code.py").write_text("value = 'sk-12345678901234567890'\n")
        page = self.get("files", limit=1)
        self.assertEqual(len(page["entries"]), 1)
        following = self.get("files", limit=2, offset=page["next_offset"])
        self.assertEqual(len(following["entries"]), 2)
        self.assertIsNone(following["next_offset"])
        large = self.get("file", path="large.txt")
        self.assertTrue(large["truncated"])
        self.assertEqual(len(large["text"]), MAX_PREVIEW)
        binary = self.get("file", path="binary.png")
        self.assertTrue(binary["binary"])
        self.assertIsNone(binary["text"])
        self.assertNotIn("sk-12345678901234567890", self.get("file", path="code.py")["text"])

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_git_changes_and_diff_do_not_run_checkout_filters(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.workspace), *args], check=True, capture_output=True)
        git("init")
        git("config", "user.name", "Workspace Test")
        git("config", "user.email", "workspace@example.invalid")
        (self.workspace / "app.py").write_text("old\n")
        (self.workspace / ".env").write_text("SECRET_OLD\n")
        (self.workspace / ".gitattributes").write_text("app.py filter=inspecttest\n")
        git("add", ".")
        git("commit", "-m", "initial")
        marker = self.root / "filter-ran"
        git("config", "filter.inspecttest.clean", f"touch '{marker}' && cat")
        (self.workspace / "app.py").write_text("new content\n")
        (self.workspace / ".env").write_text("SECRET_NEW\n")
        (self.workspace / "new.txt").write_text("new file\n")
        self.unlock()
        changes = self.get("changes")
        self.assertEqual(changes["source"], "git")
        self.assertEqual({item["path"] for item in changes["entries"]}, {"app.py", "new.txt"})
        diff = self.get("diff", path="app.py")
        self.assertIn("-old", diff["text"])
        self.assertIn("+new content", diff["text"])
        self.assertIn("+new file", self.get("diff", path="new.txt")["text"])
        self.assertFalse(marker.exists())
        response = self.client.get(self.prefix + "diff", params={"path": ".env"})
        self.assertEqual(response.status_code, 403)

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_git_metadata_must_belong_to_registered_workspace(self):
        other = self.root / "other"
        other.mkdir()
        def git(*args):
            return subprocess.run(["git", "-C", str(other), *args], check=True, capture_output=True)
        git("init")
        git("config", "user.name", "Workspace Test")
        git("config", "user.email", "workspace@example.invalid")
        (other / "app.py").write_text("other\n")
        git("add", ".")
        git("commit", "-m", "initial")
        self.unlock()
        (self.workspace / ".git").write_text(f"gitdir: {other / '.git'}\n")
        # A fabricated pointer must not reveal the unrelated repository's baseline.
        self.assertEqual(self.get("changes")["source"], "agent")
        (self.workspace / ".git").unlink()
        self.workspace.rmdir()
        git("worktree", "add", "-b", "inspection-test", str(self.workspace))
        (self.workspace / "app.py").write_text("worktree\n")
        self.assertEqual(self.get("changes")["source"], "git")
        self.assertIn("+worktree", self.get("diff", path="app.py")["text"])

    def test_non_git_evidence_and_paged_activity(self):
        self.unlock()
        (self.workspace / "changed.py").write_text("after\n")
        self.store.create_external_agent_run(
            run_id="run1", project_id="demo", task_id="task1", task_revision=1, agent_kind="codex",
            grant_id=None, status="RUNNING", resume_session_id=None, git_head_before=None, command_argv=[],
        )
        self.store.update_external_agent_run("run1", modified_files=["changed.py", ".env", "../outside.txt"])
        for seq in range(1, 4):
            self.store.record_external_agent_event(
                run_id="run1", project_id="demo", seq=seq, event_type="OUTPUT", summary=f"message {seq}",
                raw_redacted={"text": "PRIVATE_RAW_LOG"},
            )
        self.store.record_operator_alert(
            project_id="demo", task_id="task1", alert_code="PROVIDER_FAILED", severity="ERROR",
            summary="Temporary provider failure", details={"private": "PRIVATE_RAW_LOG"},
        )
        changes = self.get("changes")
        self.assertEqual(changes["source"], "agent")
        self.assertEqual(changes["entries"], [{"path": "changed.py", "status": "reported"}])
        self.assertIsNone(self.get("diff", path="changed.py")["text"])
        initial = self.get("output", limit=2)
        self.assertEqual([e["summary"] for e in initial["entries"]], ["message 2", "message 3"])
        self.assertNotIn("PRIVATE_RAW_LOG", str(initial))
        self.store.record_external_agent_event(
            run_id="run1", project_id="demo", seq=4, event_type="OUTPUT", summary="message 4", raw_redacted={},
        )
        next_page = self.get("output", after=initial["next_cursor"])
        self.assertEqual([e["summary"] for e in next_page["entries"]], ["message 4"])
        problems = self.get("problems")
        self.assertEqual(problems["entries"][0]["kind"], "PROVIDER_FAILED")
        self.assertNotIn("PRIVATE_RAW_LOG", str(problems))
        backup_dir = self.entry.state_dir / "promotion_backups" / "task1"
        backup_dir.mkdir(parents=True)
        backup = backup_dir / "bak_000_changed.py.bak"
        backup.write_text("before\n")
        self.store.create_promotion_journal(
            project_id="demo", task_id="task1", task_revision=1, scope_hash="scope",
            artifact_id="artifact", artifact_sha256="sha", verification_id="verification",
            backup_dir=str(backup_dir), status="COMMITTED",
            file_manifest={"changed.py": {
                "existed_before": True, "backup_path": str(backup),
                "backup_sha256": hashlib.sha256(b"before\n").hexdigest(),
            }},
        )
        patch = self.get("diff", path="changed.py")
        self.assertIn("-before", patch["text"])
        self.assertIn("+after", patch["text"])
        backup.write_text("tampered\n")
        self.assertIsNone(self.get("diff", path="changed.py")["text"])
        # Errors remain accessible even if a missing workspace is the cause of the failure.
        self.workspace.rename(self.root / "unavailable")
        self.assertEqual(self.get("problems")["entries"][0]["kind"], "PROVIDER_FAILED")
