"""Deciplain's Linux window using the system GTK and WebKitGTK libraries."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from backend import desktop_window as dw
from backend.platform_support import LINUX, host_platform
from backend.platform_support.desktop import open_url_default_browser
from backend.platform_support.file_security import ensure_private_dir


def _imports():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2

    return Gdk, GLib, Gtk, WebKit2


def runtime_status() -> dict[str, Any]:
    status = {"available": False, "installed": False, "engine": "WebKitGTK", "version": None, "reason": ""}
    if host_platform() != LINUX:
        return {**status, "reason": "This window runs only on Linux."}
    try:
        _, _, _, webkit = _imports()
    except (ImportError, ValueError, OSError):
        return {**status, "reason": "The Linux app window needs PyGObject, GTK 3, and the WebKitGTK 4.1 typelib."}
    version = ".".join(str(n) for n in (webkit.get_major_version(), webkit.get_minor_version(), webkit.get_micro_version()))
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return {**status, "installed": True, "version": version, "reason": "No Linux graphical desktop is available."}
    return {**status, "available": True, "installed": True, "version": version}


class AppWindow:
    def __init__(self, *, origin: str, state_root: Path, control=None):
        self.origin = dw.app_origin(origin)
        self.state_root = state_root
        self.control = control
        self.window = self.view = None
        self.ready = self.presented = self.closed = False
        self.exit_code = dw.EXIT_CLOSED
        self.rect = None

    def _log(self, detail: str) -> None:
        try:
            path = self.state_root / dw.WINDOW_LOG_FILENAME
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as log:
                log.write(f"WebKitGTK: {detail}\n")
        except OSError:
            pass

    def run(self) -> int:
        # The renderer does not need debugging or sandbox overrides from the shell.
        for name in list(os.environ):
            if name.startswith("WEBKIT_INSPECTOR_") or name == "WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS":
                os.environ.pop(name)
        try:
            self.Gdk, self.GLib, self.Gtk, self.WebKit2 = _imports()
        except (ImportError, ValueError, OSError) as exc:
            self._log(f"Could not load GTK and WebKitGTK ({type(exc).__name__}).")
            return dw.EXIT_ENGINE_FAILED
        try:
            self.GLib.set_prgname("luna-sol-orchestrator")
            self.Gdk.set_program_class("luna-sol-orchestrator")
            if not self.Gtk.init_check()[0]:
                self._log("GTK could not connect to the graphical desktop.")
                return dw.EXIT_ENGINE_FAILED
            self._create_window()
            # Starting the WebKit web process can fail after construction. Wait for a blank page
            # before the launcher arms sign-in, and open the local page only on show.
            self.view.load_uri("about:blank")
            self.Gtk.main()
        except (ValueError, OSError, RuntimeError, self.GLib.Error) as exc:
            self._log(f"Could not start the app window ({type(exc).__name__}).")
            return dw.EXIT_ENGINE_FAILED
        return self.exit_code

    def _create_window(self) -> None:
        Gtk, WebKit2, Gdk = self.Gtk, self.WebKit2, self.Gdk
        profile = dw.window_profile_dir(self.state_root)
        data, cache = profile / "data", profile / "cache"
        for folder in (data, cache):
            if folder.is_symlink():
                raise PermissionError("The WebKitGTK profile cannot contain linked directories.")
            ensure_private_dir(folder)
        cookies = data / "cookies.sqlite"
        if any(cookies.with_name(cookies.name + suffix).is_symlink() for suffix in ("", "-wal", "-shm", "-journal")):
            raise PermissionError("The WebKitGTK cookie store cannot contain linked files.")
        manager = WebKit2.WebsiteDataManager(base_data_directory=str(data), base_cache_directory=str(cache))
        manager.get_cookie_manager().set_persistent_storage(str(cookies), WebKit2.CookiePersistentStorage.SQLITE)
        manager.set_persistent_credential_storage_enabled(False)
        manager.set_network_proxy_settings(WebKit2.NetworkProxyMode.NO_PROXY, None)
        context = WebKit2.WebContext.new_with_website_data_manager(manager)
        context.connect("download-started", self._cancel_download)

        self.view = WebKit2.WebView.new_with_context(context)
        self.view.get_settings().set_enable_developer_extras(False)
        self.view.connect("decide-policy", self._decide_policy)
        self.view.connect("permission-request", self._deny_permission)
        self.view.connect("load-changed", self._loaded)
        self.view.connect("load-failed", self._load_failed)
        self.view.connect("web-process-terminated", self._renderer_failed)
        color = Gdk.RGBA()
        color.parse("#16171a")
        self.view.set_background_color(color)

        self.window = Gtk.Window(title="Deciplain")
        icon = Path(__file__).resolve().parents[2] / "brand" / "png" / "app-icon" / "deciplain-128.png"
        if icon.is_file():
            self.window.set_icon_from_file(str(icon))
        else:
            self.window.set_icon_name("deciplain")
        geometry = dw.load_window_state(self.state_root)
        self.rect = geometry.get("rect")
        if self.rect is not None:
            left, top, right, bottom = self.rect
            self.window.set_default_size(right - left, bottom - top)
            self.window.move(left, top)  # Wayland compositors manage positioning themselves.
        else:
            self.window.set_default_size(1140, 780)
        self.window.set_size_request(360, 300)
        if geometry.get("maximized"):
            self.window.maximize()
        self.window.add(self.view)
        self.window.connect("configure-event", self._configured)
        self.window.connect("delete-event", self._on_delete)
        self.window.connect("destroy", self._destroyed)

    def _loaded(self, _view, event) -> None:
        if self.ready or event != self.WebKit2.LoadEvent.FINISHED:
            return
        self.ready = True
        if self.control is None:
            self._show()
            return
        try:
            self.control.start()
        except (OSError, RuntimeError) as exc:
            self._log(f"Could not start the app window control ({type(exc).__name__}).")
            self.exit_code = dw.EXIT_ENGINE_FAILED
            self._close()
            return
        self.GLib.timeout_add(40, self._poll_control)

    def _poll_control(self) -> bool:
        self.control.poll(self._show, self._close)
        return not self.closed

    def _show(self) -> None:
        self.window.show_all()
        self.window.deiconify()
        self.window.present()
        if not self.presented:
            self.presented = True
            self.view.load_uri(self.origin)
        elif not self.view.is_loading() and self.view.get_uri() not in (None, "about:blank"):
            self.view.evaluate_javascript(dw.SIGN_IN_AGAIN_SCRIPT, -1, None, None, None, None, None)

    def _configured(self, window, event) -> bool:
        surface = window.get_window()
        if surface is not None and not surface.get_state() & self.Gdk.WindowState.MAXIMIZED:
            self.rect = (event.x, event.y, event.x + event.width, event.y + event.height)
        return False

    def _save_geometry(self) -> None:
        if self.presented and self.rect:
            dw.save_window_state(self.state_root, self.rect, self.window.is_maximized())

    def _on_delete(self, _window, _event) -> bool:
        self._save_geometry()
        return False

    def _close(self) -> None:
        self._save_geometry()
        self.window.destroy()

    def _destroyed(self, _window) -> None:
        self.closed = True
        self.Gtk.main_quit()

    def _load_failed(self, _view, _event, _uri, _error) -> bool:
        if not self.ready:
            self._renderer_failed(_view, None)
            return True
        return False

    def _renderer_failed(self, _view, _reason) -> None:
        self._log("The WebKitGTK renderer could not run.")
        self.exit_code = dw.EXIT_ENGINE_FAILED
        self._close()

    def _decide_policy(self, _view, policy, decision_type) -> bool:
        PolicyType = self.WebKit2.PolicyDecisionType
        if decision_type == PolicyType.RESPONSE:
            uri = policy.get_response().get_uri()
            if dw.navigation_decision(uri, self.origin, user_initiated=False) == dw.ALLOW and policy.is_mime_type_supported():
                policy.use()
            else:
                policy.ignore()
            return True
        if decision_type not in (PolicyType.NAVIGATION_ACTION, PolicyType.NEW_WINDOW_ACTION):
            policy.ignore()
            return True
        action = policy.get_navigation_action()
        uri = action.get_request().get_uri()
        clicked = (action.is_user_gesture() and not action.is_redirect()
                   and action.get_navigation_type() == self.WebKit2.NavigationType.LINK_CLICKED)
        decision = dw.navigation_decision(uri, self.origin, user_initiated=clicked,
                                          new_window=decision_type == PolicyType.NEW_WINDOW_ACTION)
        if decision == dw.ALLOW:
            policy.use()
        else:
            policy.ignore()
            if decision == dw.EXTERNAL:
                try:
                    open_url_default_browser(uri)
                except OSError:
                    self._log("Could not open an external link in the default browser.")
        return True

    @staticmethod
    def _deny_permission(_view, request) -> bool:
        request.deny()
        return True

    @staticmethod
    def _cancel_download(_context, download) -> None:
        download.cancel()
