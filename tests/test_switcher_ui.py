# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check both switcher layouts and keyboard capture using isolated preferences."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from theme_samples import samples
from desktop import KeyboardShortcut, MOD_CONTROL, MOD_SHIFT, WINDOWS
from editor import Editor
from presets import Store
from theme_library import load_themes


class SwitcherTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        prefs = Path(folder.name) / "prefs.json"
        prefs.write_text("{}")
        store = Store(prefs, prefs.with_name("changes.json"), set)
        self.root = tk.Tk()
        self.editor = Editor(self.root, store, None, fixture=True)
        self.addCleanup(self.editor.pool.shutdown)
        self.addCleanup(self.editor.close)
        self.root.update()
        self.editor.open_switcher()
        self.switcher = self.editor.switcher
        self.root.update()

    def test_six_favorites_keep_active_marker_and_target_in_compact_mode(self):
        sw = self.switcher
        slots = {i: f"Preset {i}" for i in range(1, 7)}
        sw.update(slots, 6, "Preset 6", "Plezy is closed", False, True, {2})
        sw.update_comparison(tuple(slots.values()), {"A": 0, "B": 5}, "A", None, False)
        self.assertEqual(sw.buttons[1][1]["text"], "Ctrl+Shift+F1")
        self.assertFalse(sw.buttons[2][1].winfo_manager())
        self.assertEqual(sw.compare_button["text"], "Switch to A")
        sw.collapse.invoke()
        self.assertTrue(self.editor.store.compact_mode)
        self.assertEqual(sw.compact_compare["text"], "Switch to A")
        for i, button in sw.compact_buttons.items():
            position = button.grid_info()
            self.assertEqual((position["row"], position["column"]), divmod(i - 1, 2))
            self.assertEqual(button["text"], sw.buttons[i][0]["text"])
            self.assertEqual(button["text"].startswith("✓"), i == 6)
        sw.expand.invoke()
        self.assertFalse(self.editor.store.compact_mode)

    def test_keycaps_restart_recording_and_retheme(self):
        sw = self.switcher
        sw.open_key_recorder()
        recorder = sw.key_recorder
        try:
            key = KeyboardShortcut(ord("B") if WINDOWS else "B", MOD_CONTROL | MOD_SHIFT)
            recorder.capture(key)
            self.editor.appearance.themes = load_themes(samples(1))
            with patch("appearance.desktop_style.animations_enabled", return_value=False):
                self.editor.select_theme("sample-0")
            self.root.update()
            caps = recorder.keys.winfo_children()
            self.assertEqual("".join(cap["text"] for cap in caps), key.label)
            self.assertEqual(caps[0]["bg"], self.editor.colors.input)
            self.assertTrue(recorder.save.instate(["!disabled"]))
            caps[0].event_generate("<Button-1>")
            self.assertTrue(recorder.listening)
            self.assertIsNone(recorder.candidate)
            self.assertTrue(recorder.save.instate(["disabled"]))
        finally:
            sw.finish_key_recorder(False)
