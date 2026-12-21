# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise the desktop interface using only isolated settings and local messages."""
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / ".github/tools"))

if sys.platform.startswith("linux"):
    import check_linux_profiles
    import linux_desktop as desktop
    import linux_start


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux desktop")
class DesktopTests(unittest.TestCase):
    def test_select_all_and_replace_on_x11(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        text = tk.Text(root, undo=True, exportselection=False)
        name = tk.Entry(root, exportselection=False)
        search = ttk.Entry(root, exportselection=False)
        for field in (text, name, search):
            field.pack()
        desktop.configure_editing(root)
        root.update()
        text.insert("1.0", "contrast=5\n# draft")
        text.edit_reset()
        text.focus_force()
        root.update()
        text.event_generate("<Control-a>")
        self.assertEqual(text.get("sel.first", "sel.last").rstrip(), "contrast=5\n# draft")
        with patch.object(text, "clipboard_get", side_effect=tk.TclError):
            text.event_generate("<<Paste>>")
        self.assertTrue(text.tag_ranges("sel"))
        with patch.object(text, "clipboard_get", return_value="gamma=10\r\n# été"):
            text.event_generate("<Control-v>")
        self.assertEqual(text.get("1.0", "end-1c"), "gamma=10\n# été")
        self.assertTrue(text.compare("insert", "==", "end-1c"))
        text.edit_undo()
        self.assertEqual(text.get("1.0", "end-1c"), "contrast=5\n# draft")
        for field in (name, search):
            field.insert(0, "Original")
            field.focus_force()
            root.update()
            field.event_generate("<Control-a>")
            self.assertEqual(field.index("sel.first"), 0)
            self.assertEqual(field.index("sel.last"), len(field.get()))
        with patch.object(name, "clipboard_get", return_value="Matin"):
            name.event_generate("<<Paste>>")
        self.assertEqual(name.get(), "Matin")
        self.assertEqual(name.index("insert"), 5)

    def test_shortcut_navigation_and_modified_return(self):
        from appearance import Appearance
        from switcher import ComparisonKeyRecorder

        root = tk.Tk()
        self.addCleanup(root.destroy)
        command = Mock()
        button = ttk.Button(root, command=command)
        for modifier in (desktop.MOD_ALT, desktop.MOD_SUPER):
            Appearance.activate_button(SimpleNamespace(state=modifier, widget=button))
        command.assert_not_called()
        Appearance.activate_button(SimpleNamespace(state=0, widget=button))
        command.assert_called_once()

        recorder = Mock(listening=True)
        recorder.record_navigation.get.return_value = False
        backtab = SimpleNamespace(keysym="ISO_Left_Tab", state=desktop.MOD_SHIFT)
        self.assertIsNone(ComparisonKeyRecorder.press(recorder, backtab))
        recorder.capture.assert_not_called()
        recorder.record_navigation.get.return_value = True
        self.assertEqual(ComparisonKeyRecorder.press(recorder, backtab), "break")
        recorder.capture.assert_called_once_with(desktop.KeyboardShortcut("Tab", desktop.MOD_SHIFT))

    def test_window_bounds_exclude_title_bar_and_ignore_maximized_windows(self):
        from desktop import window_bounds

        root = Mock()
        root.state.return_value = "normal"
        root.winfo_x.return_value, root.winfo_y.return_value = 210, 121
        root.winfo_width.return_value, root.winfo_height.return_value = 1150, 705
        root.geometry.return_value = "1150x705+210+85"
        root.attributes.return_value = 0
        self.assertEqual(window_bounds(root), [210, 85, 1150, 705])
        for flag in ("-zoomed", "-fullscreen"):
            root.attributes.side_effect = lambda key: key == flag
            self.assertIsNone(window_bounds(root))
        root.state.return_value = "iconic"
        self.assertIsNone(window_bounds(root))

    def test_nearest_monitor(self):
        a = 0, 24, 1200, 800
        b = 1200, 0, 3000, 1000
        self.assertEqual(desktop.nearest_area([a, b], (900, 0, 1400, 800)), a)
        self.assertEqual(desktop.nearest_area([a, b], (3400, 20, 4200, 620)), b)
        self.assertEqual(desktop.nearest_area([a], (3400, 20, 4200, 620)), a)

    def test_shortcut_events_and_duplicate_instance(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        field = tk.Entry(root)
        field.pack()
        root.update()
        field.focus_force()
        keys = desktop.PresetHotkeys(root)
        self.addCleanup(keys.close)
        pair = (desktop.MOD_CONTROL | desktop.MOD_SHIFT, "F1")
        self.assertEqual(keys.update({1: pair, 7: pair}), {7})
        field.event_generate("<Control-Shift-F1>")
        root.update()
        self.assertEqual(keys.take_events(), [1])
        original = desktop.address
        with tempfile.TemporaryDirectory() as tmp, patch.object(desktop, "address", return_value=original(tmp)):
            server = desktop.single_instance()
            with server:
                self.assertIsNone(desktop.single_instance())
                desktop.listen(server, SimpleNamespace(root=root, hotkeys=keys))
                desktop.send_shortcut(1)
                desktop.send_shortcut(3)
                root.update()
                self.assertEqual(keys.take_events(), [1])
                keys.update({})
                desktop.send_shortcut(1)
                root.update()
                self.assertEqual(keys.take_events(), [])
                root.tk.deletefilehandler(server)
            with desktop.single_instance() as reopened:
                self.assertIsNotNone(reopened)

    def test_record_and_restore(self):
        event = SimpleNamespace(keysym="a", state=4 | 2 | 8)
        key = desktop.KeyboardShortcut(*desktop.recorded_key(event))
        self.assertEqual(key.label, "Ctrl+Alt+A")
        self.assertEqual(desktop.KeyboardShortcut.from_saved(key.saved()), key)
        for bad in (None, "Off", {"keysym": "Alt_L", "modifiers": 8}, {"keysym": "q", "modifiers": -1}):
            self.assertIsNone(desktop.KeyboardShortcut.from_saved(bad))

    def test_desktop_comparison_key_is_opt_in_and_preserves_other_bindings(self):
        import linux_shortcuts as shortcuts
        try:
            from gi.repository import Gio, GLib
        except ImportError:
            self.skipTest("Optional GNOME settings unavailable")
        backend = Gio.memory_settings_backend_new()
        with patch.dict(os.environ, XDG_CURRENT_DESKTOP="other"):
            self.assertIsNone(shortcuts.desktop_shortcut(backend))
        with patch.dict(os.environ, XDG_CURRENT_DESKTOP="Linux:GNOME"):
            key = shortcuts.desktop_shortcut(backend)
            if key is None:
                self.skipTest("Optional GTK or GNOME shortcut schemas unavailable")
            other_path = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/"
            other = key.settings(shortcuts.CUSTOM, other_path)
            other.set_string("binding", "<Alt><Primary>b")
            key.media.set_strv(shortcuts.LIST, [other_path])
            with self.assertRaisesRegex(ValueError, "already assigned"):
                key.set_enabled(True)
            self.assertFalse(key.enabled())
            self.assertIsNone(key.entry.get_user_value("command"))
            other.set_string("binding", "<Control><Alt>q")
            key.set_enabled(True)
            key.set_enabled(True)
            self.assertEqual(key.media.get_strv(shortcuts.LIST), [other_path, shortcuts.PATH])
            command = GLib.shell_parse_argv(key.entry.get_string("command"))[1]
            self.assertEqual(command, [str(linux_start.LAUNCHER), "--compare"])
            reopened = shortcuts.desktop_shortcut(backend)
            self.assertTrue(reopened.enabled())
            reopened.set_enabled(False)
            self.assertEqual(key.media.get_strv(shortcuts.LIST), [other_path])
            self.assertIsNone(key.entry.get_user_value("command"))
            self.assertEqual(other.get_string("binding"), "<Control><Alt>q")
            key.entry.set_string("name", "User entry")
            key.entry.apply()
            with self.assertRaisesRegex(ValueError, "left unchanged"):
                key.set_enabled(True)
            self.assertEqual(key.entry.get_string("name"), "User entry")

    def test_menu_paths_and_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp) / 'Film été $1 50% "new".sh'
            launcher.touch(mode=0o700)
            entry = Path(tmp) / "example.desktop"
            with patch.object(linux_start, "LAUNCHER", launcher), patch.object(linux_start, "MENU", entry):
                linux_start.menu()
                self.assertIn('50%%', entry.read_text())
                self.assertIn('Exec=/bin/sh "', entry.read_text())
                self.assertIn('Terminal=false', entry.read_text())
                linux_start.menu(remove=True)
                self.assertFalse(entry.exists())
                entry.write_text("other")
                with self.assertRaises(ValueError):
                    linux_start.menu(remove=True)
                self.assertEqual(entry.read_text(), "other")

    def test_gnome_recognizes_launcher_in_percent_path(self):
        try:
            from gi.repository import Gio
        except ImportError:
            self.skipTest("GIO introspection unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Écran 50%"
            folder.mkdir()
            launcher = folder / "Companion.sh"
            launcher.touch(mode=0o700)
            entry = folder / "example.desktop"
            with patch.object(linux_start, "LAUNCHER", launcher):
                entry.write_text(linux_start.menu_entry())
            info = Gio.DesktopAppInfo.new_from_filename(str(entry))
            self.assertEqual(info.get_name(), linux_start.NAME)

    def test_additional_local_profiles(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HOME": tmp}, clear=True):
            data = Path(tmp) / ".local/share/plezy"
            flatpak = Path(tmp) / ".var/app/com.edde746.plezy/data/com.edde746.plezy"
            editor = Path(tmp) / ".config/Plezy MPV Preset Editor/example"
            for directory in (data, flatpak, editor):
                directory.mkdir(parents=True)
            (data / "shared_preferences.json").write_text('{"mpv_config_text":"private-demo-one"}')
            (flatpak / "shared_preferences.json").write_text('{"mpv_config_text":"private-demo-two"}')
            (editor / "changes.json").write_text('{"active_name":"private-demo-three"}')
            protected = check_linux_profiles.values()
            for secret in ("private-demo-one", "private-demo-two", "private-demo-three"):
                with self.assertRaises(SystemExit):
                    check_linux_profiles.guard.check_text(secret, protected)
