# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""End-to-end Workbench behavior with a disposable editor profile."""
import json
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from editor import Editor, LAUNCH_OPTIONS
from presets import Store


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.prefs = Path(folder.name) / "preferences.json"
        self.journal = self.prefs.with_name("changes.json")
        self.prefs.write_text(json.dumps({
            "mpv_config_presets": [{"name": "First", "text": "contrast=5"},
                                   {"name": "Second", "text": "contrast=9"}],
            "mpv_config_text": "contrast=5",
        }))
        self.root = tk.Tk()
        self.editor = Editor(self.root, Store(self.prefs, self.journal, set), None, fixture=True)
        self.addCleanup(self.editor.pool.shutdown)
        self.addCleanup(self.editor.close)
        self.addCleanup(self.editor.show, "current")
        self.root.update()

    def test_editing_selection_does_not_activate_until_enter(self):
        editor = self.editor
        editor.navigation["Conf Control"].invoke()
        editor.show(0)
        editor.toggle_favorite()
        self.root.update()
        tree = editor.preset_tree
        self.assertEqual(tree.set("0", "star"), "★")
        tree.selection_set("1")
        self.root.update()
        self.assertEqual(editor.row, 1)
        self.assertEqual(editor.active_index(), 0)
        self.assertIn("●", tree.set("0", "name"))
        self.assertNotIn("●", tree.set("1", "name"))
        tree.focus_force()
        self.root.update()
        tree.event_generate("<Return>")
        self.root.update()
        self.assertEqual(editor.active_index(), 1)
        self.assertEqual(tree.selection(), ("1",))
        self.assertIn("Second", editor.active_label["text"])

    def test_toolbar_settings_persist_across_navigation_and_reload(self):
        editor = self.editor
        editor.open_page("Conf Control")
        editor.config.insert("end", "\n# draft")
        for index, key in enumerate(LAUNCH_OPTIONS):
            editor.startup_menu.invoke(index)
            self.assertTrue(editor.launch_vars[key].get())
        for name, tab in editor.navigation.items():
            tab.invoke()
            self.root.update()
            self.assertEqual(editor.page, name)
            self.assertEqual(editor.playback_bar.winfo_ismapped(), name != "Per-Show Settings")
            self.assertEqual(editor.tab_marks[name]["bg"], editor.colors.sidebar_focus)
        self.assertTrue(editor.dirty())
        reopened = Store(self.prefs, self.journal, set)
        self.assertEqual(reopened.launch_options, dict.fromkeys(LAUNCH_OPTIONS, True))

    def test_narrow_layout_keeps_draft_and_reverses_on_resize(self):
        editor = self.editor
        editor.open_page("Conf Control")
        editor.config.insert("end", "\n# draft")
        for width, stacked in ((740, True), (1500, False)):
            self.root.geometry(f"{width}x720")
            self.root.update()
            self.assertEqual(editor.stacked, stacked)
            self.assertEqual(editor.inspector.grid_info()["row"], 2 if stacked else 0)
            self.assertTrue(editor.text().endswith("# draft"))
