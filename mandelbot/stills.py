"""Render clean PNGs and place thumbnails with the preview's OpenGL context."""

from contextlib import contextmanager
import ctypes as ct
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib

from . import gl_api as api
from .config import Settings
from .progressive import FrameTarget
from .tour import REGIONS, REGION_SECONDS, fit_view, sample

MIN_EXPORT_WIDTH = 1920
THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT = 144, 81
STRIP_PIXELS = 16_000
STRIP_INTERVAL_MS = 16
GL_VIEWPORT = 0x0BA2
GL_TEXTURE_BINDING_2D = 0x8069
GL_ACTIVE_TEXTURE = 0x84E0
GL_MAX_TEXTURE_SIZE = 0x0D33


def export_dimensions(preview_width, preview_height):
    if preview_width < 1 or preview_height < 1:
        raise ValueError("The preview is empty.")
    width = max(MIN_EXPORT_WIDTH, preview_width)
    return width, max(1, round(width * preview_height / preview_width))


def _pixbuf(pixels, width, height):
    stride = width * 4
    rows = b"".join(pixels[row * stride:(row + 1) * stride] for row in reversed(range(height)))
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(rows), GdkPixbuf.Colorspace.RGB,
                                          True, 8, width, height, stride)


def _write_png(pixbuf, path):
    path = Path(path)
    with NamedTemporaryFile(prefix=".mandelbrot-", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        pixbuf.savev(str(temporary), "png", [], [])
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def _offscreen(gl):
    framebuffer, texture_unit, texture = ct.c_int(), ct.c_int(), ct.c_int()
    viewport = (ct.c_int * 4)()
    gl.glGetIntegerv(api.GL_FRAMEBUFFER_BINDING, ct.byref(framebuffer))
    gl.glGetIntegerv(GL_VIEWPORT, viewport)
    gl.glGetIntegerv(GL_ACTIVE_TEXTURE, ct.byref(texture_unit))
    gl.glActiveTexture(api.GL_TEXTURE0)
    gl.glGetIntegerv(GL_TEXTURE_BINDING_2D, ct.byref(texture))
    try:
        yield
    finally:
        gl.glDisable(api.GL_SCISSOR_TEST)
        gl.glBindFramebuffer(api.GL_FRAMEBUFFER, framebuffer.value)
        gl.glViewport(*viewport)
        gl.glActiveTexture(api.GL_TEXTURE0)
        gl.glBindTexture(api.GL_TEXTURE_2D, texture.value)
        gl.glActiveTexture(texture_unit.value)


class _Stills:
    def __init__(self, canvas, width, height, pictures, ready, complete):
        self.canvas = canvas
        self.renderer = canvas.renderer
        self.width, self.height = width, height
        self.pictures = iter(pictures)
        self.ready = ready
        self.complete = complete
        self.target = None
        self.row = 0
        self.source = GLib.timeout_add(STRIP_INTERVAL_MS, self._step, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def _make_current(self):
        if self.renderer is None or self.canvas.renderer is not self.renderer or self.canvas.closed:
            return False
        self.canvas.make_current()
        return self.canvas.get_error() is None

    def _delete_target(self):
        if self.target is not None:
            if self._make_current():
                self.target.close()
            self.target = None

    def cancel(self):
        if self.source is not None:
            GLib.source_remove(self.source)
            self.source = None
        self._delete_target()

    def _step(self):
        try:
            if not self._make_current():
                raise RuntimeError("The OpenGL preview is unavailable.")
            if self._draw():
                return GLib.SOURCE_CONTINUE
        except Exception as error:
            self.source = None
            self._delete_target()
            if self.complete is not None:
                self.complete(error)
        else:
            if self.source is None:
                return GLib.SOURCE_REMOVE
            self.source = None
            if self.complete is not None:
                self.complete(None)
        return GLib.SOURCE_REMOVE

    def _draw(self):
        renderer = self.renderer.orbit_renderer
        gl = renderer.gl
        with _offscreen(gl):
            if self.target is None:
                picture = next(self.pictures, None)
                if picture is None:
                    return False
                self.index, view, self.settings, self.phase = picture
                self.view = replace(fit_view(view, self.width, self.height), opacity=1.0)
                limit = ct.c_int()
                gl.glGetIntegerv(GL_MAX_TEXTURE_SIZE, ct.byref(limit))
                if max(self.width, self.height) > limit.value:
                    raise ValueError("The image is larger than the graphics driver supports.")
                self.target = FrameTarget(gl, self.width, self.height)
                self.row = 0

            self.target.bind()
            rows = min(max(1, STRIP_PIXELS // self.width), self.height - self.row)
            gl.glEnable(api.GL_SCISSOR_TEST)
            gl.glScissor(0, self.row, self.width, rows)
            renderer.draw(self.width, self.height, self.view, self.settings, self.phase)
            gl.glFinish()
            self.row += rows
            if self.row < self.height:
                return True

            pixels = renderer.read_pixels(self.width, self.height)
            self.target.close()
            self.target = None

        self.ready(self.index, _pixbuf(pixels, self.width, self.height))
        return self.source is not None


def save_image(canvas, path, complete):
    """Save the selected camera position including its palette and quality."""
    width, height = canvas.frame_size
    width, height = export_dimensions(width, height)
    pictures = [(0, canvas.current_view(), canvas.settings, canvas.phase)]
    return _Stills(canvas, width, height, pictures,
                   lambda index, pixbuf: _write_png(pixbuf, path), complete).cancel


def make_thumbnails(canvas, ready, complete=None):
    """Render the gallery with a fixed camera sample and palette for each place."""
    settings = Settings(palette="Cobalt & gold", quality="Eco")
    pictures = ((index, sample(REGION_SECONDS * 0.45, place=index), settings, 0.0)
                for index in range(len(REGIONS)))
    return _Stills(canvas, THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT, pictures, ready, complete).cancel
