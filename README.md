# Mandelbrot

A new native Mandelbrot screensaver for **Linux Mint Cinnamon on X11**.
Written independently in Python/GTK, GLSL and C, with original colour palettes and
an original icon. No Windows code or assets are included in the application.

## Install

Download the amd64 `.deb` from
[GitHub Releases](https://github.com/DJW1080/Mandelbrot-LinuxMint/releases).
Open it with Mint's package installer, or pass the downloaded filename to `apt`
from your download folder. For example, to install 0.2.0:

```sh
sudo apt install ./mandelbrot_0.2.0_amd64.deb
```

Then open **Mandelbrot** from the application menu. Installation adds the launcher
and application files; it does not change desktop locking, enable automatic
mode, or enable login startup.

Before upgrading an existing installation, run `mandelbot --quit` to stop both
its window and background watcher. Install the update, then reopen Mandelbrot.
This ensures the running renderer and its shader files come from the same version.

The release includes `SHA256SUMS`. From the download folder, verify the installer
with `sha256sum --check SHA256SUMS`.

## Use

- **Places to explore** shows all 16 destinations, including six deep zooms.
  Choose a thumbnail or use the arrows to set the starting place. Playback advances
  through the tour independently of your saved selection.
- Pause or drag the preview progress bar to settle at a particular view. **Repeat
  this place** loops it. At 1.00×, a place takes 32 seconds and the complete tour
  takes 8 minutes 32 seconds. Speeds range from **0.01× to 2.00×**.
- **Studio controls** offers Cobalt & gold and the original 12 colour palettes.
  **Cycle colours** animates the palette during the zoom. Existing preferences carry
  over. **Defaults** restores the Studio and desktop defaults, and **Cancel**
  closes the window without saving your edits.
- **Save image** renders a PNG of the current view at the selected quality and
  preview aspect ratio, at least 1,920 pixels wide. **Copy view details** copies
  the place name, zoom, approximate centre, palette, and position.
- **Start fullscreen** continues from the preview position on every connected
  monitor. Press a key, click, scroll, or move the pointer to return. The pointer
  grace period starts when all displays show their first frame.
- **Save preferences** keeps your choices. To enable the idle watcher, turn on
  **Start when idle**, choose a delay, and save. It keeps running after you close
  the settings window. Disable the switch and save to stop automatic mode.
- **Start automatically when I sign in** is a separate opt-in setting. Saving
  creates a per-user login entry. Closing the window while automatic mode is off
  ends the application.
- Use the application-menu **Stop Mandelbrot** action or `mandelbot --quit` to
  stop both the window and background watcher for the current session.

Mandelbrot displays visuals before Cinnamon's own screensaver takes over. It
does **not** replace the password lock screen or render behind its password
prompt. For a visible idle period, choose a Mandelbrot delay shorter than the
desktop's own blanking/locking delay. The app never changes those settings or
inhibits desktop locking/suspend. Existing session idle inhibitors, such as those
used by presentations, suppress automatic display. Unknown desktop state also
stops the visual. Automatic activation requires an X11 Cinnamon session.

## Graphics and image quality

An accelerated **OpenGL 4.0 or newer** graphics driver is required. The settings
window identifies the actual renderer. Software rasterisers produce a clear
error instead of silently rendering on the CPU. No CUDA or ROCm installation
is needed. The included C renderer is retained as a mathematical test reference;
it does not render the application's preview or fullscreen image.

The GPU uses double-precision coordinates and orbit arithmetic, four spatial
samples per pixel in Ultra, smooth cyclic palette interpolation, linear-light
sample averaging, a larger escape radius for stable colouring, and subtle
stationary dithering. HiDPI is supported. The six deep places use fixed-point
reference orbits to preserve per-pixel offsets below double-precision centre
spacing. The Googol spiral starts at 10¹⁰⁰× magnification.

The renderer times GPU strips and adjusts its work per frame. During rapid
motion it can present a smaller, more recent image, and nearby views follow
the camera with linear-light filtering. Automatic place changes dissolve between
complete images. Pause to let the current view finish at native resolution and
the selected quality. The presentation target is 30 fps.

The tour data and deep-zoom approach are adapted from the MIT-licensed
[Mandelbrot for Windows v0.2.0](https://github.com/DJW1080/Mandelbrot-Windows/releases/tag/v0.2.0).

Research, verification methods and performance evidence are recorded in
`docs/GPU-RESEARCH.md` and `docs/VERIFICATION.md`.

## Run from source

The compiler is needed only for source builds. On Mint 22.x the required packages
are GCC, make, Python 3, PyGObject, Pycairo, GTK 3 introspection, OpenGL, X11, and XScreenSaver:

```sh
sudo apt install gcc make python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 libgl1 libx11-6 libxss1
make
./bin/mandelbot
```

```sh
./bin/mandelbot --fullscreen
./bin/mandelbot --watch
./bin/mandelbot --quit
```

`--watch` starts only if saved preferences enable automatic activation. If you
enable login startup while running from source, keep the project at the same
path, or save the startup preference again after moving/installing it.

## Verify and build the installer

```sh
make test
python3 scripts/verify_gpu.py
python3 scripts/smoke_gui.py
dbus-run-session --config-file scripts/private-bus.conf -- python3 scripts/smoke_private_bus.py
make package
python3 scripts/verify_package.py dist/mandelbrot_0.2.0_amd64.deb --gui
```

The GPU check uses strips to render its 4K reference. Pass `--full-frame-benchmark`
to `scripts/verify_gpu.py` to also run the unscissored Ultra 4K stress test. That
stress test can reset the graphics context on some drivers.

The GUI check opens windows briefly, uses a temporary settings directory, and
checks a shortened idle interval. If password locking is already disabled, it
also briefly activates/deactivates Cinnamon's visual screensaver to check the
handoff. It never enables/disables password locking. Results and captures go to
`build/evidence/`. Do not run this interactive check while another person is
using the desktop.

`make package` builds an architecture-specific Debian package without installing
it. The package contains only allowlisted new application files. See
`docs/VERIFICATION.md` for the checks actually performed and their limitations.

## Settings, logs, and removal

- Preferences: `~/.config/mandelbot/settings.json`
- Optional login entry: `~/.config/autostart/mandelbot.desktop`
- Rotating log: `~/.local/state/mandelbot/application.log`

The corresponding XDG directory overrides are respected. Invalid settings are
reported and preserved. To reset preferences, first stop Mandelbrot and move the
settings file aside. To remove it, disable login startup and save, quit Mandelbrot,
then run `sudo apt remove mandelbot`. Personal settings are retained by apt.

`PROJECT-VISION.md` is the project's source of truth. Development work and errors
are recorded locally in `LOG-BOOK.md`; the published verification summary is in
`docs/VERIFICATION.md`. The Linux application uses the MIT licence in `LICENSE`.
The original Windows reference materials and local workstation logs are excluded
from this repository and its release assets.
