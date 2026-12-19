"""Single-instance GTK application: settings, fullscreen display and idle watcher."""

import logging
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from . import APP_NAME
from .config import load_settings, save_settings
from .desktop import DesktopState
from .fullscreen import FullscreenSession
from .integration import update_autostart
from .ui import SettingsWindow
from .watcher import IdleWatcher

APPLICATION_ID = "org.mandelbot.Screensaver"
GUARD_SECONDS = 1
STYLE = b"""
.mandelbot { background-color: #13162b; color: #e9eefc; }
.mandelbot headerbar { background-image: linear-gradient(to right, #252653, #343153); color: #f3efff; }
.mandelbot-text { color: #e3edef; }
.mandelbot checkbutton label { color: #e3edef; }
.mandelbot scale value { color: #bcd1d7; }
.mandelbot scale label { color: #aab5d5; }
.mandelbot .dim-label { color: #aab5d5; }
.mandelbot-title { font-size: 23px; font-weight: bold; }
.mandelbot-section { font-size: 12px; font-weight: bold; color: #7ee2cb; }
.mandelbot button { padding: 6px 10px; }
.mandelbot frame { border: 1px solid #3d436c; }
.mandelbot .mandelbot-panel { background-color: #1d2140; }
.mandelbot list { background-color: #191e37; }
.mandelbot list row { padding: 1px 4px; }
.mandelbot list row:selected { background-color: #374979; }
.mandelbot list row:hover { background-color: #303c63; }
.mandelbot notebook header, .mandelbot notebook stack { background-color: #1d2140; }
.mandelbot-hint { background: rgba(5, 12, 18, 0.8); color: #e6f4f2; padding: 12px 20px; border-radius: 20px; }
"""


