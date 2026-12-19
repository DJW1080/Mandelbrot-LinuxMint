"""Ordinary fullscreen windows which yield to Cinnamon and dismiss on input."""

import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from . import APP_NAME
from .canvas import FractalCanvas
from .presentation import motion_dismisses, MOTION_GRACE_SECONDS

QUICK_PREVIEW_SECONDS = 10


class FullscreenSession:
    def __init__(self, application, settings, on_closed, on_error, *, elapsed=0.0, place=None, preview=False):
        self.on_closed = on_closed
        self.closed = False
        self.windows = []
        self.canvases = []
        self.started = time.monotonic()
        self.preview = preview
        self.ready_since = None
        self.display = Gdk.Display.get_default()
        pointer = self.display.get_default_seat().get_pointer()
        _, x, y = pointer.get_position()
        self.pointer_origin = (x, y)
        self.monitor_handler = self.display.connect("monitor-removed", lambda *args: self.close("A monitor was disconnected."))
        try:
            for index in range(self.display.get_n_monitors()):
                self._add_window(application, settings, index, on_error, elapsed, place)
        except Exception:
            self.close()
            raise

    def _add_window(self, application, settings, index, on_error, elapsed, place):
        window = Gtk.ApplicationWindow(application=application, title=f"{APP_NAME} fullscreen")
        self.windows.append(window)
        window.set_decorated(False)
        window.set_skip_taskbar_hint(True)
        window.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK
                          | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        window.connect("key-press-event", self._dismiss_event)
        window.connect("button-press-event", self._dismiss_event)
        window.connect("scroll-event", self._dismiss_event)
        window.connect("motion-notify-event", self._motion)
        window.connect("delete-event", self._dismiss_event)
        window.connect("destroy", lambda widget: self.close())
        window.connect("realize", self._hide_cursor)
        canvas = FractalCanvas(settings, on_error, self._frame_ready, elapsed=elapsed, place=place)
        window.add(canvas)
        self.canvases.append(canvas)
        window.fullscreen_on_monitor(Gdk.Screen.get_default(), index)
        window.show_all()

    def _hide_cursor(self, window):
        cursor = Gdk.Cursor.new_for_display(self.display, Gdk.CursorType.BLANK_CURSOR)
        window.get_window().set_cursor(cursor)

    def _dismiss_event(self, widget, event):
        reasons = {Gdk.EventType.KEY_PRESS: "A key was pressed.",
                   Gdk.EventType.BUTTON_PRESS: "A mouse button was pressed.",
                   Gdk.EventType.SCROLL: "The mouse wheel was used."}
        self.close(reasons.get(event.type, "The fullscreen window was closed."))
        return True

    def _motion(self, widget, event):
        position = (event.x_root, event.y_root)
        elapsed = 0 if self.ready_since is None else time.monotonic() - self.ready_since
        if elapsed < MOTION_GRACE_SECONDS:
            self.pointer_origin = position
        elif motion_dismisses(self.pointer_origin, position, elapsed):
            self.close("The pointer moved.")
        return True

    def _frame_ready(self, name, width, height):
        if self.ready_since is None and all(canvas.frame_count > 0 for canvas in self.canvases):
            self.ready_since = time.monotonic()

    def close(self, reason=None):
        if self.closed:
            return
        self.closed = True
        self.display.disconnect(self.monitor_handler)
        for window in self.windows:
            window.destroy()
        quick_exit = self.preview and reason and time.monotonic() - self.started <= QUICK_PREVIEW_SECONDS
        self.on_closed(f"Fullscreen ended. {reason}" if quick_exit else None)
