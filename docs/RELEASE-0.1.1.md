## Mandelbrot 0.1.1

The screensaver now appears as **Mandelbrot** in the application menu, window
titles and version output. Existing preferences, login startup settings and the
`mandelbot` command carry over from 0.1.0.

### Install or upgrade

Download `mandelbrot_0.1.1_amd64.deb` and `SHA256SUMS` into the same directory.
If Mandelbot is already installed and running, stop it with `mandelbot --quit`.

```sh
sha256sum --check SHA256SUMS
sudo apt install ./mandelbrot_0.1.1_amd64.deb
```

Open **Mandelbrot** from the application menu. This release is for Linux Mint
Cinnamon on X11 with an amd64 processor and hardware OpenGL 4.0 or newer.
