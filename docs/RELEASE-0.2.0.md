## Mandelbrot 0.2.0 for Linux Mint

- Explore 16 places through a native GTK thumbnail guide. Six deep destinations
  include the Googol Spiral, which starts at 10¹⁰⁰× magnification.
- Pause or scrub through a zoom, repeat a place, and optionally cycle colours.
  The new Cobalt & gold palette joins the original 12 palettes.
- Export a PNG at the selected quality and preview aspect ratio, at least 1,920
  pixels wide, or copy the current view details to the clipboard.
- Continue from the preview position in fullscreen. The renderer adapts its GPU
  work during playback and refines to native resolution when paused.

### Install or upgrade

Download `mandelbrot_0.2.0_amd64.deb` and `SHA256SUMS` into the same directory.
If Mandelbrot is running, stop it with `mandelbot --quit` before installing.

```sh
sha256sum --check SHA256SUMS
sudo apt install ./mandelbrot_0.2.0_amd64.deb
```

Open Mandelbrot from the application menu. The installer targets Linux Mint
Cinnamon on X11 with an amd64 processor and hardware OpenGL 4.0 or newer.
Existing saved preferences carry over.
