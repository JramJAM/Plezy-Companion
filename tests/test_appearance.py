# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise desktop appearance transitions without changing the user's desktop."""
from dataclasses import replace
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from appearance import Colors, desktop_style, contrast, read_resources
from editor import Editor
from presets import Store


WINDOWS = sys.platform == "win32"


def system_resources():
    root = None if WINDOWS else tk.Tk()
    source = desktop_style.AppearanceSource(root)
    try:
        return read_resources(source)
    finally:
        source.close()
        if root:
            root.destroy()


class AppearanceTests(unittest.TestCase):
    @unittest.skipUnless(WINDOWS, "Windows text scaling registry")
    def test_invalid_windows_text_scale_uses_safe_default(self):
        source = desktop_style.AppearanceSource(None)
        try:
            for value in (None, "large", True, -1, 0, 2**32 - 1):
                with self.subTest(value=value), patch("windows_appearance.setting", return_value=value):
                    self.assertEqual(read_resources(source).scale, 100)
        finally:
            source.close()

    def test_control_contrast_with_extreme_windows_colors(self):
        system = system_resources()
        for dark in (False, True):
            bg, text = ("#000000", "#ffffff") if dark else ("#ffffff", "#000000")
            system_colors = (bg, text, bg, text, text, bg, bg, bg)
            for high_contrast in (False, True):
                with self.subTest(dark=dark, high_contrast=high_contrast):
                    colors = Colors(replace(system, dark=dark, high_contrast=high_contrast, background=bg,
                                            foreground=text, accents=(bg,) * 7, system=system_colors))
                    for surface, ink in ((colors.input, colors.strong), (colors.input, colors.scroll_hover),
                                         (colors.input, colors.scroll_pressed), (colors.strong, colors.slider_hover),
                                         (colors.bg, colors.opacity_hover)):
                        self.assertGreaterEqual(contrast(surface, ink), 3)
                    for surface, ink in ((colors.input, colors.input_disabled), (colors.panel, colors.panel_disabled),
                                         (colors.sidebar, colors.sidebar_disabled)):
                        self.assertGreaterEqual(contrast(surface, ink), 4.5)

    @unittest.skipUnless(WINDOWS, "Windows UISettings")
    def test_windows_resources(self):
        source = desktop_style.AppearanceSource(None)
        try:
            resources = read_resources(source)
            self.assertIn(resources.dark, (True, False))
            self.assertGreaterEqual(resources.scale, 100)
            self.assertEqual(len(resources.accents), 7)
            self.assertNotEqual(resources.foreground, resources.background)
            colors = Colors(resources)
            self.assertGreater(contrast(colors.bg, colors.text), 1)
        finally:
            source.close()

    @patch("appearance.desktop_style.animations_enabled", new=lambda source: False)
    def test_running_editor(self):
        actual = system_resources()
        dark = replace(actual, dark=True, high_contrast=False, transparent=True, scale=100,
                       background="#000000", foreground="#ffffff")
        light = replace(dark, dark=False, background="#ffffff", foreground="#000000")
        recolored = replace(light, accents=("#8647ae",) * 7)
        contrast_mode = replace(recolored, high_contrast=True, scale=150,
                                system=("#131313", "#eeeeee", "#213747", "#ffffc0",
                                        "#ffe900", "#181818", "#aaaaaa", "#dddddd"))
        with tempfile.TemporaryDirectory() as tmp, patch("appearance.read_resources", return_value=dark) as provider:
            prefs = Path(tmp) / "preferences.json"
            journal = Path(tmp) / "journal.json"
            presets = [{"name": name, "text": "contrast=13"} for name in ("Cinema", "Default")]
            prefs.write_text(json.dumps({"mpv_config_presets": json.dumps(presets)}))
            titles = {json.dumps(["server", name]): name for name in ("Alpha", "Beta", "Gamma")}
            journal.write_text(json.dumps({"theme": "light", "appearance_theme": "unavailable-theme",
                                           "switcher": {"opacity": 65}, "show_titles": titles}))
            original = journal.read_bytes()
            root = tk.Tk()
            errors = []
            root.report_callback_exception = lambda *error: errors.append(error)
            editor = Editor(root, Store(prefs, journal, set), prefs)
            try:
                root.update()
                editor.open_switcher()
                sw = editor.switcher
                editor.open_page("Conf Control")
                editor.config.insert("end", "# unfinished")
                sw.open_key_recorder()
                dialog = sw.key_recorder.window
                combo = editor.default_picker
                wayland = root.tk.call("tk", "windowingsystem") == "wayland"
                popup = str(root.tk.call("ttk::combobox::PopdownWindow", combo))
                if not wayland:
                    popup += ".f.l"
                style = ttk.Style(root)
                def wait_for_appearance(resources):
                    provider.return_value = resources
                    end = time.monotonic() + 3
                    while editor.appearance.resources != resources and time.monotonic() < end:
                        root.update()
                        time.sleep(.02)
                    self.assertEqual(editor.appearance.resources, resources)
                    self.assertFalse(errors, errors)

                def transition(resources):
                    wait_for_appearance(resources)
                    colors = editor.colors
                    if resources.high_contrast:
                        main, side = resources.system[0], resources.system[2]
                    else:
                        main = "#202226" if resources.dark else "#f7f8fb"
                        side = colors.navigation
                    self.assertEqual(root["bg"], main)
                    self.assertEqual(editor.navigation["Conf Control"].master["bg"], side)
                    self.assertEqual(editor.launch_button.master["bg"], main)
                    self.assertEqual(style.lookup("Flat.TButton", "background"), side)
                    for page in editor.pages.values():
                        self.assertEqual(page["bg"], colors.bg)
                    for top in (root, sw.window, dialog):
                        self.assertEqual(top["bg"], colors.bg)
                        if not WINDOWS:
                            continue
                        hwnd = ctypes.windll.user32.GetAncestor(wintypes.HWND(top.winfo_id()), 2)
                        value = wintypes.BOOL()
                        hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 20,
                                                                        ctypes.byref(value), ctypes.sizeof(value))
                        if hr == 0:
                            self.assertEqual(bool(value.value), resources.dark and not resources.high_contrast)
                    self.assertEqual(editor.config["bg"], colors.input)
                    self.assertEqual(style.lookup("Presets.Treeview", "foreground"), colors.panel_text)
                    rows = [colors.row, colors.alternate_row, colors.row]
                    self.assertNotEqual(rows[0], rows[1])
                    tree = editor.preset_tree
                    tags = [tree.item(i, "tags")[-1] for i in tree.get_children()]
                    self.assertEqual([str(tree.tag_configure(tag, "background")) for tag in tags], rows)
                    group = editor.pages["Select Module"].children["module_list"]
                    self.assertEqual(group["bg"], colors.bg)
                    for button in group.winfo_children():
                        face, = button.winfo_children()
                        self.assertEqual(face.itemcget("edge", "fill"), colors.panel)
                        self.assertEqual(face.itemcget("title", "fill"), colors.panel_text)
                        self.assertEqual(face.itemcget("description", "fill"), colors.panel_muted)
                    tree = editor.show_library.tree
                    self.assertEqual(str(tree.tag_configure("alternate", "background")), colors.alternate_row)
                    self.assertEqual(str(combo["font"]), str(editor.appearance.typeface()))
                    self.assertEqual(editor.config["selectforeground"], colors.selected)
                    self.assertEqual(sw.key_recorder.keys.winfo_children()[0]["foreground"], colors.input_text)
                    self.assertEqual(str(root.tk.call(popup, "cget", "-background")), colors.input)
                    selected = "-activeforeground" if wayland else "-selectforeground"
                    self.assertEqual(str(root.tk.call(popup, "cget", selected)), colors.selected)
                    self.assertEqual(style.lookup("Treeview", "foreground", ["selected"]), colors.selected)
                    self.assertEqual(style.lookup("Accent.TButton", "background"), colors.button)
                    self.assertIn("# unfinished", editor.text())
                    self.assertEqual(journal.read_bytes(), original)
                transition(dark)
                button = editor.mode_button

                def visible_bounds(widget):
                    bounds = {str(widget): widget.winfo_geometry()}
                    for child in widget.winfo_children():
                        if child.winfo_ismapped():
                            bounds.update(visible_bounds(child))
                    return bounds

                def check_toggle_layout():
                    root.update_idletasks()
                    before = visible_bounds(root)
                    for _ in range(2):
                        button.invoke()
                        root.update_idletasks()
                        after = visible_bounds(root)
                        self.assertEqual(before.keys(), after.keys())
                        for widget, bounds in before.items():
                            self.assertEqual(after[widget], bounds, widget)

                for page in editor.pages:
                    editor.open_page(page)
                    check_toggle_layout()
                    # Hit-test both appearance buttons even when another app covers the fixture.
                    if WINDOWS:
                        hit = ctypes.windll.user32.ChildWindowFromPointEx
                        hit.restype = wintypes.HWND
                    for control in (editor.theme_button, button):
                        if not WINDOWS:
                            self.assertTrue(control.winfo_ismapped())
                            self.assertGreaterEqual(control.winfo_width(), control.winfo_reqwidth())
                            continue
                        point = wintypes.POINT(control.winfo_x() + control.winfo_width() // 2,
                                               control.winfo_y() + control.winfo_height() // 2)
                        self.assertEqual(hit(wintypes.HWND(control.master.winfo_id()), point, 1), control.winfo_id())
                    self.assertLess(editor.theme_button.winfo_x() + editor.theme_button.winfo_width(), button.winfo_x())
                library = editor.show_library
                tree = library.tree
                self.assertEqual([tree.tag_has("alternate", row) for row in tree.get_children()], [False, True, False])
                library.search.set("ta")
                self.assertEqual([tree.tag_has("alternate", row) for row in tree.get_children()], [False])
                library.search.set("")
                self.assertEqual(button["text"], "Switch to light mode")
                button.invoke()
                self.assertEqual(editor.appearance.resources, light)
                self.assertEqual(button["text"], "Switch to dark mode")
                self.assertEqual(sw.window["bg"], "#f7f8fb")
                editor.apply_appearance()
                self.assertEqual(editor.appearance.resources, light)
                button.invoke()
                self.assertEqual(editor.appearance.resources, dark)
                self.assertTrue(editor.appearance.dark_override)
                button.event_generate("<Button-3>")
                self.assertIsNone(editor.appearance.dark_override)
                original = journal.read_bytes()
                # Windows can change mode before the fallback timer fires.
                if WINDOWS:
                    self.assertTrue(editor.appearance_notifications.hwnd)
                    provider.return_value = light
                    ctypes.windll.user32.SendMessageW(editor.appearance_notifications.hwnd, 0x1a, 0, 0)
                    root.update_idletasks()
                    self.assertEqual(editor.appearance.resources, light)
                transition(light)
                transition(recolored)
                self.assertEqual(editor.colors.button, recolored.accents[0])
                normal_size = editor.appearance.typeface().actual("size")
                transition(contrast_mode)
                self.assertTrue(button.instate(["!disabled"]))
                self.assertGreater(editor.appearance.typeface().actual("size"), normal_size)
                self.assertEqual(sw.window.attributes("-alpha"), 1)
                self.assertEqual(sw.opacity_percent["text"], "100%")
                self.assertEqual(editor.colors.select, contrast_mode.system[4])
                transition(replace(dark, transparent=False))
                self.assertEqual(sw.window.attributes("-alpha"), 1)
                transition(dark)
                self.assertFalse(button.instate(["disabled"]))
                self.assertAlmostEqual(sw.window.attributes("-alpha"), 1 if wayland else .65, places=2)
                self.assertEqual(sw.opacity.get(), 65)
                sw.finish_key_recorder(False)
                sw.set_compact(True)
                saved = json.loads(journal.read_text())
                self.assertEqual(saved["appearance_theme"], "system-default")
                self.assertEqual(saved["theme"], "light")
                self.assertEqual(saved["show_titles"], titles)
                self.assertEqual(saved["switcher"]["opacity"], 65)
                root.update()
                self.assertTrue(sw.compact.winfo_ismapped())
                check_toggle_layout()
                button.event_generate("<Button-3>")
                wait_for_appearance(light)
                self.assertEqual(sw.compact["bg"], editor.colors.bg)
            finally:
                editor.show("current")
                editor.close()
                editor.pool.shutdown(wait=True)


if __name__ == "__main__":
    unittest.main()
