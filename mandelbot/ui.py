"""GTK studio, place browser, and desktop preferences."""

from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk, Pango

from . import APP_NAME
from .canvas import FractalCanvas
from .config import Settings, PALETTES, QUALITY, MAX_IDLE_MINUTES
from .quality import speed_to_position, position_to_speed
from .stills import make_thumbnails, save_image
from .tour import REGIONS, REGION_SECONDS

WINDOW_WIDTH, WINDOW_HEIGHT = 1080, 760
COMPACT_WIDTH = 815
SPEED_SLIDER_STEP = 0.005


def label(text, style=None):
    widget = Gtk.Label(label=text, xalign=0)
    widget.get_style_context().add_class("mandelbot-text")
    if style:
        widget.get_style_context().add_class(style)
    return widget


class SettingsWindow(Gtk.ApplicationWindow):
    def __init__(self, application, settings):
        super().__init__(application=application, title=APP_NAME)
        self.app = application
        self.place = settings.place
        self.updating_controls = False
        self.updating_progress = False
        self.thumbnail_job = None
        self.export_job = None
        self.thumbnail_images = []
        self.set_default_size(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.get_style_context().add_class("mandelbot")
        self.connect("destroy", self._cancel_image_jobs)

        header = Gtk.HeaderBar(title=APP_NAME, subtitle="Fractal studio")
        header.set_show_close_button(True)
        self.set_titlebar(header)
        self.fullscreen_button = Gtk.Button(label="Start fullscreen")
        self.fullscreen_button.get_style_context().add_class("suggested-action")
        self.fullscreen_button.connect("clicked", self._fullscreen)
        header.pack_end(self.fullscreen_button)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(outer)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        outer.pack_start(scroll, True, True, 0)
        self.columns = Gtk.Box(spacing=18)
        self.columns.set_border_width(18)
        scroll.add(self.columns)
        self.connect("size-allocate", self._resize_columns)

        self.place_panel = self._place_browser()
        self.columns.pack_start(self.place_panel, False, True, 0)
        self.studio = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.columns.pack_start(self.studio, True, True, 0)
        self._build_preview(self.studio, settings)

        tabs = Gtk.Notebook()
        tabs.get_style_context().add_class("mandelbot-panel")
        tabs.append_page(self._studio_controls(settings), Gtk.Label(label="Studio controls"))
        tabs.append_page(self._desktop_controls(settings), Gtk.Label(label="Desktop"))
        self.studio.pack_start(tabs, False, True, 0)

        footer = Gtk.Box(spacing=8)
        footer.set_border_width(12)
        self.status = label("", "dim-label")
        self.status.set_line_wrap(True)
        footer.pack_start(self.status, True, True, 0)
        self.save_button = Gtk.Button(label="Save preferences")
        self.save_button.get_style_context().add_class("suggested-action")
        self.save_button.connect("clicked", self._save)
        footer.pack_end(self.save_button, False, False, 0)
        self.cancel_button = Gtk.Button(label="Cancel")
        self.cancel_button.connect("clicked", lambda button: self.destroy())
        footer.pack_end(self.cancel_button, False, False, 0)
        defaults = Gtk.Button(label="Defaults")
        defaults.connect("clicked", self._defaults)
        footer.pack_end(defaults, False, False, 0)
        outer.pack_end(footer, False, False, 0)
        self._automatic_changed()

    def _place_browser(self):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        panel.get_style_context().add_class("mandelbot-panel")
        panel.pack_start(label("Places to explore", "mandelbot-section"), False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_size_request(230, 210)
        panel.pack_start(scroll, True, True, 0)
        self.places = Gtk.ListBox()
        self.places.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.places.set_activate_on_single_click(True)
        self.places.set_header_func(self._place_header)
        scroll.add(self.places)
        for region in REGIONS:
            row = Gtk.ListBoxRow()
            tile = Gtk.Box(spacing=9)
            tile.set_border_width(5)
            image = Gtk.Image.new_from_icon_name("image-loading-symbolic", Gtk.IconSize.BUTTON)
            image.set_size_request(92, 52)
            self.thumbnail_images.append(image)
            tile.pack_start(image, False, False, 0)
            title = label(region.name)
            title.set_line_wrap(True)
            title.set_max_width_chars(17)
            tile.pack_start(title, True, True, 0)
            row.set_tooltip_text(region.description)
            row.add(tile)
            self.places.add(row)
        self.places.select_row(self.places.get_row_at_index(self.place))
        self.places.connect("row-activated", self._place_activated)
        return panel

    def _place_header(self, row, before):
        group = REGIONS[row.get_index()].group
        if before is None or REGIONS[before.get_index()].group != group:
            caption = label(group, "mandelbot-section")
            caption.set_margin_top(10)
            caption.set_margin_bottom(4)
            row.set_header(caption)
        else:
            row.set_header(None)

    def _build_preview(self, studio, settings):
        self.frame_label = label(REGIONS[self.place].name, "mandelbot-title")
        studio.pack_start(self.frame_label, False, False, 0)
        self.gpu_label = label("Starting graphics acceleration…", "dim-label")
        self.gpu_label.set_ellipsize(Pango.EllipsizeMode.END)
        studio.pack_start(self.gpu_label, False, False, 0)
        self.canvas = FractalCanvas(settings, self.app.report_error, self._frame_ready)
        self.canvas.set_size_request(310, 180)
        frame = Gtk.Frame()
        frame.add(self.canvas)
        studio.pack_start(frame, True, True, 0)

        self.progress = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.001)
        self.progress.set_draw_value(False)
        self.progress.get_accessible().set_name("Position in the current zoom")
        self.progress.connect("value-changed", self._scrub)
        studio.pack_start(self.progress, False, True, 0)

        actions = Gtk.FlowBox()
        actions.set_selection_mode(Gtk.SelectionMode.NONE)
        actions.set_column_spacing(6)
        actions.set_row_spacing(6)
        self.previous_button = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON)
        self.previous_button.get_accessible().set_name("Previous place")
        self.previous_button.set_tooltip_text("Previous place")
        self.previous_button.connect("clicked", lambda button: self._step(-1))
        actions.add(self.previous_button)
        self.pause_button = Gtk.Button(label="Pause preview")
        self.pause_button.connect("clicked", self._toggle_pause)
        actions.add(self.pause_button)
        self.next_button = Gtk.Button.new_from_icon_name("go-next-symbolic", Gtk.IconSize.BUTTON)
        self.next_button.get_accessible().set_name("Next place")
        self.next_button.set_tooltip_text("Next place")
        self.next_button.connect("clicked", lambda button: self._step(1))
        actions.add(self.next_button)
        self.image_button = Gtk.Button(label="Save image…")
        self.image_button.set_sensitive(False)
        self.image_button.connect("clicked", self._save_image)
        actions.add(self.image_button)
        self.copy_button = Gtk.Button(label="Copy view details")
        self.copy_button.connect("clicked", self._copy_view)
        actions.add(self.copy_button)
        studio.pack_start(actions, False, True, 0)

    def _studio_controls(self, settings):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        panel.set_border_width(10)
        self.palette = self._combo(panel, "Colour palette", PALETTES, settings.palette)
        self.quality = self._combo(panel, "Rendering quality", QUALITY, settings.quality)
        panel.pack_start(label("Journey speed"), False, False, 0)
        self.speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, SPEED_SLIDER_STEP)
        self.speed.set_digits(3)
        self.speed.set_round_digits(-1)
        self.speed.connect("format-value", lambda scale, value: f"{position_to_speed(value):.2f}×")
        self.speed.set_value(speed_to_position(settings.speed))
        self.speed.connect("value-changed", self._preview_changed)
        self.speed.get_accessible().set_name("Journey speed")
        panel.pack_start(self.speed, False, False, 0)
        self.repeat = Gtk.CheckButton(label="Repeat this place", active=settings.repeat)
        self.repeat.connect("toggled", self._repeat_changed)
        panel.pack_start(self.repeat, False, False, 0)
        self.cycle_colours = Gtk.CheckButton(label="Cycle colours", active=settings.cycle_colours)
        self.cycle_colours.connect("toggled", self._preview_changed)
        panel.pack_start(self.cycle_colours, False, False, 0)
        return panel

    def _desktop_controls(self, settings):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        panel.set_border_width(10)
        row = Gtk.Box(spacing=12)
        row.pack_start(label("Start when idle"), True, True, 0)
        self.automatic = Gtk.Switch(active=settings.automatic)
        self.automatic.get_accessible().set_name("Start when idle")
        self.automatic.connect("notify::active", self._automatic_changed)
        row.pack_end(self.automatic, False, False, 0)
        panel.pack_start(row, False, False, 0)
        idle_row = Gtk.Box(spacing=9)
        idle_row.pack_start(label("After"), False, False, 0)
        self.delay = Gtk.SpinButton.new_with_range(1, MAX_IDLE_MINUTES, 1)
        self.delay.set_value(settings.idle_minutes)
        self.delay.get_accessible().set_name("Idle delay in minutes")
        idle_row.pack_start(self.delay, False, False, 0)
        idle_row.pack_start(label("minutes"), False, False, 0)
        panel.pack_start(idle_row, False, False, 0)
        self.autostart = Gtk.CheckButton(label="Start automatically when I sign in", active=settings.autostart)
        panel.pack_start(self.autostart, False, False, 0)
        note = label("Cinnamon controls screen locking.", "dim-label")
        note.set_line_wrap(True)
        panel.pack_start(note, False, False, 0)
        return panel

    def _resize_columns(self, window, allocation):
        orientation = (Gtk.Orientation.VERTICAL if allocation.width < COMPACT_WIDTH
                       else Gtk.Orientation.HORIZONTAL)
        if self.columns.get_orientation() != orientation:
            self.columns.set_orientation(orientation)
            first = self.studio if orientation == Gtk.Orientation.VERTICAL else self.place_panel
            self.columns.reorder_child(first, 0)

    def _combo(self, parent, title, choices, selected):
        row = Gtk.Box(spacing=8)
        row.pack_start(label(title), True, True, 0)
        combo = Gtk.ComboBoxText()
        combo.get_accessible().set_name(title)
        for choice in choices:
            combo.append(choice, choice)
        combo.set_active_id(selected)
        combo.connect("changed", self._preview_changed)
        row.pack_end(combo, False, False, 0)
        parent.pack_start(row, False, False, 0)
        return combo

    def read_settings(self):
        automatic = self.automatic.get_active()
        return Settings(palette=self.palette.get_active_id(), quality=self.quality.get_active_id(),
            speed=position_to_speed(self.speed.get_value()), idle_minutes=self.delay.get_value_as_int(),
            automatic=automatic, autostart=automatic and self.autostart.get_active(), place=self.place,
            repeat=self.repeat.get_active(), cycle_colours=self.cycle_colours.get_active())

    def _preview_changed(self, *args):
        if not self.updating_controls and hasattr(self, "autostart"):
            self.canvas.settings = self.read_settings()

    def _automatic_changed(self, *args):
        enabled = self.automatic.get_active()
        self.delay.set_sensitive(enabled)
        self.autostart.set_sensitive(enabled)
        if not enabled:
            self.autostart.set_active(False)

    def _place_activated(self, browser, row):
        self._select_place(row.get_index())

    def _select_place(self, index):
        self.place = index
        self.places.select_row(self.places.get_row_at_index(index))
        self.canvas.select_place(index)
        self.canvas.settings = self.read_settings()

    def _step(self, direction):
        index = self.canvas.current_view().place
        self._select_place((index + direction) % len(REGIONS))

    def _repeat_changed(self, button):
        if self.updating_controls:
            return
        view = self.canvas.current_view()
        if button.get_active():
            paused = self.canvas.paused
            self._select_place(view.place)
            self.canvas.seek(view.position)
            self._set_paused(paused)
        else:
            self._preview_changed()

    def _scrub(self, slider):
        if not self.updating_progress:
            self.canvas.seek(slider.get_value())
            self._set_paused(True)

    def _set_paused(self, paused):
        self.canvas.paused = paused
        self.pause_button.set_label("Resume preview" if paused else "Pause preview")

    def _toggle_pause(self, button):
        self._set_paused(not self.canvas.paused)

    def _frame_ready(self, name, width, height):
        self.frame_label.set_text(name)
        self.gpu_label.set_text(f"{self.canvas.renderer.name.split(' (')[0]}  ·  {width} × {height}")
        self.gpu_label.set_tooltip_text(self.canvas.renderer.name)
        self.updating_progress = True
        self.progress.set_value(self.canvas.current_view().position)
        self.updating_progress = False
        if self.thumbnail_job is None:
            self.thumbnail_job = make_thumbnails(self.canvas, self._thumbnail_ready)
            self.image_button.set_sensitive(True)

    def _thumbnail_ready(self, index, pixbuf):
        preview = pixbuf.scale_simple(92, 52, GdkPixbuf.InterpType.BILINEAR)
        self.thumbnail_images[index].set_from_pixbuf(preview)

    def _fullscreen(self, button):
        self.app.show_fullscreen(self.read_settings(), elapsed=self.canvas.elapsed,
                                 place=self.canvas.start_place, preview=True)

    def _copy_view(self, button):
        view = self.canvas.current_view()
        text = (f"{view.name}\nZoom: {REGIONS[0].start_span / view.span:.6g}×\n"
                f"Centre: {view.real:.17g}, {view.imaginary:.17g}\n"
                f"Palette: {self.palette.get_active_id()}\n"
                f"Position: {view.position * REGION_SECONDS:.2f} / {REGION_SECONDS:g} s")
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()
        self.status.set_text("View details copied.")

    def _save_image(self, button):
        paused = self.canvas.paused
        self._set_paused(True)
        chooser = Gtk.FileChooserNative.new("Save Mandelbrot image", self, Gtk.FileChooserAction.SAVE,
                                            "Save", "Cancel")
        chooser.set_modal(True)
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name(f"{self.canvas.current_view().name.lower().replace(' ', '-')}.png")

        def selected(dialog, response):
            filename = dialog.get_filename()
            dialog.destroy()
            try:
                if response == Gtk.ResponseType.ACCEPT and filename is not None:
                    button.set_sensitive(False)
                    self.status.set_text("Rendering PNG…")
                    self.export_job = save_image(self.canvas, Path(filename), self._image_saved)
            except Exception as error:
                self._image_saved(error)
            finally:
                self._set_paused(paused)

        chooser.connect("response", selected)
        chooser.show()

    def _image_saved(self, error):
        self.export_job = None
        self.image_button.set_sensitive(True)
        if error is not None:
            self.status.set_text("Image could not be saved.")
            self.app.report_error(error)
        else:
            self.status.set_text("Image saved.")

    def _cancel_image_jobs(self, widget):
        for cancel in (self.export_job, self.thumbnail_job):
            if cancel is not None:
                cancel()

    def _defaults(self, button):
        settings = Settings()
        self.updating_controls = True
        self.palette.set_active_id(settings.palette)
        self.quality.set_active_id(settings.quality)
        self.speed.set_value(speed_to_position(settings.speed))
        self.repeat.set_active(settings.repeat)
        self.cycle_colours.set_active(settings.cycle_colours)
        self.automatic.set_active(settings.automatic)
        self.delay.set_value(settings.idle_minutes)
        self.autostart.set_active(settings.autostart)
        self.updating_controls = False
        self._select_place(settings.place)
        self._set_paused(False)
        self.status.set_text("Defaults restored. Save preferences to keep them.")

    def _save(self, button):
        try:
            settings = self.read_settings()
        except Exception as error:
            self.app.report_error(error)
            return
        button.set_sensitive(False)
        self.cancel_button.set_sensitive(False)

        def complete(error):
            if self.app.window is not self:
                return
            button.set_sensitive(True)
            self.cancel_button.set_sensitive(True)
            if error is not None:
                self.app.report_error(error)
                return
            text = "Saved. Automatic mode is running." if settings.automatic else "Preferences saved. Automatic mode is off."
            self.status.set_text(text)

        self.app.save_preferences(settings, complete)
