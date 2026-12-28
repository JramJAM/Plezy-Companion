# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise both live caption samples using an isolated editor and no player."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from editor import Editor
from presets import Store


class CompactSubtitlesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        prefs = Path(folder.name) / "prefs.json"
        prefs.write_text("{}")
        self.store = Store(prefs, prefs.with_name("changes.json"), set)
        self.store.remember_titles({"garden": "Garden Club", "rain": "After the Rain"})
        self.store.save_subtitles("garden", {"position": "bottom", "size": 115})
        self.root = tk.Tk()
        self.root.withdraw()
        self.editor = Editor(self.root, self.store, None, fixture=True)
        self.addCleanup(self.editor.pool.shutdown)
        self.addCleanup(self.editor.close)
        self.root.update()
        self.root.after_cancel(self.editor.tick_job)
        self.editor.tick_job = None
        self.editor.playing_show = ("garden", "Garden Club")
        self.root.geometry("1024x700")
        self.root.deiconify()

    def check_sample(self, sample, position, size):
        canvas = sample.canvas
        self.assertTrue(canvas.winfo_ismapped())
        self.assertTrue(canvas.find_withtag("scene"))
        original = self.store.journal.read_bytes()
        bounds = []
        for index in (2, 1, 0):
            position(index)
            self.root.update()
            bounds.append(canvas.bbox("caption"))
        self.assertLess(bounds[0][3], bounds[1][1])
        self.assertLess(bounds[1][3], bounds[2][1])
        for value in (50, 250):
            size.set(value)
            self.root.update()
            left, top, right, bottom = canvas.bbox("caption")
            self.assertGreaterEqual(min(left, top), 0)
            self.assertLessEqual(right, canvas.winfo_width())
            self.assertLessEqual(bottom, canvas.winfo_height())
            self.assertEqual(bottom - top > bounds[2][3] - bounds[2][1], value > 115)
        self.assertEqual(self.store.journal.read_bytes(), original)

    def test_position_and_scale_preview_leave_saved_setting_alone(self):
        editor = self.editor
        editor.pids = {42}
        self.store.disk["active"] = editor.document["active"] = editor.player.line
        editor.open_page("Subtitle Control")
        editor.refresh_subtitles()
        self.root.update()
        self.check_sample(editor.subtitle_preview, lambda i: editor.subtitle_position.buttons[i].invoke(),
                          editor.subtitle_size)
        self.assertIn("115%", editor.subtitle_saved["text"])
        editor.subtitle_size.set(100)
        editor.pids.clear()
        editor.refresh_subtitles()
        self.root.update()
        track, = editor.subtitle_size.winfo_children()
        self.assertEqual(track.itemcget("thumb", "fill"), editor.colors.panel_disabled)

    def test_wrapped_series_title_keeps_the_full_inspector_reachable(self):
        self.store.remember_titles({"third": "The return of the last winter garden " * 6})
        self.editor.open_page("Per-Show Settings")
        self.root.update()
        view = self.editor.show_library
        view.tree.selection_set("third")
        self.root.update()
        body = self.editor.viewport.body
        self.assertGreaterEqual(body.winfo_height(), body.winfo_reqheight())
        self.assertGreaterEqual(view.preview.canvas.winfo_height(), view.preview.canvas.winfo_reqheight())

    def test_show_sample_and_playback_marker_preserve_the_selected_draft(self):
        self.editor.open_page("Per-Show Settings")
        self.root.update()
        view = self.editor.show_library
        self.assertEqual(view.count.get(), "2 shows")
        self.assertEqual(view.tree.get_children(), ("garden", "rain"))
        self.assertEqual(view.current["text"], "Current show")
        self.check_sample(view.preview, view.position.current, view.size)
        self.editor.playing_show = ("rain", "After the Rain")
        view.refresh()
        self.root.update()
        self.assertEqual(view.tree.get_children(), ("rain", "garden"))
        self.assertEqual(view.tree.selection(), ("garden",))
        self.assertEqual(view.current["text"], "")
        self.assertEqual(view.size.get(), 250)
        self.assertTrue(view.tree.tag_has("current", "rain"))
        self.assertFalse(view.tree.tag_has("current", "garden"))
