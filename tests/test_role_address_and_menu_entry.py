"""Messages addressed to the Guide or the Architect reach that role, and the Linux menu entry matches the app's window."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import orchestrator_launcher as launcher
from integration import conversation_context as cc


class RoleAddressTests(unittest.TestCase):
    def test_the_architect_button_prefix_and_plain_requests_go_to_the_architect(self) -> None:
        for text in ("Architect, plan a fix", "architect: review calc.py", "  Architect - what next?", "Ask the Architect to plan this",
                     "please hand it to Architect", "Sol, plan a fix", "ask sol about this"):
            self.assertTrue(cc._EXPLICIT_SOL_DIRECTIVE_RE.search(text), text)

    def test_other_uses_of_the_words_are_not_a_request(self) -> None:
        for text in ("What does an architect do?", "Architect-level notes are in docs", "The architecture is unclear", "guidelines, please",
                     "Architecture, explain it"):
            self.assertFalse(cc._EXPLICIT_SOL_DIRECTIVE_RE.search(text), text)
            self.assertFalse(cc._EXPLICIT_LUNA_DIRECTIVE_RE.search(text), text)

    def test_the_guide_can_be_addressed_by_name(self) -> None:
        for text in ("Guide, where are we?", "guide: hello", "Luna, hello"):
            self.assertTrue(cc._EXPLICIT_LUNA_DIRECTIVE_RE.search(text), text)

    def test_the_interface_uses_the_same_rule_and_prefix(self) -> None:
        src = Path(__file__).resolve().parents[1] / "frontend" / "src"
        state = (src / "projectState.ts").read_text(encoding="utf-8")
        self.assertIn(r"architect\s*(?:[,:!—–]|-\s)", state)
        self.assertIn(r"(?:the\s+)?(?:sol|architect)\b", state)


@unittest.skipUnless(sys.platform.startswith("linux"), "the Linux applications-menu entry")
class MenuEntryTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.apps = self.root / "applications"

    def install(self, browser, *, native=False):
        # Without a session bus nothing is sent to a real desktop.
        with mock.patch.object(launcher, "find_app_window_browser", return_value=browser), \
             mock.patch.object(launcher.desktop_window, "runtime_status", return_value={"installed": native}), \
             mock.patch.dict("os.environ", {"DBUS_SESSION_BUS_ADDRESS": ""}):
            return launcher.install_kde_desktop_entry(state_root=self.root / "state", applications_dir=self.apps)

    def test_the_window_belongs_to_the_menu_entry(self) -> None:
        for browser, name in (("/usr/bin/google-chrome", "chrome"), ("/usr/bin/chromium", "chrome"), ("/usr/bin/brave-browser", "brave")):
            self.install(browser)
            main = (self.apps / "luna-sol-orchestrator.desktop").read_text(encoding="utf-8")
            self.assertIn(f"\nStartupWMClass={name}-127.0.0.1__-Default\n", main)
            hidden = [p for p in self.apps.glob("*.desktop") if p.name != "luna-sol-orchestrator.desktop"]
            self.assertEqual([p.name for p in hidden], [f"{name}-127.0.0.1__-Default.desktop"])  # none left from the browser before
            text = hidden[0].read_text(encoding="utf-8")
            self.assertIn("\nNoDisplay=true\n", text)
            self.assertIn("\nIcon=deciplain\n", text)
            self.assertNotIn("StartupWMClass", text)  # with one, KDE shows the app twice in the taskbar

    def test_firefox_or_no_browser_keeps_the_plain_entry(self) -> None:
        for browser in (None, "/usr/bin/firefox"):
            self.install(browser)
            self.assertEqual([p.name for p in self.apps.glob("*.desktop")], ["luna-sol-orchestrator.desktop"])
            self.assertIn("\nStartupWMClass=luna-sol-orchestrator\n", (self.apps / "luna-sol-orchestrator.desktop").read_text(encoding="utf-8"))

    def test_native_window_uses_own_class_with_browser_fallback_entry(self) -> None:
        self.install("/usr/bin/google-chrome", native=True)
        entry = (self.apps / "luna-sol-orchestrator.desktop").read_text(encoding="utf-8")
        self.assertIn("\nStartupWMClass=luna-sol-orchestrator\n", entry)
        self.assertTrue((self.apps / "chrome-127.0.0.1__-Default.desktop").is_file())

    def test_removal_takes_only_our_files(self) -> None:
        self.apps.mkdir()
        other = self.apps / "brave-127.0.0.1__-Default.desktop"
        other.write_text("[Desktop Entry]\nName=Mine\n", encoding="utf-8")
        self.install("/usr/bin/google-chrome")
        launcher.remove_kde_desktop_entry(applications_dir=self.apps)
        self.assertEqual([p.name for p in self.apps.glob("*.desktop")], [other.name])
        self.assertIsNone(self.install("/usr/bin/brave-browser")["window_entry_path"])
        self.assertIn("Name=Mine", other.read_text(encoding="utf-8"))

    def test_the_menu_text_is_plain(self) -> None:
        self.install("/usr/bin/google-chrome")
        self.assertIn("\nGenericName=Plan and build projects with AI\n", (self.apps / "luna-sol-orchestrator.desktop").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
