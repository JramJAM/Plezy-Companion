# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Native GTK playback controls with an isolated journal and simulated player."""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@unittest.skipUnless(sys.platform.startswith("linux") and os.getenv("GDK_BACKEND") == "wayland",
                     "Requires a native GTK Wayland session")
class WaylandPlayback(unittest.TestCase):
    def setUp(self):
        from wayland_switcher import Gdk, Gtk
        from linux_desktop import single_instance
        from presets import Store
        from wayland_editor import WaylandEditor

        self.assertEqual(Gdk.Display.get_default().__gtype__.name, "GdkWaylandDisplay")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        prefs = folder / "prefs.json"
        self.journal = folder / "journal.json"
        prefs.write_text(json.dumps({"mpv_config_presets": [
            {"name": "Day", "text": "gamma=1"}, {"name": "Night", "text": "gamma=2"}]}))
        server = single_instance(self.journal)
        self.addCleanup(server.close)
        self.store = Store(prefs, self.journal, set)
        self.store.set_favorite(1, self.store.current["presets"][1])
        self.store.configure_switcher(opacity=65, shortcuts=True)
        self.errors = []
        hook = patch.object(sys, "excepthook", lambda _, error, tb: self.errors.append(error))
        hook.start()
        self.addCleanup(hook.stop)
        self.editor = WaylandEditor(Gtk.Window(), self.store, None, server, fixture=True)
        self.addCleanup(self.finish)
        self.editor.open_switcher()
        self.switcher = self.editor.switcher
        self.switcher.comparison_inputs["A"].set_active(1)
        self.switcher.comparison_inputs["B"].set_active(2)

    def finish(self):
        self.editor.close()
        self.editor.pool.shutdown(wait=True)
        self.editor.playback_checks.shutdown(wait=True)
        self.assertFalse(self.errors, self.errors)

    def wait_for(self, predicate):
        from gi.repository import GLib
        context = GLib.MainContext.default()
        deadline = time.monotonic() + 3
        while not predicate() and time.monotonic() < deadline:
            context.iteration(False)
            time.sleep(.002)
        self.assertTrue(predicate(), self.errors)

    def test_layout_and_shared_controls(self):
        e, s = self.editor, self.switcher
        self.assertEqual(e.comparison_rows, {"A": 0, "B": 1})
        self.assertFalse(s.launch_button.get_sensitive())
        s.compare_button.clicked()
        self.assertEqual(e.active_index(), 0)
        s.mode.clicked()
        self.assertTrue(self.store.compact_mode)
        self.assertFalse(s.pair.get_visible())
        self.assertFalse(s.options.get_visible())
        s.buttons[1].clicked()
        self.assertEqual(e.active_index(), 1)
        s.preset.clicked()
        s.subtitle.clicked()
        s.shader.clicked()
        self.assertTrue(self.store.preset_override)
        self.assertTrue(self.store.global_subtitles["enabled"])
        self.assertTrue(self.store.auto_shaders["enabled"])
        s.window.close()
        self.wait_for(lambda: not s.window.get_visible())
        e.open_switcher()
        self.assertTrue(s.window.get_visible())
        s.mode.clicked()
        self.assertTrue(s.options.get_visible())
        self.assertEqual(self.store.switcher_opacity, 65)

    def test_focused_key_and_desktop_command_recheck_video(self):
        from gi.repository import Gdk, GLib, Gtk
        from linux_desktop import address
        from playback import COMPARISON_HOTKEY

        e, s = self.editor, self.switcher
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.KEY_k
        event.state = Gdk.ModifierType.CONTROL_MASK

        def record():
            dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_modal() and w.get_visible())
            dialog.emit("key-press-event", event)
            dialog.response(Gtk.ResponseType.OK)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(record)
        s.key_button.clicked()
        self.assertEqual(e.comparison_shortcut.label, "Ctrl+K")
        e.pids = e.observed_pids = {42}
        e.shortcut_video_active = True
        e.find_plezy = lambda: {42}
        e.poll_live = Mock()
        e.player.confirm_video = Mock(return_value=True)
        with patch.object(e, "fixture", False), socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
            e.sync_shortcuts()
            self.assertTrue(s.window.emit("key-press-event", event))
            self.wait_for(lambda: e.active_index() == 0)
            s.window.hide()
            client.sendto(bytes([COMPARISON_HOTKEY]), address(self.journal))
            self.wait_for(lambda: e.active_index() == 1)
            e.player.confirm_video.return_value = False
            client.sendto(bytes([COMPARISON_HOTKEY]), address(self.journal))
            self.wait_for(lambda: not e.shortcuts)
            self.assertEqual(e.active_index(), 1)

    def test_modal_and_changed_process_block_restart(self):
        from gi.repository import Gtk

        e = self.editor
        self.store.configure_launch("minimize_editor", True)
        dialog = Gtk.Dialog(transient_for=e.window, modal=True)
        dialog.show_all()
        try:
            with patch.object(e.window, "iconify") as minimize:
                e.apply_launch_options()
                minimize.assert_not_called()
                self.assertTrue(e.launch_windows_pending)
        finally:
            dialog.destroy()
        e.executable = Mock()
        e.find_plezy = Mock(side_effect=[{42}, {43}])
        with (patch.object(e, "fixture", False), patch.object(e, "confirm", return_value=True),
              patch.object(e, "error_dialog") as error, patch("wayland_playback.request_close") as close):
            e.open_plezy()
            close.assert_not_called()
            error.assert_called_once()
            self.assertIsNone(e.restart_deadline)

    def test_modal_picker_and_native_chooser_block_shortcuts(self):
        from gi.repository import Gdk, Gtk
        from linux_desktop import MOD_CONTROL, MOD_SHIFT, KeyboardShortcut, address

        e = self.editor
        e.shortcuts = {KeyboardShortcut("F1", MOD_CONTROL | MOD_SHIFT): 1}
        e.dispatch_shortcut = Mock()
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.KEY_F1
        event.state = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK

        def send_commands():
            e.focused_shortcut(e.window, event)
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
                client.sendto(bytes([1]), address(self.journal))
                e.desktop_command(None, None)

        picker = Gtk.Window(transient_for=e.window, modal=True)
        picker.show_all()
        try:
            send_commands()
            e.dispatch_shortcut.assert_not_called()
        finally:
            picker.destroy()
        chooser = Mock()
        chooser.run.side_effect = send_commands
        e.run_native_dialog(chooser)
        e.dispatch_shortcut.assert_not_called()
        send_commands()
        self.assertEqual(e.dispatch_shortcut.call_count, 2)
