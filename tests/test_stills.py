"""Still images preserve framing and can replace an existing file safely."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from mandelbot.stills import GdkPixbuf, _pixbuf, _write_png, export_dimensions


class StillTests(unittest.TestCase):
    def test_export_dimensions_preserve_preview_ratio(self):
        self.assertEqual(export_dimensions(800, 600), (1920, 1440))
        self.assertEqual(export_dimensions(2560, 1440), (2560, 1440))
        self.assertEqual(export_dimensions(600, 800), (1920, 2560))
        with self.assertRaises(ValueError):
            export_dimensions(0, 600)

    def test_png_has_top_down_rgba_rows(self):
        red = bytes((255, 0, 0, 255))
        blue = bytes((0, 0, 255, 255))
        with TemporaryDirectory() as folder:
            destination = Path(folder) / "export.png"
            _write_png(_pixbuf(blue + red, 1, 2), destination)
            image = GdkPixbuf.Pixbuf.new_from_file(str(destination))
            self.assertEqual((image.get_width(), image.get_height()), (1, 2))
            top_down = image.get_pixels()
            self.assertEqual(top_down[:4], red)
            start = image.get_rowstride()
            self.assertEqual(top_down[start:start + 4], blue)

    def test_failed_encoding_keeps_existing_file(self):
        with TemporaryDirectory() as folder:
            destination = Path(folder) / "export.png"
            destination.write_bytes(b"original")
            broken = Mock()
            broken.savev.side_effect = OSError("Could not encode PNG")
            with self.assertRaises(OSError):
                _write_png(broken, destination)
            self.assertEqual(destination.read_bytes(), b"original")
            self.assertEqual(list(destination.parent.iterdir()), [destination])
