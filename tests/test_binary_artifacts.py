"""Regression coverage for lost binary images from coding agents (ShirtTalk)."""
from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from integration import file_content, head_start
from integration.external_agent_controller import (
    ExternalAgentRunResult,
    collect_and_validate_staging_modifications,
    build_partial_diff_summary,
)
from integration.project_store import ProjectStateStore
from integration.project_verifier import (
    IsolatedProjectVerifier,
    ProjectVerificationContract,
    compute_extracted_file_hashes,
    extract_untrusted_file_blocks,
    hash_workspace_tree_filtered,
    rollback_promoted_files,
    verify_workspace_matches_manifest,
)
from integration.work_report import build_report, guide_payload

RED = base64.b64decode("UklGRhwAAABXRUJQVlA4TA8AAAAvAUAAAAcQ/Y/+ByKi/wEA")
BLUE = base64.b64decode("UklGRhwAAABXRUJQVlA4TA8AAAAvAUAAAAcQ0f/+ByKi/wEA")
COVER = "photos/cover.webp"
NEW = "photos/new.webp"


def artifact(files):
    result = ExternalAgentRunResult(**{f.name: None for f in dataclasses.fields(ExternalAgentRunResult)
                                      if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING})
    result.proposed_files = files
    return result.to_artifact_payload_json()


class BinaryArtifactsTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.workspace = self.root / "workspace"
        self.staging = self.root / "staging"
        for folder in (self.workspace, self.staging):
            (folder / "photos").mkdir(parents=True)
            (folder / COVER).write_bytes(RED)
        self.contract = ProjectVerificationContract(
            project_name="test", allowed_write_paths=("photos/",), forbidden_paths=("tests/",),
            acceptance_criteria=("new photo is byte-exact",), test_commands=(("python3", "-m", "unittest", "discover", "-s", "tests"),),
        )
        self.baseline = hash_workspace_tree_filtered(self.staging)

    def collect(self, scope=("photos/",)):
        files, refused, _, _ = collect_and_validate_staging_modifications(
            staging_dir=self.staging, baseline_hashes=self.baseline, git_head_before=None,
            task_scope_paths=scope, contract=self.contract,
        )
        return files, refused

    def test_byte_exact_staging_verification_and_promotion(self):
        (self.staging / COVER).write_bytes(BLUE)
        (self.staging / NEW).write_bytes(RED)
        files, refused = self.collect()
        self.assertEqual(refused, [])
        self.assertEqual(file_content.file_bytes(COVER, files[COVER]), BLUE)
        self.assertEqual(file_content.file_bytes(NEW, files[NEW]), RED)
        tests = self.workspace / "tests"
        tests.mkdir()
        (tests / "test_pixels.py").write_text(
            "import unittest\nfrom pathlib import Path\n"
            "class PhotoTests(unittest.TestCase):\n"
            f"    def test_photo(self):\n        self.assertEqual(Path('{COVER}').read_bytes(), {BLUE!r})\n"
            f"        self.assertEqual(Path('{NEW}').read_bytes(), {RED!r})\n",
            encoding="utf-8",
        )
        verifier = IsolatedProjectVerifier()
        result = verifier.verify_proposal(workspace_dir=self.workspace, contract=self.contract, model_output=artifact(files), task_scope_paths=("photos/",))
        self.assertTrue(result.passed, result.sanitized_feedback)
        self.assertEqual((self.workspace / COVER).read_bytes(), RED)
        hashes = compute_extracted_file_hashes(result.extracted_files)
        self.assertEqual(hashes[COVER], hashlib.sha256(BLUE).hexdigest())
        manifest = verifier.build_promotion_manifest_and_backups(self.workspace, self.contract, result.extracted_files, self.root / "journal", expected_file_hashes=hashes)
        verifier.promote_verified_files(self.workspace, self.contract, result.extracted_files, expected_file_hashes=hashes, backup_manifest=manifest)
        self.assertEqual((self.workspace / COVER).read_bytes(), BLUE)
        self.assertEqual((self.workspace / NEW).read_bytes(), RED)
        self.assertEqual(verify_workspace_matches_manifest(self.workspace, manifest), (True, []))
        rollback_promoted_files(self.workspace, manifest)
        self.assertEqual((self.workspace / COVER).read_bytes(), RED)
        self.assertFalse((self.workspace / NEW).exists())

    def test_reject_scope_symlink_invalid_format_size_and_hash(self):
        (self.staging / NEW).write_bytes(BLUE)
        files, refused = self.collect((COVER,))
        self.assertEqual((files, refused), ({}, [NEW]))
        (self.staging / NEW).write_text("not a photograph", encoding="utf-8")
        self.assertIn("INVALID_IMAGE_FORMAT", self.collect()[1][0])
        (self.staging / NEW).write_bytes(BLUE)
        with patch.object(file_content, "MAX_IMAGE_BYTES", 10):
            self.assertIn("IMAGE_SIZE_LIMIT", self.collect()[1][0])
        files = {NEW: file_content.image_content(NEW, BLUE)}
        encoded = artifact(files)
        corrupted = encoded.replace(hashlib.sha256(BLUE).hexdigest(), "0" * 64)
        self.assertIn("BINARY_INTEGRITY_ERROR", extract_untrusted_file_blocks(corrupted, self.contract)[1][0])
        wrong_suffix = encoded.replace(NEW, "photos/new.py")
        self.assertIn("UNSUPPORTED_BINARY_FILE", extract_untrusted_file_blocks(wrong_suffix, self.contract)[1][0])
        (self.workspace / NEW).symlink_to(self.workspace / COVER)
        with self.assertRaisesRegex(PermissionError, "SYMLINK_PROPOSAL_PATH"):
            IsolatedProjectVerifier.promote_verified_files(self.workspace, self.contract, files)
        self.assertEqual((self.workspace / COVER).read_bytes(), RED)

    def test_promotion_failure_restores_bytes_and_new_files(self):
        files = {COVER: file_content.image_content(COVER, BLUE), NEW: file_content.image_content(NEW, RED)}
        def fail_after_second(idx, rel, dest):
            if idx == 1:
                raise RuntimeError("stop here")
        for durable in (False, True):
            verifier = IsolatedProjectVerifier()
            manifest = verifier.build_promotion_manifest_and_backups(self.workspace, self.contract, files, self.root / "journal") if durable else None
            with self.assertRaisesRegex(RuntimeError, "stop here"):
                verifier.promote_verified_files(self.workspace, self.contract, files, backup_manifest=manifest, after_each_replace_hook=fail_after_second)
            self.assertEqual((self.workspace / COVER).read_bytes(), RED)
            self.assertFalse((self.workspace / NEW).exists())

    def test_handoff_headstart_review_and_legacy_text(self):
        files = {NEW: file_content.image_content(NEW, BLUE), "photos/readme.md": "Photo notes\n"}
        stored = ProjectStateStore(self.root / "project.db")
        stored.create_or_load_project(project_id="demo", objective="test", constraints=[], workspace_path=str(self.workspace),
                                      active_luna_model="test", active_sol_model="test")
        task = stored.save_planned_tasks("demo", [{"task_id": "t", "title": "photo", "description": "replace photo",
                                                    "assigned_role": "sol", "scope_paths": ["photos/"]}])[0]
        row = stored.create_external_agent_handoff(project_id="demo", task_id="t", task_revision=1, scope_hash=task["scope_hash"], source_agent_kind="claude_code",
                                                   target_agent_kind="antigravity", reason="test", partial_files=files)
        recovered = stored.get_external_agent_handoff(row["handoff_id"])
        self.assertEqual(recovered["partial_files"], files)
        self.assertEqual(recovered["partial_file_hashes"][NEW], hashlib.sha256(BLUE).hexdigest())
        head_start.keep(self.root, task, recovered["partial_files"], finished=True, run_id="a")
        kept = head_start.take(self.root, task)
        self.assertEqual(head_start.beside_the_site(kept["files"], self.workspace), (files, []))
        extracted, errors = extract_untrusted_file_blocks(artifact(files), self.contract)
        self.assertEqual((extracted, errors), (files, []))
        guide = guide_payload(task=task, acceptance_criteria=[], files=files, coder_summary="", checks={})
        report = build_report(files=files, coder_summary="", guide=None)
        diff = build_partial_diff_summary(self.workspace, files)
        for summary in (json.dumps(guide), json.dumps(report), diff):
            self.assertIn("Binary image", summary)
            self.assertNotIn(files[NEW]["data"], summary)
        # Existing text-only handoffs still have the same content SHA-256 and read without migration.
        self.assertEqual(recovered["partial_file_hashes"]["photos/readme.md"], hashlib.sha256(b"Photo notes\n").hexdigest())


if __name__ == "__main__":
    unittest.main()
