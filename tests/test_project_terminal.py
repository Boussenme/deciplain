"""Offline security and real PTY tests for the owner's project terminal."""
import base64
import os
import re
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.platform_support import LINUX, MACOS, host_platform
from backend.platform_support.project_terminal import MAX_OUTPUT_BYTES, MAX_READ_BYTES
from test_phase4f_option_a_simplification import _make_offline_client, _get_step_up


BASE = "/api/orchestrator/projects/shop/terminal/sessions"


@unittest.skipUnless(host_platform() in (LINUX, MACOS), "POSIX PTY required")
class OwnerTerminalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.ws = self.tmp / "shop with spaces"
        self.ws.mkdir()
        self.clock_box = [1_800_000_000.0]
        self.client, self.rt, self.store, _, self.headers = _make_offline_client(
            self.tmp, self.ws, project_id="shop", clock_box=self.clock_box,
        )
        self.addCleanup(self.client.close)
        self.addCleanup(self.rt.project_terminals.close_all)
        self.rt.registry.register_project(project_id="other", workspace_path=self.tmp,
                                          db_path=self.rt.state_root / "other" / "orchestrator.db")

    def step(self, project_id="shop"):
        return _get_step_up(self.client, self.headers, "open_project_terminal", project_id)

    def start(self, step=None):
        with mock.patch.dict(os.environ, {"SHELL": "/bin/sh", "HOME": str(self.tmp),
                                          "FLOODGATE_API_KEY": "SHOULD_NEVER_BE_INHERITED"}):
            result = self.client.post(BASE, headers=self.headers,
                                      json={"cols": 80, "rows": 24, "step_up": step or self.step()})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["cwd"], str(self.ws))
        return result.json()["session_id"]

    def drain(self, term_id, *, expect_exit=False, until=None):
        offset, received = 0, bytearray()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            result = self.client.get(f"{BASE}/{term_id}", headers=self.headers, params={"offset": offset})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.headers["Cache-Control"], "no-store")
            body = result.json()
            self.assertFalse(body["truncated"])
            chunk = base64.b64decode(body["data"])
            received.extend(chunk)
            self.assertEqual(body["next_offset"], offset + len(chunk))
            offset = body["next_offset"]
            if body["exited"] or (until and until in received and not expect_exit):
                if expect_exit:
                    self.assertTrue(body["exited"])
                return received, body
            time.sleep(0.03)
        self.fail(f"terminal did not finish; received {received[-400:]!r}")

    def test_real_interactive_shell_in_registered_cwd_resize_utf8_exit(self):
        term_id = self.start()
        size = self.client.post(f"{BASE}/{term_id}/resize", headers=self.headers,
                                json={"cols": 91, "rows": 37})
        self.assertEqual(size.status_code, 200, size.text)
        # Use split printf arguments so command echo cannot satisfy the output checks.
        result = self.client.post(f"{BASE}/{term_id}/input", headers=self.headers, json={"data": (
            "printf 'CWD=%s\\n' \"$PWD\"; stty size; printf '%s%s\\n' visible_ unicode_é; "
            "printf 'TOKEN=%s\\n' \"${FLOODGATE_API_KEY-unset}\"; exit 7\r"
        )})
        self.assertEqual(result.status_code, 200, result.text)
        output, body = self.drain(term_id, expect_exit=True)
        self.assertIn(f"CWD={self.ws}".encode(), output)
        self.assertIn(b"37 91", output)
        self.assertIn("visible_unicode_é".encode(), output)
        self.assertIn(b"TOKEN=unset", output)
        self.assertNotIn(b"SHOULD_NEVER_BE_INHERITED", output)
        self.assertEqual(body["exit_code"], 7)
        self.assertEqual(self.client.delete(f"{BASE}/{term_id}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get(f"{BASE}/{term_id}", headers=self.headers).status_code, 404)

    def test_large_output_is_bounded_with_explicit_offset_truncation(self):
        term_id = self.start()
        terminal = self.rt.project_terminals._sessions[term_id]
        result = self.client.post(f"{BASE}/{term_id}/input", headers=self.headers,
                                  json={"data": f"head -c {MAX_OUTPUT_BYTES + 4096} /dev/zero; exit 0\r"})
        self.assertEqual(result.status_code, 200, result.text)
        terminal._thread.join(timeout=5.0)
        self.assertFalse(terminal._thread.is_alive())
        self.assertEqual(terminal._process.poll(), 0)
        first = self.client.get(f"{BASE}/{term_id}", headers=self.headers).json()
        self.assertTrue(first["truncated"])
        self.assertFalse(first["exited"])
        self.assertEqual(len(base64.b64decode(first["data"])), MAX_READ_BYTES)
        count, offset = MAX_READ_BYTES, first["next_offset"]
        while True:
            part = self.client.get(f"{BASE}/{term_id}", headers=self.headers, params={"offset": offset}).json()
            self.assertFalse(part["truncated"])
            count += len(base64.b64decode(part["data"]))
            offset = part["next_offset"]
            if part["exited"]:
                break
        self.assertEqual(count, MAX_OUTPUT_BYTES)
        self.assertEqual(part["exit_code"], 0)

    def test_start_requires_bound_step_up_and_same_origin(self):
        self.assertEqual(self.client.post(BASE, headers=self.headers, json={}).status_code, 403)
        wrong = self.step("other")
        self.assertEqual(self.client.post(BASE, headers=self.headers, json={"step_up": wrong}).status_code, 403)
        good = self.step()
        cross_site = {**self.headers, "Sec-Fetch-Site": "same-site"}
        self.assertEqual(self.client.post(BASE, headers=cross_site, json={"step_up": good}).status_code, 403)
        term_id = self.start(good)
        self.assertEqual(self.client.post(BASE, headers=self.headers, json={"step_up": good}).status_code, 403)
        self.assertEqual(self.client.get(f"{BASE}/{term_id}", headers=cross_site).status_code, 403)
        self.assertEqual(self.client.get(f"{BASE}/{term_id}", headers=self.headers, params={"offset": 10**9}).status_code, 400)

    def test_terminal_cannot_be_read_or_mutated_by_another_browser_or_project(self):
        term_id = self.start()
        with TestClient(self.client.app) as another:
            token, _ = self.rt.session_manager.issue_unlock_token()
            unlock = another.post("/api/orchestrator/auth/unlock", json={"unlock_token": token})
            self.assertEqual(unlock.status_code, 200, unlock.text)
            another_headers = {**self.headers, "X-Orchestrator-CSRF": unlock.json()["csrf_token"]}
            self.assertEqual(another.get(f"{BASE}/{term_id}", headers=another_headers).status_code, 404)
            self.assertEqual(another.post(f"{BASE}/{term_id}/input", headers=another_headers,
                                          json={"data": "exit\r"}).status_code, 404)
        wrong_project = BASE.replace("/shop/", "/other/")
        self.assertEqual(self.client.get(f"{wrong_project}/{term_id}", headers=self.headers).status_code, 404)
        no_csrf = {k: v for k, v in self.headers.items() if k != "X-Orchestrator-CSRF"}
        self.assertEqual(self.client.delete(f"{BASE}/{term_id}", headers=no_csrf).status_code, 403)
        self.assertEqual(self.client.post(f"{BASE}/{term_id}/input", headers=no_csrf,
                                         json={"data": "exit\r"}).status_code, 403)

    def test_owner_lock_terminates_and_reaps_real_shell(self):
        term_id = self.start()
        terminal = self.rt.project_terminals._sessions[term_id]
        self.assertIsNone(terminal._process.poll())
        result = self.client.post("/api/orchestrator/auth/lock", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIsNotNone(terminal._process.poll())
        self.assertFalse(self.rt.project_terminals._sessions)
        self.assertEqual(self.client.get(f"{BASE}/{term_id}", headers=self.headers).status_code, 401)

    def test_close_interrupts_foreground_job_and_reaps_shell(self):
        term_id = self.start()
        terminal = self.rt.project_terminals._sessions[term_id]
        result = self.client.post(f"{BASE}/{term_id}/input", headers=self.headers, json={"data":
            "sh -c 'printf \"job_pid=%s\\n\" \"$$\"; exec sleep 30'\r"
        })
        self.assertEqual(result.status_code, 200, result.text)
        deadline = time.monotonic() + 3
        received = bytearray()
        offset = 0
        match = None
        while time.monotonic() < deadline:
            body = self.client.get(f"{BASE}/{term_id}", headers=self.headers, params={"offset": offset}).json()
            received.extend(base64.b64decode(body["data"]))
            offset = body["next_offset"]
            match = re.search(rb"job_pid=(\d+)\r?\n", received)
            if match:
                break
            time.sleep(0.03)
        self.assertIsNotNone(match, bytes(received))
        pid = int(match.group(1))
        os.kill(pid, 0)
        self.assertEqual(self.client.delete(f"{BASE}/{term_id}", headers=self.headers).status_code, 200)
        self.assertIsNotNone(terminal._process.poll())
        # The foreground process was a real running job in this terminal and is
        # gone, rather than lingering after the user closes the terminal tab.
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_passive_read_never_extends_login_and_expiry_reaps_shell(self):
        term_id = self.start()
        terminal = self.rt.project_terminals._sessions[term_id]
        session = next(iter(self.rt.session_manager._sessions.values()))
        previous_expiry = session.inactivity_expires_at_epoch
        self.clock_box[0] += 300
        result = self.client.get(f"{BASE}/{term_id}", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(session.inactivity_expires_at_epoch, previous_expiry)
        self.clock_box[0] = previous_expiry + 1
        terminal._thread.join(timeout=3.0)
        self.assertIsNotNone(terminal._process.poll())
        self.assertEqual(self.client.get(f"{BASE}/{term_id}", headers=self.headers).status_code, 401)


if __name__ == "__main__":
    unittest.main()
