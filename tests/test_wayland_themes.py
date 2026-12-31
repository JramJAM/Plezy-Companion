# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""GTK profile and theme checks for a compositor session, without touching desktop settings."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from presets import Store
from theme_library import SYSTEM
from theme_samples import samples


@unittest.skipUnless(sys.platform.startswith("linux") and os.environ.get("GDK_BACKEND") == "wayland",
                     "Run with the native Wayland GTK backend")
class WaylandThemes(unittest.TestCase):
    def setUp(self):
        from wayland_themes import Gtk, ThemesMixin
        from gi.repository import GObject

        class Desktop(GObject.Object):
            __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST | GObject.SignalFlags.DETAILED,
                                       None, (str,))}
            scheme = "prefer-light"

            def get_string(self, key):
                return self.scheme

            def get_boolean(self, key):
                return False

        self.desktop = Desktop()
        preference = patch("wayland_themes._preference", return_value=self.desktop)
        preference.start()
        self.addCleanup(preference.stop)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("GTK_THEME", None)

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.installed = self.root / "JAM Themes.json"
        bundle = patch("theme_library.BUNDLE", self.installed)
        bundle.start()
        self.addCleanup(bundle.stop)
        prefs = self.root / "prefs.json"
        prefs.write_text("{}")
        editor = self.editor = ThemesMixin()
        editor.store = Store(prefs, self.root / "journal.json", set)
        editor.window = Gtk.Window()
        self.addCleanup(editor.window.destroy)
        editor.error_dialog = self.fail
        editor.confirm = lambda _: True
        editor.init_themes()
        self.addCleanup(editor.close_themes)

    def test_live_system_mode_and_app_override(self):
        editor = self.editor
        self.desktop.scheme = "prefer-dark"
        self.desktop.emit("changed::color-scheme", "color-scheme")
        self.assertTrue(editor._dark)
        self.desktop.scheme = "prefer-light"
        self.desktop.emit("changed::color-scheme", "color-scheme")
        self.assertFalse(editor._dark)
        editor.mode_button.clicked()
        self.assertTrue(editor._dark)
        self.assertEqual(editor.store.appearance_choice, "manual-dark")
        editor.mode_button.clicked()
        self.assertEqual(editor.store.appearance_choice, SYSTEM)
        self.assertFalse(editor._dark)

    def test_preview_export_apply_switch_remove(self):
        editor = self.editor
        dark, light = samples(2)
        dark["pairedThemeId"], light["pairedThemeId"] = light["id"], dark["id"]
        self.installed.write_text(json.dumps({"themes": [dark]}))
        original = self.installed.read_bytes()
        incoming = self.root / "personal.json"
        incoming.write_text(json.dumps(light))
        editor.open_themes()
        picker = editor._picker
        with patch.object(picker, "_files", return_value=[str(incoming)]):
            picker._add()
        picker.choices.set_active(1)
        picker._variant()
        self.assertEqual(editor.store.appearance_choice, SYSTEM)
        self.assertEqual(picker.theme.id, light["id"])
        output = self.root / "export.json"
        with patch.object(picker, "_files", return_value=[str(output)]):
            picker._export(None, "pair")
        self.assertEqual(len(json.loads(output.read_bytes())["themes"]), 2)
        picker._apply()
        self.assertEqual(editor.store.appearance_choice, "theme:sample-1")
        editor.mode_button.clicked()
        self.assertEqual(editor.store.appearance_choice, "theme:sample-0")
        picker._apply()
        picker._remove()
        self.assertEqual(editor.store.appearance_choice, SYSTEM)
        self.assertEqual(self.installed.read_bytes(), original)
        self.assertEqual(len(editor.store.palette.themes), 1)
        picker.choices.set_active(1)
        picker._remove()
        self.assertEqual(len(editor.store.palette.themes), 0)
        self.assertFalse(picker.remove.get_sensitive())

    def test_missing_file_and_contrast_recovery(self):
        editor = self.editor
        editor.store.set_theme("theme:sample-0")
        self.installed.write_text("{")
        editor.open_themes()
        self.assertIsNone(editor._active)
        self.assertIn("Cannot read", editor._picker.feedback.get_text())
        self.assertEqual(editor.store.appearance_choice, "theme:sample-0")
        editor._picker.destroy()
        self.installed.write_text(json.dumps({"themes": samples(1)}))
        editor.open_themes()
        self.assertTrue(editor._active.dark)
        with patch.dict(os.environ, GTK_THEME="HighContrast"):
            editor._apply_theme()
            self.assertTrue(editor._high)
            self.assertFalse(editor._picker.sample.get_children())
            self.assertEqual(editor.store.appearance_choice, "theme:sample-0")
        editor._apply_theme()
        self.assertTrue(editor._dark)
        self.assertTrue(editor._picker.sample.get_children())
        editor.mode_button.clicked()
        self.assertFalse(editor._dark)
        editor._picker.choices.set_active(0)
        editor._picker._apply()
        self.assertEqual(editor.store.appearance_choice, SYSTEM)