class MandelbotApplication(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APPLICATION_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None
        self.session = None
        self.watcher = None
        self.desktop = None
        self.guard_timer = None
        self.guard_pending = False
        self.fullscreen_request = None
        self.watcher_request = None
        self.settings = None
        self.restore_settings_window = False
        self.shutting_down = False
        self.exit_status = 0

    def do_startup(self):
        GLib.set_application_name(APP_NAME)
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_data(STYLE)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        root = Path(__file__).resolve().parent.parent
        icon = root / "data/mandelbot.svg"
        if icon.is_file():
            Gtk.Window.set_default_icon_from_file(str(icon))
        else:
            Gtk.Window.set_default_icon_name("mandelbot")

    def do_activate(self):
        try:
            opening = self.window is None
            if opening:
                self.settings = load_settings()
                self.window = SettingsWindow(self, self.settings)
                self.window.connect("destroy", self._window_closed)
            self.stop_fullscreen()
            self.window.show_all()
            self.window.present()
            if opening and self.settings.automatic and self.watcher is None and self.watcher_request is None:
                self.start_watcher(self.settings)
        except Exception as error:
            self.report_error(error)

    def do_command_line(self, command_line):
        arguments = command_line.get_arguments()[1:]
        pending_command = command_line

        def complete(error):
            nonlocal pending_command
            invocation, pending_command = pending_command, None
            if error is not None:
                invocation.printerr_literal(f"{APP_NAME}: {error}\n")
                invocation.set_exit_status(1)
                if not invocation.get_is_remote():
                    self.exit_status = 1
            if hasattr(invocation, 'done'):
                invocation.done()

        try:
            if "--quit" in arguments:
                self.quit()
            elif "--watch" in arguments:
                settings = load_settings()
                if settings.automatic:
                    self.start_watcher(settings, complete)
            elif "--fullscreen" in arguments:
                self.show_fullscreen(load_settings(), complete)
            else:
                self.activate()
        except Exception as error:
            complete(error)
            return 1
        return command_line.get_exit_status()

    def _window_closed(self, window):
        self.window = None

    def _ensure_desktop(self):
        if self.desktop is None:
            bus = self.get_dbus_connection()
            if bus is None:
                raise RuntimeError("Cannot connect to the desktop session bus.")
            self.desktop = DesktopState(self._desktop_changed, bus)
        return self.desktop

    def save_preferences(self, settings, complete):
        self._configure_watcher(settings, persist=True, complete=complete)

    def start_watcher(self, settings, complete=None):
        self._configure_watcher(settings, persist=False, complete=complete or self._report_operation)

    def _configure_watcher(self, settings, *, persist, complete):
        request = object()
        self.watcher_request = request

        def apply(error):
            if self.watcher_request is not request or self.shutting_down:
                complete(RuntimeError("The automatic-mode request was cancelled."))
                return
            self.watcher_request = None
            replacement = None
            try:
                if error is not None:
                    raise error
                if settings.automatic:
                    replacement = IdleWatcher(settings, self.desktop,
                        lambda: self.show_fullscreen(settings, watcher=replacement),
                        self.stop_fullscreen, self._watcher_error)
                if persist:
                    with update_autostart(settings.autostart):
                        save_settings(settings)
            except Exception as failure:
                if replacement is not None:
                    replacement.close()
                complete(failure)
                return
            self.stop_watcher()
            self.watcher = replacement
            self.settings = settings
            if replacement is not None:
                self.hold()
            complete(None)

        if not settings.automatic:
            apply(None)
            return

        def checked(blocked, error):
            try:
                apply(error)
            finally:
                self.release()

        self.hold()
        try:
            self._ensure_desktop().blocked(checked)
        except Exception as error:
            checked(None, error)

    def _report_operation(self, error):
        if error is not None and not self.shutting_down:
            self.report_error(error)

    def stop_watcher(self):
        if self.watcher is not None:
            self.watcher.close()
            self.watcher = None
            self.release()

    def show_fullscreen(self, settings, complete=None, *, watcher=None, elapsed=0.0, place=None, preview=False):
        if self.session is not None:
            if complete is not None:
                complete(None)
            return
        if self.fullscreen_request is not None:
            if complete is not None:
                complete(RuntimeError("Fullscreen is already starting."))
            return
        request = object()
        self.fullscreen_request = request

        def checked(active, error):
            cancelled = self.fullscreen_request is not request or self.shutting_down
            cancelled = cancelled or (watcher is not None and watcher is not self.watcher)
            if self.fullscreen_request is request:
                self.fullscreen_request = None
            try:
                if cancelled:
                    if complete is not None:
                        complete(RuntimeError("The fullscreen request was cancelled."))
                    return
                if error is not None:
                    raise error
                if active is not False:
                    if watcher is not None:
                        watcher.dismiss()
                    if complete is not None:
                        complete(RuntimeError("Fullscreen is unavailable while Cinnamon's screensaver is active."))
                    return
                self.restore_settings_window = self.window is not None and self.window.get_visible()
                self.session = FullscreenSession(self, settings, self._fullscreen_closed, self._fullscreen_error,
                                                 elapsed=elapsed, place=place, preview=preview)
                if self.restore_settings_window:
                    self.window.hide()
                self.guard_timer = GLib.timeout_add_seconds(GUARD_SECONDS, self._guard)
            except Exception as failure:
                self.stop_fullscreen()
                self.restore_settings_window = False
                (complete or self._report_operation)(failure)
            else:
                if complete is not None:
                    complete(None)
            finally:
                self.release()

        self.hold()
        try:
            self._ensure_desktop().active(checked)
        except Exception as error:
            checked(None, error)

    def stop_fullscreen(self):
        self.fullscreen_request = None
        if self.session is not None:
            self.session.close()

    def _fullscreen_closed(self, reason=None):
        self.session = None
        self.guard_pending = False
        if self.guard_timer:
            GLib.source_remove(self.guard_timer)
            self.guard_timer = None
        if self.watcher is not None:
            self.watcher.dismiss()
        if self.restore_settings_window and self.window is not None and not self.shutting_down:
            self.window.show_all()
            if reason:
                self.window.status.set_text(reason)
        self.restore_settings_window = False

    def _desktop_changed(self, active):
        if active:
            self.stop_fullscreen()
            if self.watcher is not None:
                self.watcher.dismiss()

    def _guard(self):
        if self.guard_pending:
            return GLib.SOURCE_CONTINUE
        session = self.session
        self.guard_pending = True

        def checked(active, error):
            if self.session is not session:
                return
            self.guard_pending = False
            if error is not None:
                self._fullscreen_error(error)
            elif active is not False:
                self.stop_fullscreen()

        self.desktop.active(checked)
        return GLib.SOURCE_CONTINUE

    def _fullscreen_error(self, error):
        self.stop_fullscreen()
        self.report_error(error)

    def _watcher_error(self, error):
        self.stop_watcher()
        self.report_error(error)

    def report_error(self, error):
        self.exit_status = 1
        logging.error("%s", error, exc_info=(type(error), error, error.__traceback__))
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
            message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
            text=f"{APP_NAME} could not complete this action")
        dialog.format_secondary_text(str(error))
        dialog.set_application(self)
        dialog.connect("response", lambda widget, response: widget.destroy())
        dialog.show_all()

    def do_shutdown(self):
        self.shutting_down = True
        self.stop_fullscreen()
        self.stop_watcher()
        if self.window is not None:
            self.window.destroy()
        if self.desktop is not None:
            self.desktop.close()
        Gtk.Application.do_shutdown(self)
