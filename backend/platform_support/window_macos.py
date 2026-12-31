"""Deciplain's AppKit window using the system WKWebView on macOS 14 and later."""
from __future__ import annotations

import os
import platform
import sys
import traceback
from pathlib import Path
from typing import Any, Dict
from uuid import UUID, uuid4

from backend import desktop_window as dw
from backend.platform_support.file_security import open_nofollow
from backend.platform_support.locks import lock_fd


ENGINE = "WKWebView"
PROFILE_ID = "webkit-profile.json"


def runtime_status() -> Dict[str, Any]:
    version = platform.mac_ver()[0]
    result = {"available": False, "engine": ENGINE, "version": version or None, "reason": ""}
    if sys.platform != "darwin":
        return dict(result, reason="WKWebView is available on macOS.")
    if int(version.partition(".")[0] or "0") < 14:
        return dict(result, reason="The app window needs macOS 14 or later for its own persistent WebKit profile.")
    try:
        import AppKit
        import WebKit

        available = hasattr(AppKit, "NSWindow") and hasattr(WebKit.WKWebsiteDataStore, "dataStoreForIdentifier_")
    except (ImportError, AttributeError, OSError):
        return dict(result, reason="The macOS window bindings are unavailable. The Mac installer includes PyObjC WebKit.")
    if not available:
        return dict(result, reason="This WebKit does not support a separate persistent app profile.")
    return dict(result, available=True)


def _profile_identifier(state_root: Path) -> str:
    """Keep WebKit's profile ID inside Deciplain's private window profile."""
    profile = dw.window_profile_dir(state_root)
    id_file = profile / PROFILE_ID
    # Lock the directory itself so concurrent launches cannot create different IDs.
    fd = open_nofollow(profile, os.O_RDONLY | os.O_DIRECTORY)
    try:
        lock_fd(fd, exclusive=True)
        value = dw._read_json(id_file).get("identifier")
        if isinstance(value, str):
            return str(UUID(value))
        identifier = str(uuid4())
        dw._write_json(id_file, {"identifier": identifier})
        return identifier
    finally:
        os.close(fd)


