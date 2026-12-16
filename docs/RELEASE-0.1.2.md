## Mandelbrot 0.1.2

- Failed preference saves preserve the previous settings, login entry, and idle watcher.
- Cinnamon desktop checks run asynchronously. The settings window stays accessible if the idle watcher cannot start.
- A failed `mandelbot --fullscreen` command returns a nonzero exit status, including when forwarded to a running instance.
- GPU verification uses strips for the 4K reference. The unscissored 4K stress benchmark is opt-in.
- The private D-Bus smoke test works from a clean checkout, and the CPU reference handles very large finite coordinates correctly.

### Install or upgrade

Download `mandelbrot_0.1.2_amd64.deb` and `SHA256SUMS` into the same directory.
If Mandelbrot is running, stop it with `mandelbot --quit` before installing.

```sh
sha256sum --check SHA256SUMS
sudo apt install ./mandelbrot_0.1.2_amd64.deb
```

Open **Mandelbrot** from the application menu. This installer is for Linux Mint
Cinnamon on X11 with an amd64 processor and hardware OpenGL 4.0 or newer.
