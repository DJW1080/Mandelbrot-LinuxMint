"""Bounded GPU refinement with smooth reprojection of completed native images."""

import ctypes as ct
from dataclasses import replace
import math

from . import gl_api as api
from .gpu_renderer import GpuRenderer, SHADER_DIRECTORY

INITIAL_STRIP_PIXELS = 65_000
MIN_STRIP_PIXELS = 35_000
MAX_STRIP_PIXELS = 260_000
TARGET_STRIP_NS = 12_000_000
MAX_ENLARGEMENT = 1.35


class FrameTarget:
    def __init__(self, gl, width, height):
        self.gl = gl
        self.width, self.height = width, height
        self.framebuffer, self.texture = ct.c_uint(), ct.c_uint()
        gl.glGenFramebuffers(1, ct.byref(self.framebuffer))
        gl.glGenTextures(1, ct.byref(self.texture))
        gl.glBindTexture(api.GL_TEXTURE_2D, self.texture)
        gl.glTexImage2D(api.GL_TEXTURE_2D, 0, api.GL_SRGB8_ALPHA8, width, height, 0,
                        api.GL_RGBA, api.GL_UNSIGNED_BYTE, None)
        for option in (api.GL_TEXTURE_MIN_FILTER, api.GL_TEXTURE_MAG_FILTER):
            gl.glTexParameteri(api.GL_TEXTURE_2D, option, api.GL_LINEAR)
        for option in (api.GL_TEXTURE_WRAP_S, api.GL_TEXTURE_WRAP_T):
            gl.glTexParameteri(api.GL_TEXTURE_2D, option, api.GL_CLAMP_TO_EDGE)
        self.bind()
        gl.glFramebufferTexture2D(api.GL_FRAMEBUFFER, api.GL_COLOR_ATTACHMENT0, api.GL_TEXTURE_2D, self.texture, 0)
        if gl.glCheckFramebufferStatus(api.GL_FRAMEBUFFER) != api.GL_FRAMEBUFFER_COMPLETE:
            self.close()
            raise RuntimeError(f"Cannot allocate a {width} × {height} GPU frame.")
        gl.check()
        self.view = None
        self.settings = None
        self.phase = None

    def bind(self):
        self.gl.glBindFramebuffer(api.GL_FRAMEBUFFER, self.framebuffer)

    def close(self):
        self.gl.glDeleteFramebuffers(1, ct.byref(self.framebuffer))
        self.gl.glDeleteTextures(1, ct.byref(self.texture))


def fit_image(width, height, pixels):
    if width * height <= pixels:
        return width, height
    scale = math.sqrt(pixels / (width * height))
    reduced_width = max(1, int(width * scale))
    return reduced_width, max(1, math.ceil(reduced_width * height / width))