class AppWindow:
    def __init__(self, *, origin: str, state_root: Path, control: Any = None):
        self.origin = dw.app_origin(origin)
        self.state_root = state_root
        self.control = control
        self.window = self.webview = self.timer = None
        self.exit_code = dw.EXIT_CLOSED
        self.shown = False
        self.loaded = False
        self.ready = False
        self.closing = False
        self.stage = "importing window libraries"

    def _log(self, message: str) -> None:
        try:
            fd = os.open(self.state_root / dw.WINDOW_LOG_FILENAME,
                         os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as log:
                log.write(f"WKWebView: {message}\n")
        except OSError:
            pass

    def _begin_stage(self, stage: str) -> None:
        self.stage = stage
        self._log(f"phase: {stage}")

    def run(self) -> int:
        self._begin_stage("importing window libraries")
        try:
            import AppKit
            import Foundation
            import WebKit
            import objc

            with objc.autorelease_pool():
                return self._run(AppKit, Foundation, WebKit, objc)
        except Exception as exc:
            self._log_failure("window startup failed", exc)
            return dw.EXIT_ENGINE_FAILED

    def _log_failure(self, message: str, exc: Exception) -> None:
        # Record the stage and code location without exception text, paths, or account information.
        frames = traceback.extract_tb(exc.__traceback__)
        location = next((frame for frame in reversed(frames) if frame.filename == __file__), None)
        where = f" at line {location.lineno}" if location else ""
        errno = f", errno {exc.errno}" if isinstance(exc, OSError) and isinstance(exc.errno, int) else ""
        self._log(f"{message} during {self.stage} ({type(exc).__name__}{errno}){where}")

    def _run(self, AppKit: Any, Foundation: Any, WebKit: Any, objc: Any) -> int:
        self.appkit, self.foundation, self.webkit = AppKit, Foundation, WebKit
        self._begin_stage("activating AppKit")
        self.app = AppKit.NSApplication.sharedApplication()
        if not self.app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular):
            raise RuntimeError("No interactive macOS window session")

        self._begin_stage("opening WebKit profile")
        configuration = WebKit.WKWebViewConfiguration.alloc().init()
        identifier = Foundation.NSUUID.alloc().initWithUUIDString_(_profile_identifier(self.state_root))
        data_store = WebKit.WKWebsiteDataStore.dataStoreForIdentifier_(identifier)
        if data_store is None or not data_store.isPersistent():
            raise RuntimeError("WebKit could not open the persistent profile")
        configuration.setWebsiteDataStore_(data_store)
        self._begin_stage("creating AppKit window")
        self.window = self._create_window()
        bounds = self.window.contentView().bounds()
        self._begin_stage("creating WKWebView")
        self.webview = WebKit.WKWebView.alloc().initWithFrame_configuration_(bounds, configuration)
        if self.webview is None:
            raise RuntimeError("WebKit could not create a view")
        self._begin_stage("installing window delegates")
        self.webview.setNavigationDelegate_(self._make_delegate(objc))
        self.webview.setUIDelegate_(self.delegate)
        if hasattr(self.webview, "setInspectable_"):
            self.webview.setInspectable_(False)
        self.window.setDelegate_(self.delegate)
        self.app.setDelegate_(self.delegate)
        self.window.setContentView_(self.webview)
        self._begin_stage("installing AppKit menu and icon")
        self._install_menu()
        icon_path = Path(__file__).resolve().parents[2] / "brand/png/app-icon/deciplain-128.png"
        icon = AppKit.NSImage.alloc().initWithContentsOfFile_(str(icon_path))
        if icon is not None:
            self.app.setApplicationIconImage_(icon)

        # Warm the WebKit content process before publishing the window as ready for sign-in.
        self._begin_stage("warming WebKit renderer")
        self.webview.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_("about:blank")))
        self.app.run()
        self._log(f"window event loop exited ({self.exit_code})")
        return self.exit_code

    def _create_window(self) -> Any:
        ui = self.appkit
        default = ui.NSMakeRect(0, 0, 1100, 760)
        style = (ui.NSWindowStyleMaskTitled | ui.NSWindowStyleMaskClosable
                 | ui.NSWindowStyleMaskMiniaturizable | ui.NSWindowStyleMaskResizable)
        window = ui.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            default, style, ui.NSBackingStoreBuffered, False)
        if window is None:
            raise RuntimeError("AppKit could not create a window")
        window.setTitle_("Deciplain")
        window.setReleasedWhenClosed_(False)
        window.setContentMinSize_(ui.NSMakeSize(440, 290))
        saved = dw.load_window_state(self.state_root)
        if saved:
            x, y, right, bottom = saved["rect"]
            frame = ui.NSMakeRect(x, y, right - x, bottom - y)
            screen = next((s for s in ui.NSScreen.screens() if ui.NSIntersectsRect(s.visibleFrame(), frame)), None)
            if screen is not None:
                window.setFrame_display_(window.constrainFrameRect_toScreen_(frame, screen), False)
            else:
                window.center()
        else:
            window.center()
        if saved.get("maximized") and not window.isZoomed():
            window.zoom_(None)
        return window

    def _install_menu(self) -> None:
        ui = self.appkit
        bar = ui.NSMenu.alloc().init()
        app_items = ui.NSMenu.alloc().initWithTitle_("Deciplain")
        app_items.addItemWithTitle_action_keyEquivalent_("Quit Deciplain", "terminate:", "q")
        window_items = ui.NSMenu.alloc().initWithTitle_("Window")
        window_items.addItemWithTitle_action_keyEquivalent_("Close", "performClose:", "w")
        edit = ui.NSMenu.alloc().initWithTitle_("Edit")
        for title, selector, key in (("Undo", "undo:", "z"), ("Cut", "cut:", "x"), ("Copy", "copy:", "c"),
                                     ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")):
            edit.addItemWithTitle_action_keyEquivalent_(title, selector, key)
        for menu in (app_items, edit, window_items):
            item = ui.NSMenuItem.alloc().init()
            item.setSubmenu_(menu)
            bar.addItem_(item)
        self.app.setMainMenu_(bar)

    def _show(self) -> None:
        self._begin_stage("showing app window")
        self.window.deminiaturize_(None)
        self.window.makeKeyAndOrderFront_(None)
        self.app.activateIgnoringOtherApps_(True)
        if not self.shown:
            self.shown = True
            self._begin_stage("loading local page")
            self.webview.loadRequest_(self.foundation.NSURLRequest.requestWithURL_(
                self.foundation.NSURL.URLWithString_(self.origin + "/")))
        elif self.loaded:
            self.webview.evaluateJavaScript_completionHandler_(dw.SIGN_IN_AGAIN_SCRIPT, None)

    def _window_ready(self) -> None:
        self.ready = True
        self._log("WebKit renderer ready")
        if self.control is None:
            self._show()
            return
        self._begin_stage("starting window control")
        self.control.start()
        self._begin_stage("starting window timer")
        self.timer = self.foundation.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            0.04, self.delegate, "pollControl:", None, True)
        self.foundation.NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer, self.foundation.NSRunLoopCommonModes)
        self._log("window control ready")

    def _stop(self, code: int = dw.EXIT_CLOSED) -> None:
        if self.closing:
            return
        self.closing = True
        self.exit_code = code
        if self.timer is not None:
            self.timer.invalidate()
        if self.shown:
            frame = self.window.frame()
            x, y = frame.origin
            w, h = frame.size
            dw.save_window_state(self.state_root, (x, y, x + w, y + h), self.window.isZoomed())
        self.window.orderOut_(None)
        self.app.stop_(None)
        # Wake AppKit when stop_ is called from a timer or a WebKit callback.
        event = self.appkit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            self.appkit.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0)
        self.app.postEvent_atStart_(event, True)

    def _make_delegate(self, objc: Any) -> Any:
        owner = self
        ui, wk = self.appkit, self.webkit

        class DeciplainMacWindowDelegate(owner.foundation.NSObject, protocols=[
            objc.protocolNamed("WKNavigationDelegate"), objc.protocolNamed("WKUIDelegate"),
            objc.protocolNamed("NSWindowDelegate"), objc.protocolNamed("NSApplicationDelegate"),
        ]):
            def pollControl_(self, _timer):
                try:
                    owner.control.poll(owner._show, owner._stop)
                except Exception as exc:
                    owner._log_failure("window control failed", exc)
                    owner._stop(dw.EXIT_ENGINE_FAILED)

            def windowWillClose_(self, _notification):
                owner._stop()

            def applicationShouldTerminate_(self, _application):
                owner._stop()
                return ui.NSTerminateCancel

            def webView_decidePolicyForNavigationAction_decisionHandler_(self, _view, action, handler):
                decision, url = dw.BLOCK, None
                try:
                    url = action.request().URL()
                    if url is not None and not action.shouldPerformDownload():
                        source = action.sourceFrame()
                        clicked = bool(source and source.isMainFrame()
                                       and action.navigationType() == wk.WKNavigationTypeLinkActivated)
                        decision = dw.navigation_decision(str(url.absoluteString()), owner.origin,
                                                          user_initiated=clicked, new_window=action.targetFrame() is None)
                finally:
                    handler(wk.WKNavigationActionPolicyAllow if decision == dw.ALLOW else wk.WKNavigationActionPolicyCancel)
                if decision == dw.EXTERNAL:
                    ui.NSWorkspace.sharedWorkspace().openURL_(url)

            def webView_decidePolicyForNavigationResponse_decisionHandler_(self, _view, response, handler):
                allow = False
                try:
                    url = response.response().URL()
                    allow = (url is not None and response.canShowMIMEType()
                             and dw.navigation_decision(str(url.absoluteString()), owner.origin, user_initiated=False) == dw.ALLOW)
                finally:
                    handler(wk.WKNavigationResponsePolicyAllow if allow else wk.WKNavigationResponsePolicyCancel)

            def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, _view, _config, _action, _features):
                return None

            def webView_requestMediaCapturePermissionForOrigin_initiatedByFrame_type_decisionHandler_(self, _view, _origin, _frame, _type, handler):
                handler(wk.WKPermissionDecisionDeny)

            def webView_didFinishNavigation_(self, _view, _navigation):
                if owner.ready:
                    owner.loaded = True
                    owner._log("local page loaded")
                else:
                    try:
                        owner._window_ready()
                    except Exception as exc:
                        owner._log_failure("window control failed", exc)
                        owner._stop(dw.EXIT_ENGINE_FAILED)

            def webView_didFailProvisionalNavigation_withError_(self, _view, _navigation, error):
                if not owner.loaded and error.code() != owner.foundation.NSURLErrorCancelled:
                    owner._log(f"initial load failed (code {error.code()})")
                    owner._stop(dw.EXIT_ENGINE_FAILED)

            def webViewWebContentProcessDidTerminate_(self, _view):
                owner._log("the WebKit content process ended")
                owner._stop(dw.EXIT_ENGINE_FAILED)

        self.delegate = DeciplainMacWindowDelegate.alloc().init()
        return self.delegate
