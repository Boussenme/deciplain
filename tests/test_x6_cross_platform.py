"""X6: cross-platform completion. Deterministic versions of behaviour that timing tests only showed on some systems."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

import requests
from urllib3.exceptions import ReadTimeoutError as Urllib3ReadTimeoutError

from client.floodgate import FloodgateClient
from config import BenchmarkConfig
from storage.db import BenchmarkDB
from tests import test_stage2_streaming_transport as stage2


class StreamingDeadlineNamingTests(unittest.TestCase):
    """The streaming read timeout is clamped to the overall deadline. When a read times out after the deadline has
    passed, the deadline is what ended the attempt and must be named, on every system and whichever timer fired first
    (macOS's loopback timing used to make the read timeout win). The outcome never depends on the name."""

    setUp = stage2.TestStage2StreamingTransport.setUp
    tearDown = stage2.TestStage2StreamingTransport.tearDown
    _reserve = stage2.TestStage2StreamingTransport._reserve

    def _run(self, *, deadline: float, stall: float):
        def chunks():
            yield stage2._sse_data({"id": "d1", "choices": [{"index": 0, "delta": {"content": '{"d":1'},
                                                             "finish_reason": None}]})
            time.sleep(stall)
            raise requests.exceptions.ConnectionError(
                Urllib3ReadTimeoutError(None, "/v1/chat/completions", "Read timed out."))

        resp = stage2.FakeStreamingResponse(status_code=200, chunk_factory=chunks)
        sess = stage2.MagicMock()
        sess.post.return_value = resp
        cfg = BenchmarkConfig(floodgate_api_key="synthetic-x6-deadline-key", default_timeout_seconds=deadline,
                              max_retries=0, use_streaming=True, stream_include_usage=True)
        db = BenchmarkDB(str(Path(self.tmp_dir) / f"x6_deadline_{deadline}.db"))
        res, bound = self._reserve(db, self.sol, self.sc_b1, rep=1, ticket_id=f"t-x6-{deadline}")
        run = FloodgateClient(config=cfg, session=sess, allow_retries=False).generate_response(
            model=self.sol, scenario=self.sc_b1, repetition_index=1, reservation_id=res, db=db,
            worst_case_micro_usd=bound)
        self.assertTrue(resp.closed)
        self.assertEqual(sess.post.call_count, 1)
        self.assertEqual(run.status, "failed_unresolved")
        self.assertIsNone(run.response_text)
        self.assertEqual(run.metrics.retry_count, 0)
        self.assertEqual(db.get_effective_liability_micro_usd(), bound)  # the charge stays unresolved either way
        return run

    def test_a_read_timeout_after_the_deadline_names_the_deadline(self) -> None:
        run = self._run(deadline=0.05, stall=0.12)
        self.assertIn("monotonic overall deadline", run.error_message or "")
        self.assertIn("timeout", (run.error_message or "").lower())

    def test_a_read_timeout_before_the_deadline_stays_a_read_timeout(self) -> None:
        run = self._run(deadline=30.0, stall=0.0)
        self.assertIn("Streaming read timeout error", run.error_message or "")
        self.assertNotIn("overall deadline", run.error_message or "")


class ProviderLatencyTests(unittest.TestCase):
    """The latency reported for a provider request is the provider's: the durable write that marks the reservation as
    dispatched (tens of milliseconds on some disks, e.g. hosted Windows) happens before the request and is not part
    of it. The write itself still happens before anything is sent."""

    setUp = stage2.TestStage2StreamingTransport.setUp
    tearDown = stage2.TestStage2StreamingTransport.tearDown
    _reserve = stage2.TestStage2StreamingTransport._reserve

    def test_a_slow_disk_is_not_reported_as_provider_latency(self) -> None:
        db = BenchmarkDB(str(Path(self.tmp_dir) / "x6_latency.db"))
        res, bound = self._reserve(db, self.sol, self.sc_b1, rep=1, ticket_id="t-x6-latency")
        order = []
        real_mark = db.mark_reservation_dispatched

        def slow_mark(reservation_id):
            time.sleep(0.15)  # a slow durable write
            real_mark(reservation_id)
            order.append("dispatched")

        db.mark_reservation_dispatched = slow_mark
        ok = stage2.MagicMock()
        ok.status_code = 200
        ok.headers = {}
        ok.json.return_value = {"choices": [{"message": {"content": "{\"ok\": true}"}}],
                                "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}}
        sess = stage2.MagicMock()

        def post(*a, **k):
            order.append("sent")
            return ok

        sess.post.side_effect = post
        cfg = BenchmarkConfig(floodgate_api_key="synthetic-x6-latency-key", max_retries=0, use_streaming=False)
        run = FloodgateClient(config=cfg, session=sess, allow_retries=False).generate_response(
            model=self.sol, scenario=self.sc_b1, repetition_index=1, reservation_id=res, db=db,
            worst_case_micro_usd=bound)
        self.assertEqual(run.status, "completed", run.error_message)
        self.assertEqual(order, ["dispatched", "sent"])  # still durably marked before the request leaves
        self.assertLess(run.metrics.execution_latency_ms, 100.0)


class KeptWriteAheadLogTests(unittest.TestCase):
    """Deciplain's WAL databases keep their log between connections (no checkpoint on close), so each operation no
    longer rewrites and re-creates it. Every commit must still be durable and visible, read-only readers must work,
    and removing a database must take its log with it."""

    def _store(self, root: Path):
        from integration.project_store import ProjectStateStore
        st = ProjectStateStore(root / "proj" / "orchestrator.db", enable_orchestrator_v2_schema=True)
        st.create_or_load_project(project_id="p", objective="", constraints=[], workspace_path=str(root),
                                  active_luna_model="a", active_sol_model="b")
        return st

    def test_commits_are_visible_from_a_new_connection_and_read_only_readers_work(self) -> None:
        from backend.platform_support import local_db
        with tempfile.TemporaryDirectory() as td:
            st = self._store(Path(td))
            conv = st.create_conversation(project_id="p", title="kept log")
            db = st.db_path
            if local_db._NO_CKPT_ON_CLOSE is not None:  # Python 3.12+: the log outlives the connections
                self.assertTrue(Path(f"{db}-wal").exists())
            raw = sqlite3.connect(db)
            try:
                titles = [r[0] for r in raw.execute("SELECT title FROM conversations")]
            finally:
                raw.close()
            self.assertIn("kept log", titles)
            ro = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                self.assertEqual(ro.execute("PRAGMA journal_mode").fetchone()[0], "wal")
                self.assertTrue(ro.execute("SELECT 1 FROM conversations WHERE conversation_id = ?",
                                           (conv["conversation_id"],)).fetchone())
            finally:
                ro.close()
            conn = st._connect()
            try:
                self.assertEqual(conn.execute("PRAGMA synchronous").fetchone()[0], 2)  # FULL: durability unchanged
                self.assertEqual(conn.execute("PRAGMA journal_size_limit").fetchone()[0], local_db.JOURNAL_SIZE_LIMIT)
            finally:
                conn.close()

    def test_removing_a_database_removes_its_log_and_a_new_one_starts_empty(self) -> None:
        from backend.platform_support.local_db import remove_database
        with tempfile.TemporaryDirectory() as td:
            st = self._store(Path(td))
            st.create_conversation(project_id="p", title="old")
            db = st.db_path
            remove_database(db)
            for suffix in ("", "-wal", "-shm", "-journal"):
                self.assertFalse(Path(f"{db}{suffix}").exists(), suffix)
            st2 = self._store(Path(td))
            self.assertEqual(st2.list_conversations(project_id="p"), [])


_SPAWNER = """
import json, subprocess
kids, refused = [], None
for i in range(100):
    try:
        kids.append(subprocess.Popen(["/bin/sleep", "20"]))
    except OSError as e:
        refused = str(e)
        break
for k in kids:
    k.kill()
print(json.dumps({"started": len(kids), "refused": refused}))
"""


@unittest.skipUnless(sys.platform == "darwin", "the macOS sandbox")
class MacSandboxLimitTests(unittest.TestCase):
    def test_a_run_cannot_start_more_processes_than_its_limit(self) -> None:
        from backend.platform_support import sandbox_macos as sm
        if not sm.available():
            self.skipTest("sandbox-exec is not available")
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "spawn.py").write_text(_SPAWNER, encoding="utf-8")
            res = sm.run([(td, "/work", False)], ["python3", "/work/spawn.py"], timeout=60)
        self.assertEqual(res["returncode"], 0, res["stderr"])
        out = json.loads(res["stdout"].strip().splitlines()[-1])
        self.assertIsNotNone(out["refused"], out)
        self.assertLessEqual(out["started"], sm.ACTIVE_PROCESSES)

    def test_a_run_that_uses_too_much_memory_is_ended(self) -> None:
        from unittest import mock
        from backend.platform_support import sandbox_macos as sm
        if not sm.available():
            self.skipTest("sandbox-exec is not available")
        code = "import time\nblock = b'x' * (600 * 1024 * 1024)\nprint('allocated', flush=True)\ntime.sleep(20)\n"
        with tempfile.TemporaryDirectory() as td, mock.patch.object(sm, "MEMORY_LIMIT", 200 * 1024 * 1024):
            (Path(td) / "big.py").write_text(code, encoding="utf-8")
            t0 = time.monotonic()
            res = sm.run([(td, "/work", False)], ["python3", "/work/big.py"], timeout=60)
        self.assertTrue(res["memory_exceeded"], res)
        self.assertNotEqual(res["returncode"], 0)
        self.assertIn("more than the limit of 200 MiB", res["stderr"])
        self.assertLess(time.monotonic() - t0, 15, "the run was not ended when it went over")

    def test_a_normal_run_is_not_ended_for_memory(self) -> None:
        from backend.platform_support import sandbox_macos as sm
        if not sm.available():
            self.skipTest("sandbox-exec is not available")
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "small.py").write_text("import time\nb = b'x' * (50 * 1024 * 1024)\ntime.sleep(1)\nprint('ok')\n",
                                               encoding="utf-8")
            res = sm.run([(td, "/work", False)], ["python3", "/work/small.py"], timeout=60)
        self.assertEqual(res["returncode"], 0, res["stderr"])
        self.assertFalse(res["memory_exceeded"])

    def test_a_process_that_leaves_the_session_ends_with_the_run(self) -> None:
        from backend.platform_support import sandbox_macos as sm
        if not sm.available():
            self.skipTest("sandbox-exec is not available")
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as out_dir:
            out_dir = str(Path(out_dir).resolve())
            heartbeat = Path(out_dir) / "hb.txt"
            code = ("import os, sys, time\n"
                    "if os.fork() == 0:\n"
                    "    os.setsid()\n"
                    "    if os.fork() == 0:\n"
                    "        end = time.time() + 60\n"
                    "        while time.time() < end:\n"
                    "            open(sys.argv[1], 'w').write(str(time.time())); time.sleep(0.1)\n"
                    "    os._exit(0)\n"
                    "time.sleep(1)\n")
            (Path(td) / "escape.py").write_text(code, encoding="utf-8")
            res = sm.run([(td, "/work", False), (out_dir, "/out", True)],
                         ["python3", "/work/escape.py", "/out/hb.txt"], timeout=60)
            self.assertEqual(res["returncode"], 0, res["stderr"])
            self.assertTrue(heartbeat.exists(), "the escaping process never started")
            first = heartbeat.read_text()
            time.sleep(1.5)
            self.assertEqual(heartbeat.read_text(), first, "a process of the run outlived it")


if __name__ == "__main__":
    unittest.main()
