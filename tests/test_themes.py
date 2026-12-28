# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise imported themes, Tk controls and isolated preference journals."""
from contextlib import contextmanager
from dataclasses import replace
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
from theme_samples import samples
from appearance import Colors, desktop_style, channels, contrast, read_resources
from editor import Editor
from workbench import mode_mask
from presets import Store
import theme_dialogs
from theme_library import SYSTEM, TOKENS, load_themes, read_import


class ThemeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.prefs = Path(temp.name) / "prefs.json"
        self.journal = Path(temp.name) / "journal.json"
        self.prefs.write_text("{}")
        root = None if sys.platform == "win32" else tk.Tk()
        source = desktop_style.AppearanceSource(root)
        try:
            self.system = replace(read_resources(source), high_contrast=False, transparent=True, scale=100)
        finally:
            source.close()
            if root:
                root.destroy()
        provider = patch("appearance.read_resources", return_value=self.system)
        self.windows = provider.start()
        self.addCleanup(provider.stop)

    @contextmanager
    def running_editor(self, *, seed=True):
        root = tk.Tk()
        root.withdraw()
        errors = []
        root.report_callback_exception = lambda *error: errors.append(error)
        store = Store(self.prefs, self.journal, set)
        if seed:
            store.local.setdefault("custom_themes", samples())
        editor = Editor(root, store, None, fixture=True)
        try:
            root.deiconify()
            root.update()
            yield editor
            self.assertFalse(errors, errors)
        finally:
            editor.show("current")  # Drop only this fixture's unsaved draft.
            editor.close()
            editor.pool.shutdown(wait=True)

    def assert_focus_returned(self, button):
        # Reactivation of the owner after a modal closes is asynchronous.
        deadline = time.monotonic() + 1
        button.update()
        while button.focus_get() is None and time.monotonic() < deadline:
            button.after(10)
            button.update()
        self.assertIs(button.focus_get(), button)

    def test_imported_colors_and_contrast(self):
        items = samples()
        themes = load_themes(items)
        self.assertEqual(list(themes), [item["id"] for item in items])
        for item, theme in zip(items, themes.values()):
            with self.subTest(theme=theme.id), patch("appearance.blend", side_effect=AssertionError):
                self.assertEqual(theme.name, item["name"])
                self.assertEqual(theme.swatches, tuple(item["swatches"].values()))
                self.assertEqual(theme.roles, {k: item["swatches"][v] for k, v in item["roles"].items()})
                colors = Colors(self.system, theme)
                for role, token in TOKENS.items():
                    self.assertEqual(getattr(colors, role), theme.roles[token])
                for color in vars(colors).values():
                    if isinstance(color, str):
                        self.assertIn(color, theme.swatches)
                for surface, ink in (
                    ("bg", "text"), ("bg", "muted"), ("sidebar", "sidebar_text"),
                    ("panel", "panel_muted"), ("alternate_row", "panel_muted"), ("input", "input_text"),
                    ("button", "button_text"), ("hover", "hover_text"), ("pressed", "pressed_text"),
                    ("select", "selected"), ("secondary_button", "secondary_button_text"),
                    ("success_bg", "success"), ("warn_bg", "warn"), ("error_bg", "error"),
                    ("information_bg", "information"), ("panel", "disabled"),
                ):
                    self.assertGreaterEqual(contrast(getattr(colors, surface), getattr(colors, ink)), 4.5,
                                            (surface, ink))
                for surface, ink in (("input", "strong"), ("input", "scroll_hover"), ("input", "scroll_pressed"),
                                     ("strong", "slider_hover"), ("bg", "opacity_hover")):
                    self.assertGreaterEqual(contrast(getattr(colors, surface), getattr(colors, ink)), 3,
                                            (surface, ink))

    def test_blank_preset_to_current_configuration_with_large_text(self):
        for scale in (150, 225):
            self.windows.return_value = self.system
            with self.subTest(scale=scale), self.running_editor() as editor:
                root = editor.root
                hint = editor.code_hint
                changes = []

                def guard_resize(event):
                    changes.append(event.width)
                    if len(changes) == 50:
                        # Break a resize loop even if Tk never gets to its timers.
                        hint.unbind("<Configure>")

                hint.bind("<Configure>", guard_resize, add="+")
                root.geometry("590x390")
                self.windows.return_value = replace(self.system, scale=scale)
                editor.apply_appearance()
                editor.open_page("Conf Control")
                root.update()
                editor.add()
                root.update()
                self.assertEqual(editor.row, "new")
                self.assertFalse(editor.dirty())
                editor.preset_tree.selection_set("current")
                root.update()
                self.assertEqual(editor.row, "current")
                for size in ("590x390", "1200x710", "590x390"):
                    root.geometry(size)
                    root.update()
                    self.assertLess(len(changes), 50, "Layout did not settle")
                    self.assertTrue(editor.apply_button.winfo_ismapped())
                    self.assertTrue(editor.save_button.winfo_ismapped())
                    self.assertTrue(hint.winfo_ismapped())
                    self.assertLessEqual(int(hint["wraplength"]), hint.winfo_width())
                    self.assertGreaterEqual(hint.winfo_height(), hint.winfo_reqheight())

    def test_small_windows_and_large_text_keep_controls_reachable(self):
        with self.running_editor() as editor:
            root = editor.root
            view = editor.viewport
            self.assertTrue(view.canvas.winfo_ismapped())
            root.geometry("590x390")
            editor.open_page("Per-Show Settings")
            root.update()
            tree = editor.show_library.tree
            initial = tree.winfo_reqwidth()
            self.windows.return_value = replace(self.system, scale=225)
            editor.apply_appearance()
            root.update()
            self.assertGreater(tree.winfo_reqwidth(), initial)
            self.assertTrue(editor.toolbar.collapsed)
            for page in editor.pages:
                editor.open_page(page)
                root.update()
                self.assertGreaterEqual(view.body.winfo_width(), view.body.winfo_reqwidth(), page)
                self.assertGreaterEqual(view.body.winfo_height(), view.body.winfo_reqheight(), page)
                self.assertTrue(view.vertical.winfo_ismapped(), page)
                self.assertEqual(view.horizontal.winfo_ismapped(), view.body.winfo_reqwidth() > view.canvas.winfo_width(), page)

            def check_focus(widget, canvas):
                widget.event_generate("<FocusIn>")
                root.update()
                left = widget.winfo_rootx() - canvas.winfo_rootx()
                top = widget.winfo_rooty() - canvas.winfo_rooty()
                self.assertGreaterEqual(left, 0)
                self.assertGreaterEqual(top, 0)
                if widget.winfo_width() > canvas.winfo_width():
                    # Some large fonts make Apply wider than the entire view.
                    # Focus reveals its leading edge with a four-pixel inset.
                    self.assertLessEqual(left, 4)
                    self.assertLess(canvas.xview()[1], 1)
                else:
                    self.assertLessEqual(left + widget.winfo_width(), canvas.winfo_width())
                self.assertLessEqual(top + widget.winfo_height(), canvas.winfo_height())

            editor.open_page("Conf Control")
            root.update()
            check_focus(editor.apply_button, view.canvas)
            check_focus(editor.navigation["Conf Control"], view.canvas)
            editor.select_theme(next(iter(editor.appearance.themes)))
            editor.add()
            root.update()
            self.assertEqual(ttk.Style(root).lookup("Presets.Treeview", "bordercolor", ["focus"]),
                             editor.colors.focus)
            for control in (editor.config, editor.subtitle_size):
                self.assertGreater(int(control["highlightthickness"]), 0)
            entry = editor.name_entry
            entry.event_generate("<FocusOut>")
            root.update()
            height = entry.winfo_height()
            entry.event_generate("<FocusIn>")
            root.update()
            self.assertGreater(int(entry["highlightthickness"]), 1)
            self.assertEqual(entry.winfo_height(), height)
            editor.show("current")
            with patch("viewport.work_area", return_value=(0, 0, 700, 490)):
                editor.open_switcher()
                root.update()
                sw = editor.switcher
                self.assertLess(sw.window.winfo_height(), 490)
                self.assertTrue(sw.viewport.vertical.winfo_ismapped())
                if root.tk.call("tk", "windowingsystem") == "wayland":
                    self.assertEqual(str(sw.opacity_slider["state"]), "disabled")
                    check_focus(sw.collapse, sw.viewport.canvas)
                else:
                    check_focus(sw.opacity_slider, sw.viewport.canvas)
                    self.assertTrue(root.tk.call("tk::FocusOK", sw.opacity_slider))
                sw.opacity_slider.configure(state="disabled")
                self.assertFalse(root.tk.call("tk::FocusOK", sw.opacity_slider))
                sw.apply_opacity()
                sw.set_compact(True)
                root.update()
                self.assertTrue(sw.compact.winfo_ismapped())
            editor.open_page("Per-Show Settings")
            self.windows.return_value = self.system
            editor.apply_appearance()
            root.update()
            self.assertLessEqual(tree.winfo_reqwidth(), initial)

    def test_palette_stays_icon_only_on_hover_and_focus_and_opens_picker(self):
        with self.running_editor() as editor:
            root, button = editor.root, editor.theme_button
            self.assertEqual(button["text"], "Color themes")
            self.assertEqual(str(button["compound"]), "image")
            self.assertEqual(button.tk_focusNext(), editor.mode_button)

            def visible_children():
                return {w for w in root.winfo_children() if w.winfo_ismapped()}

            before = visible_children()

            def check_icon_only():
                root.update()
                self.assertEqual(str(button["compound"]), "image")
                self.assertTrue(button["image"])
                self.assertIsNone(editor.theme_picker)
                self.assertEqual(visible_children() - {editor.mode_hint}, before)
                self.assertEqual(editor.mode_hint["text"], "Color themes")
                self.assertTrue(editor.mode_hint.winfo_ismapped())
                self.assertGreater(editor.mode_hint.winfo_rooty(), button.winfo_rooty() + button.winfo_height())
                mode = editor.mode_button
                self.assertEqual(button.winfo_width(), mode.winfo_width())
                self.assertEqual(button.winfo_height(), mode.winfo_height())
                self.assertEqual(mode.winfo_x() - button.winfo_x() - button.winfo_width(), 6)

            button.event_generate("<Enter>")
            check_icon_only()
            button.event_generate("<Leave>")
            self.assertFalse(editor.mode_hint.winfo_ismapped())
            for key in ("Return", "space", None):
                with self.subTest(key=key):
                    editor.mode_button.focus_force()
                    root.update()
                    button.focus_force()
                    check_icon_only()
                    self.assertTrue(button.instate(["focus"]))
                    if key:
                        button.event_generate(f"<{key}>")
                    else:
                        x, y = button.winfo_width() // 2, button.winfo_height() // 2
                        button.event_generate("<ButtonPress-1>", x=x, y=y)
                        button.event_generate("<ButtonRelease-1>", x=x, y=y)
                    root.update()
                    self.assertEqual(list(editor.theme_picker.cards), [None, *editor.appearance.themes])
                    editor.theme_picker.done.invoke()
                    self.assert_focus_returned(button)
            self.assertFalse(self.journal.exists())

    def test_picker_keyboard_applies_immediately_and_keeps_selection(self):
        with self.running_editor() as editor:
            editor.open_themes()
            picker = editor.theme_picker
            editor.root.update()
            keys = list(picker.cards)
            picker.cards[None].focus_force()
            editor.root.update()
            self.assertEqual(editor.root.grab_current(), picker.window)
            for action, key in (("Down", keys[1]), ("Home", None), ("End", keys[-1])):
                picker.window.focus_get().event_generate(f"<{action}>")
                editor.root.update()
                self.assertEqual(editor.appearance.theme_id, key)
                self.assertIs(picker.window.focus_get(), picker.cards[key])
                row = picker.cards[key].master
                self.assertGreaterEqual(row.winfo_rooty(), picker.canvas.winfo_rooty() - 1)
            picker.window.event_generate("<Escape>")
            editor.root.update()
            self.assertIsNone(editor.theme_picker)
            self.assertIsNone(editor.root.grab_current())
            self.assert_focus_returned(editor.theme_button)
            self.assertEqual(json.loads(self.journal.read_bytes())["appearance_theme"], keys[-1])
            editor.open_themes()
            editor.root.update()
            self.assertIs(editor.root.focus_get(), editor.theme_picker.cards[keys[-1]])
            editor.theme_picker.done.invoke()
            editor.root.update()
            self.assertIs(editor.root.focus_get(), editor.theme_button)

    def test_theme_grid_reflows_and_applies_from_the_preview(self):
        with self.running_editor() as editor, patch("theme_picker.work_area", return_value=(0, 0, 1280, 680)):
            root = editor.root
            editor.open_themes()
            picker = editor.theme_picker
            root.update()
            self.assertLessEqual(picker.window.winfo_height(), 608)
            cards = list(picker.cards.values())
            line = editor.appearance.typeface().metrics("linespace")
            self.assertEqual(picker.columns, 1)
            for card in cards:
                self.assertEqual(len(card.master.find_withtag("swatch")), 3)
                self.assertFalse(card.master.find_withtag("preview"))
                self.assertLessEqual(card.master.winfo_height(), 3 * line)
            picker.details.invoke()
            root.update()
            for columns in (3, 2, 1, 3):
                width = 60 + 18 * line * columns
                picker.window.geometry(f"{width}x560")
                root.update()
                self.assertEqual(picker.columns, columns)
                top = cards[1].master.winfo_y()
                self.assertEqual(sum(card.master.winfo_y() == top for card in cards), columns)
                self.assertLess(cards[0].master.winfo_y(), top)
                self.assertTrue(picker.done.winfo_ismapped())
                for card in cards:
                    row = card.master
                    self.assertLessEqual(row.winfo_x() + row.winfo_width(), picker.canvas.winfo_width())
                    self.assertLessEqual(row.bbox("all")[3], row.winfo_height() + 1)

            cards[0].focus_force()
            root.update()
            picker.canvas.yview_moveto(1)
            root.update()
            self.assertGreater(picker.canvas.yview()[0], .5)
            picker.canvas.yview_moveto(0)
            root.update()
            preview = cards[2].master
            preview.event_generate("<ButtonRelease-1>", x=45, y=40)
            root.update()
            keys = list(picker.cards)
            self.assertEqual(editor.appearance.theme_id, keys[2])
            cards[2].focus_force()
            root.update()
            cards[2].event_generate("<Down>")
            root.update()
            self.assertEqual(editor.appearance.theme_id, keys[5])
            cards[5].event_generate("<Up>")
            root.update()
            self.assertEqual(editor.appearance.theme_id, keys[2])

            self.windows.return_value = replace(self.system, scale=225, high_contrast=True)
            editor.apply_appearance()
            root.update()
            self.assertFalse(preview.find_withtag("preview"))
            self.assertFalse(preview.find_withtag("swatch"))
            self.assertTrue(picker.done.winfo_ismapped())
            self.windows.return_value = replace(self.system, scale=225)
            editor.apply_appearance()
            root.update()
            self.assertTrue(preview.find_withtag("preview"))
            self.assertLess(picker.columns, 3)
            self.assertTrue(preview.find_withtag("selected"))
            picker.details.invoke()
            root.update()
            self.assertFalse(preview.find_withtag("preview"))
            self.assertTrue(preview.find_withtag("selected"))
            self.assertEqual(picker.columns, 1)

    def test_palette_tracks_scale_and_contrast(self):
        with self.running_editor() as editor:
            button = editor.theme_button
            size = 0
            for scale in (100, 150, 225):
                self.windows.return_value = replace(self.system, scale=scale, high_contrast=scale == 150)
                editor.apply_appearance()
                editor.root.update()
                c = editor.colors
                self.assertGreater(button.icons[0].width(), size)
                size = button.icons[0].width()
                self.assertGreaterEqual(button.winfo_width(), size)
                self.assertGreaterEqual(button.winfo_height(), size)
                for image, ink, background in zip(button.icons[::2],
                                                  (c.heading, c.disabled, c.pressed_text, c.selected),
                                                  (c.bg, c.bg, c.pressed, c.select)):
                    self.assertEqual(image.get(int(size * .4), size // 2), channels(background))
                    self.assertEqual(image.get(0, 0), channels(background))
                    self.assertEqual(image.get(int(size * .225), int(size * .525)), channels(ink))

    def test_missing_and_damaged_personal_themes(self):
        sample = samples(1)[0]
        self.journal.write_text(json.dumps({"appearance_theme": "retired-choice"}))
        with self.running_editor(seed=False) as editor:
            self.assertIsNone(editor.appearance.theme_id)
            editor.theme_button.invoke()
            self.assertEqual(list(editor.theme_picker.cards), [None])
            self.assertEqual(editor.root["bg"], Colors(self.system).bg)
        damaged = [None, {}, sample]
        self.journal.write_text(json.dumps({"custom_themes": damaged, "appearance_theme": sample["id"]}))
        with self.running_editor(seed=False) as editor, patch.object(theme_dialogs, "showerror") as error:
            self.assertEqual(editor.appearance.theme_id, sample["id"])
            editor.theme_button.invoke()
            editor.theme_picker.manage.invoke()
            error.assert_called_once()
            self.assertIsNone(editor.theme_picker.manager)
        self.assertEqual(json.loads(self.journal.read_bytes())["custom_themes"], damaged)

    def test_import_rejects_malformed_files_and_reserved_ids(self):
        sample = samples(1)[0]
        path = self.prefs.with_name("colors.json")
        for raw in (b"{", b"[]", b"null", b'{"schemaVersion":2,"themes":{}}', b"\xff",
                    b'{"schemaVersion":2,"themes":[]}', b'{"schemaVersion":2,"schemaVersion":1}'):
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                read_import([path])
        for item in (None, {}, dict(sample, id=SYSTEM), dict(sample, id="manual-dark"),
                     dict(sample, id="manual-light"), dict(sample, name=""), dict(sample, swatches=[]),
                     dict(sample, swatches={"s1": "invalid"}), dict(sample, id=sample["id"].upper()),
                     dict(sample, roles={**sample["roles"], "inputText": "absent"}),
                     dict(sample, treatments={"scrimOpacity": 2})):
            path.write_text(json.dumps({"schemaVersion": 2, "themes": [sample, item]}))
            with self.assertRaises(ValueError):
                read_import([path])

    def test_manage_import_restart_and_remove(self):
        first, second, third = samples(3)
        single, collection = [self.prefs.with_name(name) for name in ("one.json", "pair.json")]
        single.write_text(json.dumps(first), encoding="utf-8-sig")
        collection.write_text(json.dumps({"schemaVersion": 2, "themes": [second, third]}))
        original = collection.read_bytes()
        with self.running_editor(seed=False) as editor:
            editor.theme_button.invoke()
            picker = editor.theme_picker
            editor.root.update()
            self.assertEqual(list(picker.cards), [None])
            self.assertTrue(picker.manage.winfo_ismapped())
            self.assertLess(picker.manage.winfo_x(), picker.done.winfo_x())
            picker.manage.invoke()
            manager = picker.manager
            editor.root.update()
            self.assertTrue(manager.remove.instate(["disabled"]))
            with patch("theme_picker.filedialog.askopenfilenames", return_value=(single, collection)):
                manager.add.invoke()
            self.assertEqual(len(manager.list.get_children()), 3)
            self.assertIsNone(editor.appearance.theme_id)
            manager.back.invoke()
            editor.root.update()
            self.assertEqual(list(picker.cards), [None, first["id"], second["id"], third["id"]])
            picker.cards[first["id"]].invoke()
            editor.store.discard()
        single.unlink()
        with self.running_editor(seed=False) as editor:
            self.assertEqual(editor.appearance.theme_id, first["id"])
            editor.open_themes()
            picker = editor.theme_picker
            picker.manage.invoke()
            manager = picker.manager
            manager.list.selection_set("1", "2")
            editor.root.update()
            with patch.object(theme_dialogs, "askyesno", side_effect=[False, True, True]):
                manager.remove.invoke()
                self.assertEqual(len(editor.appearance.themes), 3)
                manager.remove.invoke()
                self.assertEqual(list(editor.appearance.themes), [first["id"]])
                self.assertEqual(editor.appearance.theme_id, first["id"])
                manager.list.selection_set("0")
                editor.root.update()
                manager.remove.invoke()
            self.assertIsNone(editor.appearance.theme_id)
            self.assertEqual(editor.store.local["appearance_theme"], SYSTEM)
            manager.back.invoke()
            editor.root.update()
            self.assertEqual(list(picker.cards), [None])
            self.assertEqual(editor.root["bg"], Colors(self.system).bg)
        self.assertEqual(collection.read_bytes(), original)
        with self.running_editor(seed=False) as editor:
            self.assertFalse(editor.appearance.themes)
            self.assertIsNone(editor.appearance.theme_id)

    def test_manager_actions_and_escape_at_large_text(self):
        with self.running_editor() as editor:
            editor.open_themes()
            picker = editor.theme_picker
            picker.window.geometry("350x550")
            picker.manage.invoke()
            manager = picker.manager
            for scale in (100, 225, 100):
                self.windows.return_value = replace(self.system, scale=scale)
                editor.apply_appearance()
                editor.root.update()
                for widget in (manager.add, manager.remove, manager.back, manager.list):
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreaterEqual(widget.winfo_x(), 0)
                    self.assertLessEqual(widget.winfo_x() + widget.winfo_width(), widget.master.winfo_width())
                self.assertGreaterEqual(manager.list.winfo_height(), 2 * editor.appearance.typeface().metrics("linespace"))
            picker.window.focus_force()
            manager.list.focus_set()
            editor.root.update()
            manager.list.event_generate("<Control-a>")
            editor.root.update()
            self.assertEqual(len(manager.list.selection()), len(editor.appearance.themes))
            manager.list.event_generate("<Escape>")
            editor.root.update()
            self.assertIsNone(picker.manager)
            self.assertIs(editor.root.focus_get(), picker.manage)
            self.assertTrue(picker.done.winfo_ismapped())

    def test_import_keeps_manual_mode_and_does_not_revive_retired_choice(self):
        store = Store(self.prefs, self.journal, set)
        store.set_theme("sample-0")
        store.save_themes(samples(2))
        self.assertEqual(store.local["appearance_theme"], SYSTEM)
        store.set_theme("manual-light")
        store.save_themes([])
        self.assertEqual(store.local["appearance_theme"], "manual-light")

    def test_replace_cancel_and_failed_save(self):
        first, second = samples(2)
        path = self.prefs.with_name("collection.json")
        path.write_text(json.dumps({"schemaVersion": 2, "themes": [dict(second, id=first["id"]), second]}))
        self.journal.write_text(json.dumps({"custom_themes": [first], "appearance_theme": first["id"]}))
        before = self.journal.read_bytes()
        with self.running_editor(seed=False) as editor, patch("theme_picker.filedialog.askopenfilenames",
                return_value=(path,)), patch.object(theme_dialogs, "askyesnocancel", side_effect=[None, True, False, True]):
            editor.open_themes()
            picker = editor.theme_picker
            picker.manage.invoke()
            manager = picker.manager
            manager.add.invoke()
            with patch("presets.atomic_write", side_effect=OSError("fixture")), patch.object(
                    theme_dialogs, "showerror") as error:
                manager.add.invoke()
                error.assert_called_once()
            self.assertEqual(self.journal.read_bytes(), before)
            self.assertEqual(len(picker.cards), 2)
            manager.add.invoke()
            self.assertEqual(len(picker.cards), 3)
            self.assertTrue(editor.appearance.theme.dark)
            manager.add.invoke()
            self.assertFalse(editor.appearance.theme.dark)
            self.assertEqual(picker.cards[first["id"]]["text"], second["name"])

    def test_switch_every_card_in_open_windows(self):
        self.prefs.write_text(json.dumps({"mpv_config_presets": json.dumps([{"name": "Demo", "text": ""}])}))
        with self.running_editor() as editor:
            root = editor.root
            self.assertIsNone(editor.appearance.theme_id)
            self.assertFalse(self.journal.exists())
            editor.open_switcher()
            sw = editor.switcher
            editor.open_page("Conf Control")
            editor.config.insert("end", "# unfinished")
            popup = str(root.tk.call("ttk::combobox::PopdownWindow", editor.default_picker))
            if root.tk.call("tk", "windowingsystem") != "wayland":
                popup += ".f.l"
            editor.theme_button.invoke()
            picker = editor.theme_picker
            root.update()
            self.assertEqual(root.title(), "JAM Plezy Companion")
            self.assertEqual(picker.window.title(), "Color themes · JAM Plezy Companion")
            self.assertEqual(list(picker.cards), [None, *editor.appearance.themes])
            self.assertTrue(picker.cards[None].master.find_withtag("selected"))
            picker.details.invoke()
            root.update()
            sw.open_key_recorder()
            style = ttk.Style(root)
            for key, theme in editor.appearance.themes.items():
                with self.subTest(theme=key):
                    picker.cards[key].invoke()
                    root.update_idletasks()
                    r = theme.roles
                    self.assertEqual(editor.appearance.theme_id, key)
                    self.assertEqual(editor.appearance.resources.dark, theme.dark)
                    self.assertTrue(editor.mode_button.instate(["!disabled"]))
                    self.assertEqual(json.loads(self.journal.read_bytes())["appearance_theme"], key)
                    self.assertEqual([k for k, b in picker.cards.items() if b.master.find_withtag("selected")], [key])
                    row = picker.cards[key].master
                    self.assertEqual([row.itemcget(i, "fill") for i in row.find_withtag("swatch")],
                                     list(theme.swatches))
                    self.assertEqual(row.itemcget("preview", "fill"), r["navigationBackground"])
                    labels = [row.itemcget(i, "text") for i in row.find_all() if row.type(i) == "text"]
                    for label in (theme.description, "Dark" if theme.dark else "Light",
                                  "Select Module", "Conf Control", "Subtitle Control", "Screenshot Sorter", "Auto Shaders"):
                        self.assertIn(label, labels)
                    for widget in (root, sw.window, sw.full, sw.compact, sw.key_recorder.window,
                                   picker.window, *editor.pages.values()):
                        self.assertEqual(widget["bg"], r["appBackground"])
                    self.assertEqual(editor.config["bg"], r["inputBackground"])
                    self.assertEqual(editor.config["fg"], r["inputText"])
                    self.assertEqual(str(root.tk.call(popup, "cget", "-background")), r["inputBackground"])
                    self.assertIn("# unfinished", editor.text())
                    self.assertEqual(str(editor.preset_tree.tag_configure("even", "background")), r["surface"])
                    self.assertEqual(str(editor.preset_tree.tag_configure("odd", "background")), r["alternateSurface"])
                    group = editor.pages["Select Module"].children["module_list"]
                    self.assertEqual(group["bg"], r["appBackground"])
                    for button in group.winfo_children():
                        face, = button.winfo_children()
                        self.assertEqual(face.itemcget("edge", "fill"), r["surface"])
                        self.assertEqual(face.itemcget("title", "fill"), editor.colors.panel_text)
                        self.assertEqual(face.itemcget("description", "fill"), editor.colors.panel_muted)
                    self.assertEqual(editor.connection["bg"], editor.colors.elevated)
                    self.assertEqual(editor.connection["fg"], editor.colors.text)
                    self.assertEqual(style.lookup("Treeview", "background", ["selected"]), r["selectedBackground"])
                    self.assertEqual(style.lookup("Treeview", "bordercolor", ["focus"]), r["focusIndicator"])
                    self.assertEqual(style.lookup("Flat.TButton", "foreground"), r["navigationText"])
                    disabled = style.lookup("Flat.TButton", "foreground", ["disabled"])
                    self.assertGreaterEqual(contrast(disabled, r["navigationBackground"]), 4.5)
                    self.assertEqual(style.lookup("Current.Tab.Flat.TButton", "bordercolor", ["focus"]), r["navigationFocus"])
                    for state, action in (("active", "Hover"), ("pressed", "Pressed")):
                        self.assertEqual(style.lookup("Accent.TButton", "background", [state]), r["primary" + action])
                        self.assertEqual(style.lookup("Accent.TButton", "foreground", [state]), r["onPrimary" + action])
            sw.finish_key_recorder(False)
            sw.set_compact(True)
            root.update()
            self.assertTrue(sw.compact.winfo_ismapped())
            self.assertEqual(sw.compact["bg"], editor.colors.bg)

    def test_mode_action_custom_restart_and_contrast(self):
        with self.running_editor() as editor:
            button = editor.mode_button
            app = editor.appearance
            for custom, theme in app.themes.items():
                editor.select_theme(custom)
                target = "light" if theme.dark else "dark"
                button.event_generate("<Enter>")
                self.assertEqual(editor.mode_hint["text"], f"Switch to {target} mode")
                # Verify the actual image, independently of the opposite action in the hint.
                image = button.icons[0]
                expected = mode_mask(image.width(), sun=not theme.dark)
                other = mode_mask(image.width(), sun=theme.dark)
                x, y = next((x, y) for y, row in enumerate(expected) for x, alpha in enumerate(row)
                            if alpha == 16 and other[y][x] == 0)
                self.assertEqual(image.get(x, y), channels(app.colors.heading))
                button.event_generate("<ButtonPress-1>", x=5, y=5)
                button.event_generate("<ButtonRelease-1>", x=5, y=5)
                self.assertIsNone(app.theme_id)
                self.assertIs(app.resources.dark, not theme.dark)
                self.assertEqual(button.icons[0].get(x, y), channels(app.colors.bg))
                opposite = "dark" if target == "light" else "light"
                self.assertEqual(button["text"], f"Switch to {opposite} mode")
                self.assertEqual(app.dark_override, None if theme.dark != self.system.dark else not theme.dark)
            editor.select_theme(None)
            button.invoke()
            editor.open_themes()
            editor.root.update()
            self.assertEqual(editor.theme_picker.note["text"], "Choose a theme to apply it immediately.")
            self.assertIn("manual", editor.theme_picker.status["text"])
            self.assertFalse(editor.theme_picker.cards[None].master.find_withtag("selected"))
            editor.theme_picker.close()
        with self.running_editor() as editor:
            app = editor.appearance
            self.assertIs(app.resources.dark, not self.system.dark)
            editor.mode_button.invoke()
            self.assertIsNone(app.dark_override)
            self.assertEqual(app.resources, self.system)
            self.assertEqual(editor.store.local["appearance_theme"], SYSTEM)
            editor.select_theme(next(iter(app.themes)))
            self.windows.return_value = replace(self.system, high_contrast=True)
            editor.apply_appearance()
            self.assertEqual(editor.mode_button["text"], "Use system default")
            editor.mode_button.invoke()
            self.assertTrue(app.resources.high_contrast)
            self.assertIsNone(app.theme_id)
            self.assertEqual(editor.store.local["appearance_theme"], SYSTEM)

    def test_restart_contrast_override_and_restore_system(self):
        first, second = list(load_themes(samples()))[:2]
        with self.running_editor() as editor:
            editor.mode_button.invoke()
            editor.select_theme(first)
            self.assertIsNone(editor.appearance.dark_override)
            editor.store.configure_switcher(opacity=65)
        with self.running_editor() as editor:
            app = editor.appearance
            self.assertEqual(app.theme_id, first)
            original = editor.root["bg"]
            editor.open_themes()
            editor.open_switcher()
            switched = replace(self.system, dark=not self.system.dark, background=self.system.foreground,
                               foreground=self.system.background, accents=self.system.accents[::-1])
            self.windows.return_value = switched
            editor.apply_appearance()
            self.assertEqual(editor.root["bg"], original)
            self.assertEqual(editor.colors.button, app.themes[first].roles["primaryAction"])
            self.windows.return_value = replace(switched, high_contrast=True, scale=150)
            editor.apply_appearance()
            self.assertEqual(editor.root["bg"], switched.system[0])
            self.assertEqual(editor.switcher.window.attributes("-alpha"), 1)
            self.assertIsNone(app.theme)
            editor.theme_picker.cards[second].invoke()
            editor.root.update_idletasks()
            self.assertTrue(editor.theme_picker.cards[second].master.find_withtag("selected"))
            self.assertEqual(editor.root["bg"], switched.system[0])
            self.windows.return_value = replace(switched, transparent=False)
            editor.apply_appearance()
            self.assertEqual(editor.root["bg"], app.themes[second].roles["appBackground"])
            self.assertEqual(editor.colors.overlay_opacity, 0)
            editor.theme_picker.cards[None].invoke()
            self.assertEqual(app.resources, self.windows.return_value)
            self.assertEqual(editor.colors.button, Colors(switched).button)
            self.assertFalse(editor.mode_button.instate(["disabled"]))
            self.windows.return_value = self.system
            editor.apply_appearance()
            self.assertEqual(editor.root["bg"], Colors(self.system).bg)
            editor.mode_button.invoke()
            editor.theme_picker.cards[None].invoke()
            self.assertEqual(app.resources, self.system)
        with self.running_editor() as editor:
            self.assertIsNone(editor.appearance.theme_id)
            self.assertEqual(editor.store.local["appearance_theme"], SYSTEM)
            self.assertEqual(editor.store.switcher_opacity, 65)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux dialog stacking")
    def test_switcher_yields_to_editor_dialogs_until_last_one_closes(self):
        with self.running_editor() as editor:
            root = editor.root
            editor.open_switcher()
            window = editor.switcher.window
            root.update()
            wayland = root.tk.call("tk", "windowingsystem") == "wayland"
            if not wayland:
                x = root.winfo_rootx() + (root.winfo_width() - window.winfo_width()) // 2
                y = root.winfo_rooty() + (root.winfo_height() - window.winfo_height()) // 2
                window.geometry(f"+{x}+{max(0, y)}")
                root.update()

            def dismiss():
                dialog = root.grab_current()
                try:
                    self.assertEqual(str(dialog.transient()), str(editor.theme_picker.window))
                    self.assertEqual(pin_changes(), [] if wayland else [False])
                    if wayland:
                        self.assertTrue(dialog.winfo_viewable())
                        return
                    hit = root.winfo_containing(dialog.winfo_rootx() + dialog.winfo_width() // 2,
                                                dialog.winfo_rooty() + dialog.winfo_height() // 2)
                    self.assertIs(hit.winfo_toplevel(), dialog)
                finally:
                    dialog.destroy()

            def pin_changes():
                # A bare X server has no window manager to report the hint back.
                return [args[1] for args, _ in attributes.call_args_list if args[0] == "-topmost"]

            with patch.object(window, "attributes", wraps=window.attributes) as attributes:
                editor.open_themes()
                root.update()
                root.after(200, dismiss)
                with patch.object(editor.store, "set_theme", side_effect=OSError("fixture")):
                    editor.select_theme(next(iter(editor.appearance.themes)))
                root.update()
                self.assertEqual(pin_changes(), [] if wayland else [False])
                editor.theme_picker.close()
                root.update()
                self.assertEqual(pin_changes(), [] if wayland else [False, True])

                self.assertIsNone(root.grab_current())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux dialog stacking")
    def test_switcher_errors_and_nested_grabs_with_hidden_editor(self):
        with self.running_editor() as editor:
            root = editor.root
            editor.open_switcher()
            switcher = editor.switcher
            root.update()
            root.withdraw()
            root.update()
            owners = []

            def dismiss():
                dialog = root.grab_current()
                owners.append(str(dialog.transient()))
                dialog.destroy()

            for compact in (False, True):
                switcher.set_compact(compact)
                root.update()
                toggle = switcher.compact_shader_toggle if compact else switcher.shader_toggle
                with patch.object(editor.store, "_save_local", side_effect=OSError("fixture")):
                    for control in toggle.master.winfo_children():
                        if isinstance(control, ttk.Checkbutton):
                            root.after(150, dismiss)
                            control.invoke()
            self.assertEqual(owners, [str(switcher.window)] * 6)
            switcher.set_compact(False)
            switcher.open_key_recorder()
            recorder = switcher.key_recorder.window
            try:
                root.tk.call(switcher.window.protocol("WM_DELETE_WINDOW"))
                self.assertTrue(switcher.window.winfo_viewable())
                root.after(150, dismiss)
                theme_dialogs.showerror("Delayed save", "Retry later.", parent=switcher.window)
                self.assertEqual(owners[-1], str(recorder))
                self.assertIs(root.grab_current(), recorder)
            finally:
                switcher.finish_key_recorder(False)
            self.assertIsNone(root.grab_current())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux dialog stacking")
    def test_unsaved_preset_prompt_is_uncovered_and_respects_each_choice(self):
        presets = [{"name": name, "text": "contrast=13"} for name in ("First", "Second")]
        self.prefs.write_text(json.dumps({"mpv_config_presets": presets}))
        with self.running_editor() as editor:
            root = editor.root
            editor.open_page("Conf Control")
            editor.select_theme(next(iter(editor.appearance.themes)))
            self.assertGreater(editor.colors.overlay_opacity, 0)
            editor.show(0)
            root.update()

            def buttons(widget):
                for child in widget.winfo_children():
                    if isinstance(child, ttk.Button):
                        yield child
                    yield from buttons(child)

            def switch(choice):
                def respond(attempt=0):
                    dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
                    # A compositor can finish mapping the prompt after the
                    # first timer fires, especially with software rendering.
                    prompt = root.grab_current()
                    if attempt < 100 and (not prompt or not prompt.winfo_viewable()):
                        root.after(30, respond, attempt + 1)
                        return
                    try:
                        self.assertEqual([w for w in dialogs if w.winfo_viewable()], [prompt])
                        self.assertEqual(prompt.title(), "Unsaved edits")
                        self.assertEqual(str(prompt.transient()), str(root))
                        button = next(b for b in buttons(prompt) if b["text"] == choice)
                        if root.tk.call("tk", "windowingsystem") == "wayland":
                            self.assertTrue(button.winfo_viewable())
                            self.assertIs(button.winfo_toplevel(), prompt)
                        else:
                            hit = root.winfo_containing(button.winfo_rootx() + button.winfo_width() // 2,
                                                        button.winfo_rooty() + button.winfo_height() // 2)
                            self.assertIs(hit, button)
                        button.invoke()
                    finally:
                        for dialog in dialogs:
                            if dialog.winfo_exists():
                                dialog.destroy()

                box = editor.preset_tree
                root.after(400 if root.tk.call("tk", "windowingsystem") == "wayland" else 150, respond)
                box.selection_set("1")
                root.update()
                self.assertIsNone(root.grab_current())
                self.assertEqual(box.selection(), (str(editor.row),))

            editor.config.insert("end", "\n# draft")
            switch("Cancel")
            self.assertEqual(editor.row, 0)
            self.assertTrue(editor.text().endswith("# draft"))
            switch("Discard")
            self.assertEqual(editor.row, 1)
            editor.show(0)
            self.assertEqual(editor.text(), "contrast=13")
            editor.config.insert("end", "\n# saved")
            switch("Save")
            self.assertEqual(editor.row, 1)
            self.assertEqual(editor.store.current["presets"][0]["text"], "contrast=13\n# saved")

    def test_themed_confirmation_and_native_fallback(self):
        with self.running_editor() as editor:
            root = editor.root
            if sys.platform == "win32":
                with patch.object(theme_dialogs.messagebox, "askyesno", return_value=True) as native:
                    self.assertTrue(theme_dialogs.askyesno("Question", "Continue?", parent=root))
                    native.assert_called_once()
            else:
                def accept():
                    dialog = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel)
                                  and w.title() == "Question")
                    dialog.event_generate("<Alt-y>")

                root.after(100, accept)
                self.assertTrue(theme_dialogs.askyesno("Question", "Continue?", parent=root))
            editor.select_theme(next(iter(editor.appearance.themes)))
            observed = []

            def cancel():
                dialog = next(w for w in root.winfo_children()
                              if isinstance(w, tk.Toplevel) and w.title() == "Question")
                try:
                    observed.append(dialog["bg"])
                    self.windows.return_value = replace(self.system, high_contrast=True)
                    editor.apply_appearance()
                    observed.append(dialog["bg"])
                finally:
                    dialog.destroy()

            root.after(100, cancel)
            expected = editor.colors.elevated
            self.assertIsNone(theme_dialogs.askyesnocancel("Question", "Save changes?", parent=root))
            self.assertEqual(observed, [expected, self.system.system[2]])
            self.assertIsNone(root.grab_current())
            self.assertFalse(any(isinstance(w, tk.Toplevel) for w in root.winfo_children()))

    def test_save_failure_and_discard_preserve_preferences(self):
        key = next(iter(load_themes(samples())))
        with self.running_editor() as editor:
            store = editor.store
            with patch.object(store, "_save_local", side_effect=OSError("fixture")), \
                    patch.object(theme_dialogs, "showerror") as error:
                editor.select_theme(key)
                error.assert_called_once()
            self.assertIsNone(editor.appearance.theme_id)
            store.configure_switcher(opacity=75)
            store.stage(store.current, dict(store.current, active="deband=yes"), "")
            pending = store.pending
            editor.select_theme(key)
            self.assertEqual(store.pending, pending)
            store.discard()
            self.assertEqual(store.local["appearance_theme"], key)
            self.assertEqual(store.switcher_opacity, 75)
            self.assertEqual(self.prefs.read_text(), "{}")
