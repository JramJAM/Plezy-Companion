# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise native GTK module signals against isolated profiles and synthetic playback."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from auto_shaders import CHOICES
from live import Playback
from presets import PRESETS, Store, json_bytes


@unittest.skipUnless(sys.platform.startswith("linux") and os.environ.get("GDK_BACKEND") == "wayland",
                     "Run with the native Wayland GTK backend")
class WaylandModules(unittest.TestCase):
    def setUp(self):
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk
        from wayland_editor import WaylandEditor

        self.context = GLib.MainContext.default()
        callbacks = patch.object(sys, "excepthook")
        errors = callbacks.start()
        self.addCleanup(callbacks.stop)
        self.addCleanup(errors.assert_not_called)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        prefs = self.folder / "prefs.json"
        prefs.write_bytes(json_bytes({PRESETS: [{"name": "Sample", "text": "deband=yes"}]}))
        self.store = Store(prefs, self.folder / "journal.json", set)
        with patch.object(WaylandEditor, "start_playback"):
            self.editor = WaylandEditor(Gtk.Window(), self.store, None, None, fixture=True)
        self.addCleanup(self.editor.close)
        self.editor.poll_live = Mock()
        self.editor.error_dialog = Mock()
        self.assertIn("Wayland", self.editor.window.get_display().__gtype__.name)

    def wait(self, ready):
        limit = time.monotonic() + 4
        while not ready() and time.monotonic() < limit:
            self.context.iteration(False)
            time.sleep(.005)
        self.assertTrue(ready())

    def test_video_override_and_changed_playback(self):
        e = self.editor
        e.stack.set_visible_child_name("Subtitle Control")
        self.assertFalse(e.subtitle_save.get_sensitive())
        movie = Playback("a" * 64, "first")
        e.pids = {42}
        self.store.disk["active"] = e.document["active"] = e.player.line
        e.playing_video = movie
        e.refresh()
        e.dialogue.positions["center"].clicked()
        e.dialogue.size.set_value(135)
        e.refresh()
        self.assertEqual(e.subtitle_controls(), {"position": "center", "size": 135})
        with patch.object(e.player, "current_playback", return_value=Playback("b" * 64, "next")):
            e.subtitle_save.clicked()
            self.wait(lambda: not e.checks)
        self.assertIn("Playback changed", e.error)
        self.assertEqual(self.store.video_subtitles, {})
        with patch.object(e.player, "current_playback", return_value=movie):
            e.subtitle_save.clicked()
            self.wait(lambda: not e.checks)
        self.assertEqual(self.store.video_subtitles[movie.key]["size"], 135)
        e.global_override.clicked()
        e.dialogue.positions["top"].clicked()
        e.subtitle_save.clicked()
        self.assertEqual(self.store.global_subtitles["settings"]["position"], "top")
        e.toggle_global_subtitles()
        self.assertEqual(e.subtitle_controls()["position"], "center")

    def test_library_preserves_edits_and_independent_assignments(self):
        self.store.remember_titles({"first": "Garden Club", "second": "Northern Skies"})
        e = self.editor
        e.stack.set_visible_child_name("Per-Show Settings")
        view = e.show_library
        view.search.set_text("GARDEN")
        self.assertEqual(view.key, "first")
        view.dialogue.positions["top"].clicked()
        view.dialogue.size.set_value(125)
        view.preset.set_active(0)
        e.playing_show = ("second", "Northern Skies")
        e.refresh()
        view.preset_save.clicked()
        view.subtitle_save.clicked()
        self.assertEqual(self.store.show_row("first", e.document["presets"]), 0)
        self.assertEqual(self.store.subtitles, {"first": {"position": "top", "size": 125}})
        view.preset_clear.clicked()
        self.assertIsNone(self.store.show_row("first", e.document["presets"]))
        self.assertIn("first", self.store.subtitles)
        view.search.set_text("missing")
        self.assertIsNone(view.key)
        self.assertFalse(view.subtitle_save.get_sensitive())

    def test_shader_toggle_validates_all_limits_and_recovers(self):
        e = self.editor
        e.stack.set_visible_child_name("Auto Shaders")
        view = e.shader_view
        view.pickers["low"].set_active(CHOICES.index("NVScaler"))
        view.cutoffs[0].set_text("25")
        e.toggle_auto_shaders()
        e.error_dialog.assert_called_once()
        self.assertFalse(view.toggle.get_active())
        self.assertEqual(self.store.auto_shaders["lower"], 10)
        view.cutoffs[0].set_text("8.5")
        view.toggle.clicked()
        self.assertTrue(self.store.auto_shaders["enabled"])
        self.assertEqual(self.store.auto_shaders["lower"], 8.5)
        self.assertEqual(self.store.auto_shaders["low"], "NVScaler")
        view.cutoffs[1].set_text("invalid")
        e.toggle_auto_shaders()
        self.assertFalse(self.store.auto_shaders["enabled"])

    def test_watcher_tracks_player_only_when_started_automatically(self):
        from gi.repository import Gtk

        self.editor.stack.set_visible_child_name("Screenshot Sorter")
        view = self.editor.organizer
        with patch("wayland_organizer.Gtk.FileChooserNative") as chooser:
            dialog = chooser.new.return_value
            dialog.run.side_effect = lambda: (Gtk.ResponseType.ACCEPT if self.editor.dialog_active()
                                              else Gtk.ResponseType.CANCEL)
            dialog.get_filename.return_value = str(self.folder)
            view.browse_button.clicked()
            dialog.destroy.assert_called_once()
        self.assertEqual(view.destination.get_text(), str(self.folder))
        self.assertIsNone(self.editor.native_dialog)
        view.startup.clicked()
        self.assertTrue(self.store.launch_options["start_screenshot_watching"])
        self.assertIsNone(view.watch)
        with patch("organizer.Watcher.scan", return_value="Test scan") as scan:
            view.player_started()
            self.wait(lambda: scan.called)
            self.assertEqual(self.store.organizer["destination"], str(self.folder.resolve()))
            self.assertFalse(view.destination.get_sensitive())
            view.player_closed()
            self.assertIsNone(view.watch)
            view.toggle.clicked()
            view.player_closed()
            self.assertIsNotNone(view.watch)
            view.toggle.clicked()
            self.assertIsNone(view.watch)
            self.assertTrue(view.destination.get_sensitive())
