# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise mpv.conf styling without loading a player profile."""
from dataclasses import replace
from pathlib import Path
import sys
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from theme_samples import samples
from appearance import Appearance, contrast
from config_view import build_config_view


class ConfigViewTests(unittest.TestCase):
    def setUp(self):
        root = self.root = tk.Tk()
        self.addCleanup(root.destroy)
        root.overrideredirect(True)
        root.geometry("460x230+6000+6000")
        self.app = Appearance(root, "sample-0", samples(2))
        self.addCleanup(self.app.close)
        self.text = build_config_view(SimpleNamespace(appearance=self.app), root)
        self.gutter = root.grid_slaves(row=0, column=0)[0]

    def test_edit_selection_and_undo(self):
        text = self.text
        original = '  # disabled=value\ninvalid\nname="a=b#c"\n'
        text.insert("1.0", original)
        text.edit_reset()
        text.edit_modified(False)
        self.root.update()
        self.assertFalse(text.edit_modified())
        self.assertEqual(text.get(*text.tag_ranges("comment")), "  # disabled=value")
        self.assertEqual(text.get(*text.tag_ranges("option")), "name")
        text.tag_add("sel", "3.0", "3.4")
        self.assertEqual(text.tag_names("3.1")[-1], "sel")
        text.insert("3.0", "#")
        self.root.update()
        self.assertTrue(text.edit_modified())
        self.assertNotIn("option", text.tag_names("3.1"))
        text.edit_undo()
        self.root.update()
        self.assertEqual(text.get("1.0", "end-1c"), original)
        self.assertIn("option", text.tag_names("3.1"))

    def test_large_paste_and_scroll(self):
        text = self.text
        text.insert("1.0", "contrast=3\n" * 9999 + "contrast=5")
        self.root.update()
        text.yview_moveto(1)
        self.root.update()
        self.assertNotIn("option", text.tag_names("1.0"))
        self.assertIn("option", text.tag_names("10000.0"))
        numbers = [self.gutter.itemcget(item, "text") for item in self.gutter.find_all()
                   if self.gutter.type(item) == "text"]
        self.assertEqual(numbers[0], text.index("@0,0").split(".")[0])
        self.assertEqual(numbers[-1], "10000")
        self.assertEqual(len(numbers) * 2, len(text.tag_ranges("option")))

    def test_live_palette_and_scaling(self):
        self.text.insert("1.0", "contrast=3")
        self.root.update()
        width = self.gutter.winfo_reqwidth()
        system = self.app.resources
        for theme_id in self.app.themes:
            self.app.theme_id = theme_id
            with patch("appearance.read_resources", return_value=replace(system, high_contrast=False)):
                self.app.refresh()
                self.app.refresh_windows(self.root)
            for tag in ("option", "comment"):
                ink = self.text.tag_cget(tag, "foreground")
                self.assertIn(ink, self.app.theme.swatches)
                self.assertGreaterEqual(contrast(ink, self.app.colors.input), 4.5)
        with patch("appearance.read_resources", return_value=replace(system, high_contrast=True,
                                                                      scale=system.scale * 2)):
            self.app.refresh()
            self.app.refresh_windows(self.root)
            self.root.update()
        self.assertGreater(self.gutter.winfo_reqwidth(), width)
        for tag in ("option", "comment"):
            self.assertEqual(self.text.tag_cget(tag, "foreground"), self.app.colors.input_text)
