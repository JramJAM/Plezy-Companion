# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Wayland routing and end-to-end GTK editor tests on synthetic data."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux launcher")
class DesktopSelection(unittest.TestCase):
    def test_session_and_overrides(self):
        from linux_start import use_wayland
        for env, expected in (
            ({"DISPLAY": ":1"}, False),
            ({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, True),
            ({"WAYLAND_SOCKET": "5"}, True),
            ({"XDG_SESSION_TYPE": "wayland"}, True),
            ({"XDG_SESSION_TYPE": "x11", "WAYLAND_DISPLAY": "stale", "DISPLAY": ":1"}, False),
            ({"JAM_PLEZY_UI": "tk", "WAYLAND_DISPLAY": "wayland-0"}, False),
            ({"JAM_PLEZY_UI": "wayland", "DISPLAY": ":1"}, True),
        ):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                self.assertEqual(use_wayland(), expected)

    def test_setup_and_desktop_actions_never_load_tk_on_wayland(self):
        import linux_start
        with (patch.dict(os.environ, {"JAM_PLEZY_UI": "wayland"}),
              patch.object(linux_start, "load_tk", side_effect=AssertionError),
              patch.object(linux_start, "install_tk", side_effect=AssertionError),
              patch.object(linux_start, "load_wayland") as gtk,
              patch.object(linux_start, "menu") as menu,
              patch("linux_desktop.send_shortcut") as command):
            linux_start.main(["--compare"])
            command.assert_called_once()
            linux_start.main(["--remove-menu"])
            gtk.assert_not_called()
            menu.assert_called_once_with(remove=True)
            linux_start.main(["--setup"])
            gtk.assert_called_once_with(setup_only=True)
            menu.assert_called_with()


@unittest.skipUnless(sys.platform.startswith("linux") and os.getenv("GDK_BACKEND") == "wayland",
                     "Requires a native GTK Wayland session")
class NativeEditor(unittest.TestCase):
    def setUp(self):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk
        from wayland_editor import WaylandEditor, Store

        self.assertEqual(Gdk.Display.get_default().__gtype__.name, "GdkWaylandDisplay")
        self.assertNotIn("DISPLAY", os.environ)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "prefs.json"
        self.path.write_text(json.dumps({"unrelated": 17, "mpv_config_presets": [
            {"name": "Demo", "text": "# Example\r\ndeband=yes"}]}))
        self.journal = Path(temp.name) / "journal.json"
        self.store = Store(self.path, self.journal, set)
        self.store.save_window([-370, 42, 1180, 740])
        self.errors = []
        hook = patch.object(sys, "excepthook", lambda _, error, tb: self.errors.append(error))
        hook.start()
        self.addCleanup(hook.stop)
        self.editor = WaylandEditor(Gtk.Window(), self.store, None, None, fixture=True)
        self.editor.error_dialog = self.errors.append
        self.addCleanup(self.finish)

    def finish(self):
        self.editor.leave_draft = lambda: True
        if not self.editor.closing:
            self.editor.close()
        self.editor.pool.shutdown(wait=True)
        self.assertFalse(self.errors)

    def test_launcher_works_without_tk_even_when_x11_is_advertised(self):
        # Start in a clean interpreter so results cannot depend on prior GTK
        # initialization or importing Tk for the separate X11 test suite.
        probe = """
import sys
sys.path.insert(0, sys.argv[1])
sys.modules['tkinter'] = None
import linux_start
from gi.repository import GLib
def close():
    from wayland_editor import Gtk, Gdk
    assert Gdk.Display.get_default().__gtype__.name == 'GdkWaylandDisplay'
    for window in Gtk.Window.list_toplevels():
        if window.get_title() == linux_start.NAME and window.get_mapped():
            window.close()
            return GLib.SOURCE_REMOVE
    return GLib.SOURCE_CONTINUE
GLib.timeout_add(100, close)
linux_start.main(['--fixture', sys.argv[2], sys.argv[3]])
"""
        prefs = self.path.with_name("isolated.json")
        journal = self.path.with_name("isolated-journal.json")
        prefs.write_text("{}")
        env = dict(os.environ, DISPLAY=":9876", XDG_SESSION_TYPE="wayland", GDK_BACKEND="x11",
                   GDK_PIXBUF_MODULE_FILE=os.devnull)
        subprocess.run([sys.executable, "-I", "-B", "-c", probe, Path(__file__).resolve().parents[1] / "src",
                        prefs, journal], env=env, check=True, timeout=12)
        self.assertIn("window", json.loads(journal.read_text()))

    def test_preset_edits_and_navigation(self):
        e = self.editor
        self.assertTrue(e.search.get_visible())
        self.assertTrue(e.reference_text.get_visible())
        self.assertEqual(len(e.pages), 5)
        e.library.select_row(e.library.get_row_at_index(1))
        self.assertEqual(e.row, 0)
        self.assertEqual(e.text(), "# Example\r\ndeband=yes")
        e.duplicate()
        e.name.set_text("Second")
        e.deband_values["deband-range"].set_text("8")
        for page in e.pages:
            e.stack.set_visible_child_name(page)
        e.show_editor()
        self.assertTrue(e.dirty())
        self.assertTrue(e.save(True))
        self.assertEqual(e.active_index(), 1)
        self.assertIn("deband-range=8", e.document["active"])
        e.toggle_favorite()
        self.assertEqual(e.favorite_rows, {1: 1})
        e.inputs["A"].set_active(1)
        e.inputs["B"].set_active(2)
        e.compare.clicked()
        self.assertEqual(e.active_index(), 0)
        e.name.set_text("Keep this draft")
        with patch("wayland_editor.question", return_value=0):
            e.library.select_row(e.library.get_row_at_index(0))
        self.assertEqual(e.name.get_text(), "Keep this draft")
        self.assertEqual(e.library.get_selected_row().index, 1)
        self.assertEqual(json.loads(self.path.read_text())["unrelated"], 17)

    def test_queue_validation_reload_and_size(self):
        e = self.editor
        before = self.path.read_bytes()
        e.show(0)
        e.deband_values["deband-range"].set_text("0")
        self.assertFalse(e.save())
        self.assertIn("Range", self.errors.pop())
        self.assertEqual(before, self.path.read_bytes())
        e.deband_values["deband-range"].set_text("20")
        e.pids = {42}
        self.assertTrue(e.save(True))
        self.assertTrue(e.store.pending)
        self.assertEqual(before, self.path.read_bytes())
        e.confirm = lambda _: True
        e.reload()
        self.assertFalse(e.store.pending)
        self.assertEqual(before, self.path.read_bytes())
        e.close()
        self.assertEqual(self.store.local["window"][:2], [-370, 42])

    def test_deband_undo_and_narrow_navigation(self):
        e = self.editor
        e.show(0)
        e.deband.clicked()
        self.assertIn("deband=no", e.text())
        e.undo_edit()
        self.assertFalse(e.dirty())
        bounds = e.window.get_allocation()
        bounds.width = 610
        e.fit(e.window, bounds)
        self.assertTrue(e.compact.get_visible())
        self.assertFalse(e.reference.get_visible())
        self.assertTrue(e.compact.set_active_id("Subtitle Control"))
        self.assertEqual(e.stack.get_visible_child_name(), "Subtitle Control")
        e.show_editor()
        self.assertEqual(e.compact.get_active(), 0)
