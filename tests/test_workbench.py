# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""End-to-end Workbench behavior with a disposable editor profile."""
import json
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from editor import Editor, LAUNCH_OPTIONS
from presets import Store
from test_auto_shaders import ShaderPipe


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
        self.assertNotIn("Second", editor.playback_status)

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
            for control in (editor.connection, editor.reload_button, editor.live_button):
                self.assertTrue(control.winfo_ismapped())
            self.assertIs(editor.viewport.body.pack_slaves()[-1], editor.pages[name].master)
            self.assertEqual(editor.tab_marks[name]["bg"], editor.colors.sidebar_focus)
        self.assertTrue(editor.dirty())
        reopened = Store(self.prefs, self.journal, set)
        self.assertEqual(reopened.launch_options, dict.fromkeys(LAUNCH_OPTIONS, True))

    def test_compact_toolbar_order_minimum_and_commands(self):
        e = self.editor
        self.assertEqual(self.root.minsize(), (550, 320))
        self.root.geometry("550x320")
        self.root.update()
        self.assertEqual(self.root.winfo_height(), 320)
        self.assertIs(e.connection.master, e.launch_button.master)
        self.assertEqual(e.connection["bg"], e.launch_button.master["bg"])
        self.assertEqual(e.connection["fg"], e.colors.sidebar_text)
        self.assertEqual(str(e.connection["font"]), str(e.appearance.typeface()))
        actions = (e.reload_button, e.live_button, e.theme_button, e.mode_button)
        for left, right in zip(actions, actions[1:]):
            self.assertIs(left.master, right.master)
            self.assertLessEqual(left.winfo_x() + left.winfo_width(), right.winfo_x())
            self.assertIs(left.tk_focusNext(), right)
        e.live_button.invoke()
        self.assertTrue(e.player.enabled(e.document["active"]))
        self.assertEqual(e.live_button["text"], "Disable live switching")
        e.live_button.invoke()
        self.assertFalse(e.player.enabled(e.document["active"]))
        e.error = "Fixture error"
        e.reload_button.invoke()
        self.assertFalse(e.error)
        self.assertIn("Plezy is closed", e.connection["text"])

    def test_playback_confirmation_survives_pending_selection(self):
        e = self.editor
        self.root.after_cancel(e.tick_job)
        e.tick_job = None
        e.live_task.result(timeout=3)
        e.pids = {42}
        e.document["active"] = e.store.disk["active"] = e.player.decorate("contrast=5", True)
        result = (("live", ()), None, ("series", "Sample series"), True, "video")
        e.open_switcher()
        with patch.object(e.player, "poll", return_value=result):
            e.poll_live()
            e.live_task.result(timeout=3)
            e.poll_live()
            e.update_status()
            self.assertEqual(e.connection["text"], "Sample series · First")
            self.assertEqual(e.switcher.status["text"], "Sample series")
            e.use_saved_preset(1, automatic=True)
            e.live_task.result(timeout=3)
            e.poll_live()
            e.update_status()
            self.assertNotIn("Second", e.playback_status)
            self.assertIn("First", e.connection["text"])
            self.assertIn("Applying", e.connection["text"])
            e.live_task.result(timeout=3)
            e.poll_live()
            e.update_status()
            self.assertIn("Second", e.connection["text"])
            self.assertNotIn("First", e.connection["text"])

    def test_toolbar_and_switchers_track_confirmed_shader_across_polls(self):
        e = self.editor
        self.root.after_cancel(e.tick_job)
        e.tick_job = None
        e.live_task.result(timeout=3)
        e.pids = {42}
        e.document["active"] = e.store.disk["active"] = e.player.decorate("contrast=5", True)
        e.store.save_auto_shaders({"enabled": True, "middle": "NVScaler", "high": "ArtCNN C4F16"})
        pipe = ShaderPipe()
        pipe.props["media-title"] = "Episode one"
        e.player.pipe = pipe
        e.open_switcher()
        sw = e.switcher

        def check(title, shader=""):
            self.assertEqual(e.connection["text"], " · ".join(filter(None, (title, "First", shader))))
            for label in (sw.status, sw.compact_status):
                self.assertEqual(label["text"], shader)
                self.assertEqual(bool(label.winfo_manager()), bool(shader))

        def refresh(title, shader=""):
            e.poll_live()
            e.live_task.result(timeout=3)
            e.update_status()
            check(title, shader)

        with patch("auto_shaders.shader_paths", side_effect=lambda pid, name: [name + ".glsl"]):
            e.poll_live()
            e.live_task.result(timeout=3)
            refresh("Episode one")
            refresh("Episode one", "NVScaler")
            e.playing_show = ("series", "Sample series")
            e.update_status()
            self.assertEqual(e.connection["text"], "Sample series · First · NVScaler")
            self.assertEqual(sw.status["text"], "Sample series  ·  NVScaler")
            sw.set_compact(True)
            # Each refresh consumes the previous poll and starts the next one.
            pipe.props.update({"playlist/0/id": 2, "media-title": "Episode two", "file-size": 30000000})
            refresh("Episode one", "NVScaler")
            refresh("Episode two")
            refresh("Episode two", "ArtCNN C4F16")
            e.error = "Playback error"
            e.update_status()
            self.assertIn(e.error, e.connection["text"])
            self.assertNotIn("ArtCNN", e.connection["text"])
            self.assertEqual(sw.compact_status["text"], e.error)
            e.error = ""
            pipe.props["glsl-shaders"] = ["manual.glsl"]
            refresh("Episode two", "ArtCNN C4F16")
            refresh("Episode two")
            pipe.props.update({"playlist/0/id": 3, "media-title": "Episode three"})
            refresh("Episode two")
            refresh("Episode three")
            refresh("Episode three", "ArtCNN C4F16")
            e.store.save_auto_shaders({"enabled": False})
            e.update_status()
            check("Episode three")
            e.poll_live()
            e.live_task.result(timeout=3)
            refresh("Episode three")

    def test_single_line_status_stays_passive_and_updates(self):
        e = self.editor
        self.root.after_cancel(e.tick_job)
        e.tick_job = None
        e.pids = {42}
        e.document["active"] = e.store.disk["active"] = e.player.line
        e.playing_show = ("fixture", "Long episode name " * 8)
        e.live_status = ("partial", tuple(f"option-{i}" for i in range(15)))
        label = e.connection
        for size in ("1500x800", "550x320", "1200x710"):
            self.root.geometry(size)
            e.set_status("Ready")
            self.root.update()
            height = label.master.winfo_height()
            e.update_status()
            self.root.update()
            self.assertEqual(label.master.winfo_height(), height)
            self.assertTrue(label["text"].endswith("…"))
            self.assertNotIn("Selected for Plezy", e.playback_status)
            self.assertIn("option-14", e.playback_status)
            self.assertLessEqual(label.winfo_x() + label.winfo_width(), e.launch_button.winfo_x())
        self.assertFalse(label.tk.getboolean(label["takefocus"]))
        self.assertEqual(str(label["cursor"]), "")
        self.assertEqual(int(label["highlightthickness"]), 0)
        with patch("editor.messagebox.showinfo") as details:
            label.focus_force()
            self.root.update()
            for event in ("<Return>", "<space>", "<Button-1>"):
                self.assertFalse(label.bind(event))
                label.event_generate(event)
                self.root.update()
            details.assert_not_called()
        e.error = "First line\nSecond line"
        e.playing_show = None
        e.update_status()
        self.root.update()
        self.assertEqual(label["text"], "First line Second line")
        self.assertEqual(e.playback_status, e.error)
        self.assertEqual(label["bg"], e.colors.sidebar)
        self.assertEqual(label["fg"], e.colors.sidebar_text)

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
