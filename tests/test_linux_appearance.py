# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""GTK reads are isolated from the user's settings. No desktop preference is changed."""
import os
from pathlib import Path
import sys
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from theme_samples import samples
from appearance import Appearance, Colors, contrast, desktop_style
from viewport import Viewport


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux desktop appearance")
class LinuxAppearanceTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)

    def test_tk_fallback_and_wheel(self):
        with patch.dict(sys.modules, {"gi": None}):
            app = Appearance(self.root)
        self.addCleanup(app.close)
        self.assertIsNone(app.source.gtk)
        self.assertFalse(desktop_style.animations_enabled(app.source))
        self.assertGreaterEqual(contrast(app.colors.bg, app.colors.text), 4.5)
        self.assertGreater(app.typeface().metrics("linespace"), 0)
        view = Viewport(self.root, app)
        self.root.geometry("350x260")
        frame = tk.Frame(view.body, width=1200, height=900)
        frame.pack()
        self.root.update()

        def scroll(delta, shift=False):
            modifier = "Shift-" if shift else ""
            if self.root.tk.call("tk", "windowingsystem") == "wayland":
                frame.event_generate(f"<{modifier}MouseWheel>", delta=delta)
            else:
                frame.event_generate(f"<{modifier}Button-{4 if delta > 0 else 5}>")

        scroll(-120)
        self.assertGreater(view.canvas.yview()[0], 0)
        scroll(120)
        self.assertEqual(view.canvas.yview()[0], 0)
        scroll(-120, shift=True)
        self.assertGreater(view.canvas.xview()[0], 0)

    def test_gtk_dpi_and_high_contrast(self):
        app = Appearance(self.root, items=samples(2))
        self.addCleanup(app.close)
        source = app.source
        if source.gtk is None:
            self.skipTest("GTK 3 introspection unavailable")
        self.assertTrue(app.resources.family)
        self.assertIn(app.resources.dark, (True, False))
        self.assertGreaterEqual(contrast(app.colors.bg, app.colors.text), 4.5)
        app.theme_id = next(iter(app.themes))
        source.dpi = 96
        lookup = source.style.lookup_color
        with patch.object(source, "gtk") as gtk, patch.object(source, "style") as style:
            style.get_screen.return_value.is_composited.return_value = True
            style.get_screen.return_value.get_root_window.return_value.get_scale_factor.return_value = 1
            settings = {
                "gtk-enable-animations": True,
                "gtk-font-name": "Sans 10",
                "gtk-xft-dpi": 120 * 1024,
                "gtk-theme-name": "test",
            }
            gtk.get_property.side_effect = settings.__getitem__
            style.lookup_color.side_effect = lookup
            with patch.dict(os.environ, GTK_THEME="HighContrast"):
                self.assertTrue(app.refresh())
                self.assertTrue(app.resources.high_contrast)
                self.assertFalse(desktop_style.animations_enabled(source))
                self.assertIsNone(app.theme)
                self.assertEqual(app.resources.scale, 125)
                self.assertEqual(app.typeface().cget("size"), -17)
                colors = Colors(app.resources)
                self.assertGreaterEqual(contrast(colors.selected, colors.select), 4.5)
            with patch.dict(os.environ, GTK_THEME="Adwaita"), patch.object(source, "accessibility", None):
                self.assertTrue(app.refresh())
                self.assertEqual(app.theme.id, app.theme_id)
                with patch.object(source, "interface", None):
                    self.assertTrue(desktop_style.animations_enabled(source))
                    settings["gtk-enable-animations"] = False
                    self.assertFalse(desktop_style.animations_enabled(source))