class ProgressiveRenderer:
    """Render complete textures, then reproject them while the next image refines."""

    def __init__(self):
        self.orbit_renderer = GpuRenderer()
        self.gl = self.orbit_renderer.gl
        self.name, self.version = self.orbit_renderer.name, self.orbit_renderer.version
        self.front = self.back = self.outgoing = self.fallback = None
        self.previous_view = self.outgoing_view = None
        self.output_size = None
        self.next_row = 0
        self.settled = False
        self.detail_frames = 0
        self.strip_pixels = INITIAL_STRIP_PIXELS
        self.timed_pixels = 0
        self.timer = ct.c_uint()
        self.gl.glGenQueries(1, ct.byref(self.timer))
        shaders = []
        try:
            for filename, kind in [('fullscreen.vert', api.GL_VERTEX_SHADER), ('present.frag', api.GL_FRAGMENT_SHADER)]:
                shaders.append(self.gl.compile_shader(kind, (SHADER_DIRECTORY / filename).read_text()))
            self.program = self.gl.link_program(shaders)
        finally:
            for shader in shaders:
                self.gl.glDeleteShader(shader)
        names = ['uImage', 'uResolution', 'uScale', 'uOffset', 'uOutgoing',
                 'uOldScale', 'uOldOffset', 'uOpacity']
        self.uniforms = {name: self.gl.glGetUniformLocation(self.program, name.encode()) for name in names}

    @property
    def ready(self):
        return self.front is not None and self.front.view is not None

    def _resize(self, target, width, height):
        if target is not None:
            if (target.width, target.height) == (width, height):
                return target
            target.close()
        return FrameTarget(self.gl, width, height)

    def _update_budget(self):
        if not self.timed_pixels:
            return
        available = ct.c_int()
        self.gl.glGetQueryObjectiv(self.timer, api.GL_QUERY_RESULT_AVAILABLE, ct.byref(available))
        if not available.value:
            return
        elapsed = ct.c_uint64()
        self.gl.glGetQueryObjectui64v(self.timer, api.GL_QUERY_RESULT, ct.byref(elapsed))
        if elapsed.value:
            target = int(TARGET_STRIP_NS * self.timed_pixels / elapsed.value)
            self.strip_pixels = min(MAX_STRIP_PIXELS, self.strip_pixels * 2, max(MIN_STRIP_PIXELS, target))
        self.timed_pixels = 0

    def _draw_strip(self, target, row, rows, *, timed=False):
        gl = self.gl
        target.bind()
        gl.glEnable(api.GL_SCISSOR_TEST)
        gl.glScissor(0, row, target.width, rows)
        if timed:
            gl.glBeginQuery(api.GL_TIME_ELAPSED, self.timer)
        try:
            self.orbit_renderer.draw(target.width, target.height, target.view, target.settings, target.phase)
        finally:
            if timed:
                gl.glEndQuery(api.GL_TIME_ELAPSED)
                self.timed_pixels = target.width * rows
            gl.glDisable(api.GL_SCISSOR_TEST)

    def _refine(self, width, height, view, settings, phase, moving):
        target = self.back
        if self.next_row:
            stale = (target.settings != settings or target.view.name != view.name or target.view.span < view.span
                     or (moving and target.view.span > MAX_ENLARGEMENT * view.span)
                     or (not moving and (target.view != view or target.phase != phase
                                        or (target.width, target.height) != (width, height))))
            if stale:
                self.next_row = 0
        if not self.next_row:
            size = width, height
            if moving:
                previous = self.previous_view
                frames = 8
                if previous is not None and previous.name == view.name and previous.span > view.span:
                    frames = max(1, min(30, int(math.log(1.30) / (2 * math.log(previous.span / view.span)))))
                size = fit_image(width, height, self.strip_pixels * frames)
            target = self.back = self._resize(target, *size)
            target.view, target.settings, target.phase = view, settings, phase
        rows = min(max(1, self.strip_pixels // target.width), target.height - self.next_row)
        self._draw_strip(target, self.next_row, rows, timed=not self.timed_pixels)
        self.next_row += rows
        if self.next_row >= target.height:
            self.front, self.back = target, self.front
            self.next_row = 0
            self.detail_frames += 1

    def _ensure_front(self, width, height, view, settings, phase, moving):
        if self.ready and self.front.view.name == view.name and self.front.settings.palette == settings.palette:
            if not moving or view.span <= self.front.view.span <= MAX_ENLARGEMENT * view.span:
                return
        if not moving:
            return
        size = fit_image(width, height, INITIAL_STRIP_PIXELS)
        target = self.fallback = self._resize(self.fallback, *size)
        target.view, target.settings, target.phase = view, replace(settings, quality="Eco"), phase
        self._draw_strip(target, 0, target.height)
        self.front, self.fallback = target, self.front

    def _transform(self, target, view, width, height, scale_uniform, offset_uniform):
        scale = view.span / target.view.span
        aspect = target.width / target.height
        self.gl.glUniform2f(self.uniforms[scale_uniform], scale, scale * height * aspect / width)
        self.gl.glUniform2f(self.uniforms[offset_uniform],
            (view.real - target.view.real) / target.view.span,
            (view.imaginary - target.view.imaginary) * aspect / target.view.span)

    def _present(self, width, height, view, opacity):
        gl = self.gl
        gl.glViewport(0, 0, width, height)
        gl.glDisable(api.GL_FRAMEBUFFER_SRGB)
        target = self.front if self.ready and self.front.view.name == view.name else None
        if target is None and self.outgoing is not None:
            target, view = self.outgoing, self.outgoing_view
        if target is None:
            gl.glClearColor(0.02, 0.035, 0.06, 1)
            gl.glClear(api.GL_COLOR_BUFFER_BIT)
            return
        dissolve = self.outgoing is not None and target is not self.outgoing
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.orbit_renderer.vertex_array)
        gl.glActiveTexture(api.GL_TEXTURE0)
        gl.glBindTexture(api.GL_TEXTURE_2D, target.texture)
        gl.glUniform1i(self.uniforms['uImage'], 0)
        gl.glUniform2f(self.uniforms['uResolution'], width, height)
        self._transform(target, view, width, height, 'uScale', 'uOffset')
        if dissolve:
            gl.glActiveTexture(api.GL_TEXTURE1)
            gl.glBindTexture(api.GL_TEXTURE_2D, self.outgoing.texture)
            gl.glUniform1i(self.uniforms['uOutgoing'], 1)
            self._transform(self.outgoing, self.outgoing_view, width, height, 'uOldScale', 'uOldOffset')
            gl.glActiveTexture(api.GL_TEXTURE0)
        gl.glUniform1f(self.uniforms['uOpacity'], opacity if dissolve else 1.0)
        gl.glDrawArrays(api.GL_TRIANGLES, 0, 3)

    def _exact(self, width, height, view, settings, phase):
        return (self.ready and (self.front.width, self.front.height) == (width, height)
                and self.front.view == view and self.front.settings == settings and self.front.phase == phase)

    def _prepare(self, width, height, view, palette):
        if self.output_size != (width, height):
            self._clear_targets()
            self.output_size = width, height
        if self.outgoing is not None and (view.opacity >= 1 or self.outgoing.settings.palette != palette):
            self.outgoing.close()
            self.outgoing = None
        previous = self.previous_view
        if (view.opacity < 1 and self.ready and previous is not None
                and self.front.settings.palette == palette
                and (view.name != previous.name or view.span > previous.span)):
            if self.outgoing is not None:
                self.outgoing.close()
            self.outgoing, self.front = self.front, None
            self.outgoing_view = previous
            self.next_row = 0

    def draw(self, width, height, view, settings, phase, *, moving=False):
        previous = ct.c_int()
        self.gl.glGetIntegerv(api.GL_FRAMEBUFFER_BINDING, ct.byref(previous))
        opaque_view = replace(view, opacity=1)
        try:
            self._prepare(width, height, view, settings.palette)
            self._update_budget()
            if not self._exact(width, height, opaque_view, settings, phase):
                self._refine(width, height, opaque_view, settings, phase, moving)
                self._ensure_front(width, height, opaque_view, settings, phase, moving)
        finally:
            self.gl.glDisable(api.GL_SCISSOR_TEST)
            self.gl.glBindFramebuffer(api.GL_FRAMEBUFFER, previous.value)
        self._present(width, height, opaque_view, view.opacity)
        self.previous_view = view
        self.settled = self._exact(width, height, opaque_view, settings, phase)

    def read_pixels(self, width, height):
        return self.orbit_renderer.read_pixels(width, height)

    def _clear_targets(self):
        for target in (self.front, self.back, self.outgoing, self.fallback):
            if target is not None:
                target.close()
        self.front = self.back = self.outgoing = self.fallback = None
        self.next_row = 0

    def close(self):
        self._clear_targets()
        self.gl.glDeleteQueries(1, ct.byref(self.timer))
        self.gl.glDeleteProgram(self.program)
        self.orbit_renderer.close()
