"""The small icon near the clock and the computer staying awake while work is running. Offline; no real desktop is touched."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from backend import tray, tray_work
from backend.orchestrator_server import LauncherIpcServer, launcher_socket_path, send_launcher_ipc_request
from backend.platform_support import LINUX, host_platform
from backend.platform_support.keep_awake import KeepAwake
from integration.desktop_notifications import icon_shows_messages
from integration.local_execution_service import LocalExecutionService
import test_chat_to_finished as chat_tests


def _until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


class KeepAwakeTests(unittest.TestCase):
    def setUp(self):
        self.log = []

    def awake(self, after=0.0, hold=None):
        k = KeepAwake(hold or (lambda: self.log.append("on") or (lambda: self.log.append("off"))), after_seconds=after)
        self.addCleanup(k.close)
        return k

    def test_only_while_there_is_work(self):
        k = self.awake()
        self.assertEqual(self.log, [])
        for _ in range(3):
            k.hold()  # asked once, however many steps the work has
        self.assertTrue(_until(lambda: k.active))
        k.release()
        self.assertTrue(_until(lambda: not k.active))
        k.hold()
        self.assertTrue(_until(lambda: k.active))
        k.close()
        self.assertEqual(self.log, ["on", "off", "on", "off"])
        k.hold()
        time.sleep(0.05)
        self.assertEqual(len(self.log), 4)

    def test_a_quick_look_for_work_changes_nothing(self):
        k = self.awake(after=30)
        k.hold()
        k.release()
        k.hold()
        k.close()
        self.assertEqual(self.log, [])

    def test_a_system_that_refuses_never_stops_the_work(self):
        def refuse():
            raise OSError("no")

        for hold in (refuse, lambda: None):
            k = self.awake(hold=hold)
            k.hold()
            self.assertTrue(_until(lambda: k.active))
            k.close()

    @unittest.skipUnless(host_platform() == LINUX, "Linux")
    def test_without_a_desktop_there_is_nothing_to_ask(self):
        from backend.platform_support import keep_awake

        with mock.patch.dict(os.environ):
            os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
            self.assertIsNone(keep_awake._hold_linux())

    def test_the_background_service_holds_while_it_works_and_lets_go_when_it_waits(self):
        svc = LocalExecutionService.__new__(LocalExecutionService)
        log = self.log

        class Recorder:
            hold = staticmethod(lambda: log.append("hold"))
            release = staticmethod(lambda: log.append("release"))
            close = staticmethod(lambda: log.append("close"))

        steps = [({"should_wait": False}, None), ({"should_wait": True}, time.time() + 120), ({"should_wait": True}, time.time() + 3600), ({"should_wait": True}, None)]

        def cycle():
            res, svc._provider_retry_at = steps.pop(0)
            log.append("step")
            return res

        svc._keep_awake, svc._shutdown_event = Recorder, mock.Mock(is_set=lambda: False)
        svc.worker_id, svc._wait_calls = "w", 0
        svc.config = mock.Mock(install_signal_handlers=False)
        svc.start, svc.shutdown, svc._wait_event_driven, svc.run_single_cycle = dict, dict, lambda: ["deadline"], cycle
        svc._emit_event = lambda *a, **k: None
        svc.run_forever(max_cycles=4)
        self.assertEqual(log, ["hold", "step", "hold", "step",  # a busy provider that is asked again in minutes
                               "hold", "step", "release", "hold", "step", "release", "close"])


def _p(state, **kw):
    return {"project_id": "a", "name": "Blog", "state": state, "done": 3, "total": 9, "finished_at_epoch": 0, **kw}


class IconTests(unittest.TestCase):
    def test_what_it_says(self):
        at = time.mktime((2026, 12, 27, 14, 5, 0, 0, 0, -1))
        for project, state, text in (
            (_p("working"), "working", "Blog: working · 3 of 9 tasks done"),
            (_p("working", total=0), "working", "Blog: making the plan"),
            (_p("provider_busy", next_try_at_epoch=at), "provider_busy", "Blog: the AI provider is busy, next try at 14:05"),
            (_p("limit", next_try_at_epoch=time.mktime(time.localtime()[:3] + (23, 59, 0, 0, 0, -1)), tool="Claude Code"), "limit",
             "Blog: your Claude Code limit is used up, goes on at 23:59"),
            (_p("no_internet"), "no_internet", "Blog: no internet, goes on when it is back"),
            (_p("needs_you"), "needs_you", "Blog: waiting for you"),
            (_p("paused"), "paused", "Blog: paused · 3 of 9 tasks done"),
            (_p("idle", finished_at_epoch=200), "finished", "Blog: finished"),
            (_p("idle", finished_at_epoch=50), "idle", "Nothing to do right now"),
        ):
            shown = tray.summary([project], 100)
            self.assertEqual((shown.state, shown.text), (state, text))
        both = tray.summary([_p("working"), _p("needs_you", name="Shop")], 0)
        self.assertEqual((both.state, len(both.lines), both.works), ("needs_you", 2, True))

    def test_the_menu_offers_only_what_makes_sense(self):
        def words(*projects):
            return [text for _, text, can in tray.menu_for(tray.summary(projects, 0)) if can]

        self.assertEqual(words(), ["Open Deciplain", "Quit"])
        self.assertEqual(words(_p("working")), ["Open Deciplain", "Pause work", "Stop the work and quit"])
        self.assertEqual(words(_p("paused", can_continue=True)), ["Open Deciplain", "Continue work", "Quit"])
        self.assertEqual(words(_p("paused", can_continue=False)), ["Open Deciplain", "Quit"])
        self.assertEqual(words(_p("needs_you")), ["Open Deciplain", "Quit"])

    def test_the_dot(self):
        blue = tray.DOTS["working"]
        clear = tray.draw_dot(bytes((1, 2, 3, 255)) * 24 * 24, 24, None)
        self.assertEqual(clear[:4], bytes((255, 1, 2, 3)))
        self.assertEqual(clear, bytes((255, 1, 2, 3)) * 24 * 24)
        dotted = tray.draw_dot(bytes((1, 2, 3, 255)) * 24 * 24, 24, blue)
        middle = (18 * 24 + 18) * 4
        self.assertEqual((dotted[:4], dotted[middle:middle + 4]), (bytes((255, 1, 2, 3)), bytes((255, *blue))))

    def watcher(self, **kw):
        shown, ended = [], []
        actions = mock.Mock()
        actions.ask.return_value = {"ok": True, "projects": [], "backend_code_fingerprint": "v1"}
        return tray.Watcher(actions, shown.append, lambda: ended.append(1), every=0.01), actions, shown, ended

    def test_it_goes_when_deciplain_is_stopped_or_updated(self):
        w, actions, shown, _ = self.watcher()
        self.assertTrue(w.step())
        actions.ask.side_effect = OSError("gone")
        self.assertEqual([w.step() for _ in range(3)], [True, True, False])
        actions.ask.side_effect = None
        actions.ask.return_value = {"ok": True, "projects": [], "backend_code_fingerprint": "v2"}
        self.assertFalse(w.step())
        self.assertEqual(len(shown), 1)

    def test_clicks(self):
        w, actions, shown, ended = self.watcher()
        w.finished_seen_at = 0
        actions.ask.return_value["projects"] = [_p("idle", finished_at_epoch=5)]
        w.step()
        self.assertEqual(shown[-1].state, "finished")
        w.click("open", "tok")
        w.click("pause")
        w.step()
        actions.open.assert_called_once_with("tok")
        self.assertIn(mock.call("tray_pause"), actions.ask.call_args_list)
        self.assertEqual(shown[-1].state, "idle")  # seen
        actions.open.side_effect = OSError("no browser")
        w.click("open")
        self.assertTrue(w.step())  # a failed click never takes the icon away
        w.click("quit")
        w.start()
        self.assertTrue(_until(lambda: ended))
        actions.quit.assert_called_once_with()

    def test_a_question_is_announced_once_and_goes_when_it_is_answered(self):
        put, gone = [], []
        m = tray.Messages(lambda title, text: put.append((title, text)) or len(put), gone.append)
        q = lambda key, kind="question", pid="p": {**_p("needs_you"), "project_id": pid, "asks": kind, "ask_key": key}
        m.look([q("old")])  # it was there when the window was opened
        m.look([q("old")])
        self.assertEqual(put, [])
        m.look([])
        m.look([q("d1")])
        m.look([q("d1")])
        self.assertEqual([t for t, _ in put], ["Deciplain has a question"])
        m.look([q("d2")])  # answered, and at once the next one
        self.assertEqual((len(put), gone), (2, [1]))
        m.look([q("d2"), q("a", "approval", "other")])
        self.assertEqual(put[2][0], "Deciplain needs your OK")
        m.look([])
        self.assertEqual(sorted(gone), [1, 2, 3])

    @unittest.skipUnless(host_platform() == LINUX, "Linux")
    def test_the_service_keeps_quiet_only_while_the_icon_is_there(self):
        with tempfile.TemporaryDirectory() as td:
            project = Path(td) / "projects" / "mine"
            project.mkdir(parents=True)
            self.assertFalse(icon_shows_messages(project))
            fd = tray._only_one(Path(td), 0)
            self.assertTrue(icon_shows_messages(project))
            os.close(fd)
            self.assertFalse(icon_shows_messages(project))

    def test_nothing_is_started_in_tests_or_without_a_desktop(self):
        with mock.patch.object(tray.subprocess, "Popen") as popen, mock.patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/x"}):
            self.assertFalse(tray.start_icon(Path("/x"), "127.0.0.1", 1))
        popen.assert_not_called()


@unittest.skipUnless(host_platform() == LINUX, "the icon is for Linux")
class IconAndServerTests(unittest.TestCase):
    """The real server side, with a project whose work was started from the chat."""

    _t = chat_tests.ChatToFinishedTests
    setUp0, answer, store, chat, say, work = _t.setUp, _t.answer, _t.store, _t.chat, _t.say, _t.work

    def setUp(self):
        self.setUp0()
        ipc = LauncherIpcServer(self.rt, bind_host="127.0.0.1", bind_port=8000)
        ipc.start()
        self.addCleanup(ipc.stop)
        self.cid = self.chat("mine")

    def ask(self, op):
        return send_launcher_ipc_request(launcher_socket_path(self.rt.state_root), {"op": op}, timeout=10)

    def look(self):
        return next(p for p in self.ask("tray_look")["projects"] if p["project_id"] == "mine")

    def service(self, on):
        state = {"locked": on, "pid_alive": on, "holder": {}}
        return mock.patch.object(tray_work, "inspect_service_lock", lambda d: state if Path(d) == Path(self.rt.registry.resolve_project("mine").state_dir) else {"locked": False, "pid_alive": False})

    def test_from_the_request_to_the_end(self):
        self.assertEqual(self.look()["state"], "idle")
        self.say("mine", self.cid, chat_tests.ASK)
        self.assertEqual(self.look()["state"], "working")  # the service is only just starting
        store = self.store("mine")
        with self.service(True):
            self.assertEqual(self.ask("tray_pause")["changed"], ["mine"])
            self.assertEqual(store.get_project("mine")["operator_run_state"], "PAUSED")
            seen = self.look()
            self.assertEqual((seen["state"], seen["can_continue"]), ("paused", True))
            self.assertEqual(self.ask("tray_pause")["changed"], [])
            self.assertEqual(self.ask("tray_continue")["changed"], ["mine"])
            self.assertEqual(self.look()["state"], "working")
        with mock.patch.object(tray_work, "JUST_STARTED_SECONDS", 0):
            self.assertEqual(self.look()["state"], "needs_you")  # interrupted
        self.work("mine")
        seen = self.look()
        self.assertEqual(seen["state"], "idle")
        self.assertAlmostEqual(seen["finished_at_epoch"], time.time(), delta=60)
        self.assertEqual(tray.summary([seen], time.time() - 600).state, "finished")

    def test_a_waiting_question_is_named_without_its_text(self):
        store = self.store("mine")
        store.save_planned_tasks("mine", [{
            "task_id": "Q1", "title": "Ask", "description": "Ask", "assigned_role": "sol", "scope_paths": ["src/app.py"],
            "dependencies": [], "verification_commands": [], "requires_human_approval": False}])
        self.assertNotIn("asks", self.look())
        task = store.get_task("mine", "Q1")
        dec = store.ensure_human_decision(
            project_id="mine", task_id=task["task_id"], gate_type="requirements_clarification", prompt_summary="SECRET_TEXT",
            now_epoch=time.time(), bound_task_revision=task["task_revision"], bound_scope_hash=task["scope_hash"])
        self.assertNotIn("asks", self.look())  # the task is not held up by it
        store.update_task_state("mine", task["task_id"], "WAITING_FOR_HUMAN")
        seen = self.look()
        self.assertEqual((seen["asks"], seen["ask_key"]), ("question", dec["decision_id"]))
        self.assertNotIn("SECRET_TEXT", str(seen))

    def test_quit_stops_running_services_and_nothing_else(self):
        self.say("mine", self.cid, chat_tests.ASK)
        store = self.store("mine")
        self.assertEqual(self.ask("tray_stop")["changed"], [])
        self.assertEqual(store.get_project("mine")["operator_run_state"], "RUNNING")
        with self.service(True):
            self.assertEqual(self.ask("tray_stop")["changed"], ["mine"])
        self.assertEqual(store.get_project("mine")["operator_run_state"], "STOPPED")
        self.assertFalse(self.look()["can_continue"])  # its service has ended; the window can start it again

    def test_the_order_of_quit(self):
        log = []
        a = tray.Actions(self.rt.state_root, "127.0.0.1", 8000)
        with mock.patch.object(a, "ask", log.append), mock.patch.object(tray, "window_process", return_value=77), \
                mock.patch.object(tray, "terminate_process", log.append), \
                mock.patch("backend.orchestrator_launcher.stop_verified_server", lambda **k: log.append("server")):
            a.quit()
        self.assertEqual(log, ["tray_stop", 77, "server"])

    def test_only_deciplain_s_own_window_is_found(self):
        profile = Path(self.rt.state_root) / "browser_profile"
        profile.mkdir(exist_ok=True)
        self.assertIsNone(tray.window_process(self.rt.state_root))
        os.symlink(f"host-{os.getpid()}", profile / "SingletonLock")  # a number that now belongs to another program
        self.assertIsNone(tray.window_process(self.rt.state_root))
        import subprocess

        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", f"--user-data-dir={profile}"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        (profile / "SingletonLock").unlink()
        os.symlink(f"my-host-{p.pid}", profile / "SingletonLock")
        self.assertTrue(_until(lambda: tray.window_process(self.rt.state_root) == p.pid))
        for command, found in ((f"/opt/chrome --app=x --user-data-dir={profile} --class=y", p.pid), (f"/opt/chrome --user-data-dir={profile}_other", None)):
            with mock.patch("backend.platform_support.processes.Path.read_bytes", return_value=command.encode()):  # Chrome's way of writing it
                self.assertEqual(tray.window_process(self.rt.state_root), found)

    def test_one_icon_at_a_time(self):
        first = tray._only_one(self.rt.state_root, 0)
        self.assertIsNotNone(first)
        self.assertIsNone(tray._only_one(self.rt.state_root, 0))
        os.close(first)
        again = tray._only_one(self.rt.state_root, 0)
        self.assertIsNotNone(again)
        os.close(again)


if __name__ == "__main__":
    unittest.main()
