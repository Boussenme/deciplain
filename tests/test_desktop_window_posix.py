"""Exercise native window activation over a real private Unix socket."""
from __future__ import annotations

import os
import socket
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.platform_support import window_posix


@unittest.skipUnless(os.name == "posix", "Unix desktop control")
class WindowControlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.origin = "http://127.0.0.1:8000"

    def test_activation_is_published_only_when_ready_and_reuses_the_window(self):
        control = window_posix.WindowControl(self.root, self.origin)
        self.addCleanup(control.close)
        self.assertIsNone(window_posix.find_window(self.root))
        self.assertTrue(window_posix.window_starting(self.root))
        with self.assertRaises(BlockingIOError):
            window_posix.WindowControl(self.root, self.origin)
        control.start()

        handle = window_posix.find_window(self.root)
        self.assertIsNotNone(handle)
        self.assertEqual(handle.origin, self.origin)
        self.assertEqual(stat.S_IMODE(handle.path.stat().st_mode), 0o600)
        events = []
        for _ in range(2):
            self.assertTrue(window_posix.show_window(handle))
            control.poll(lambda: events.append("show"), lambda: events.append("close"))
        self.assertEqual(events, ["show", "show"])

        self.assertEqual(window_posix._request(handle.path, b"-"), b"ok")
        control.poll(lambda: events.append("show"), lambda: events.append("close"))
        self.assertEqual(events, ["show", "show", "close"])
        control.close()
        self.assertIsNone(window_posix.find_window(self.root))
        self.assertFalse(window_posix.window_starting(self.root))

    def test_non_owner_peer_cannot_activate_the_window(self):
        control = window_posix.WindowControl(self.root, self.origin)
        self.addCleanup(control.close)
        control.start()
        with patch.object(window_posix, "peer_credentials", return_value=(0, os.getuid() + 1, 0)):
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(1)
                client.connect(str(control.path))
                try:
                    client.sendall(b"+")
                    self.assertEqual(client.recv(128), b"")
                except (BrokenPipeError, ConnectionResetError):
                    pass
        control.poll(lambda: self.fail("non-owner activation was queued"), lambda: self.fail("unexpected close"))

    def test_unexpected_path_survives_start_failure(self):
        control = window_posix.WindowControl(self.root, self.origin)
        self.addCleanup(control.close)
        control.path.write_text("keep me", encoding="utf-8")
        with self.assertRaises(PermissionError):
            control.start()
        control.close()
        self.assertEqual(control.path.read_text(encoding="utf-8"), "keep me")
