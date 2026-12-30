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
from appearance import Colors, blend, desktop_style, channels, contrast, read_resources
from editor import Editor
from workbench import mode_mask
from presets import Store
import theme_dialogs
from theme_library import BUNDLE, SOURCE, SYSTEM, TOKENS, PaletteLibrary, load_themes, partner, read_import


class ThemeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.prefs = Path(temp.name) / "prefs.json"
        self.journal = Path(temp.name) / "journal.json"
        self.prefs.write_text("{}")
        # A removal now edits the installed file. Never point any of these
        # editors at the checkout's actual asset.
        self.installed = self.prefs.with_name("JAM Themes.json")
        self.installed.write_bytes(BUNDLE.read_bytes())
        self.defaults = json.loads(self.installed.read_bytes())["themes"]
        self.user = self.prefs.with_name("User Themes.json")
        bundle = patch("theme_library.BUNDLE", self.installed)
        bundle.start()
        self.addCleanup(bundle.stop)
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
        motion = patch("appearance.desktop_style.animations_enabled", return_value=False)
        self.motion = motion.start()
        self.addCleanup(motion.stop)

    @contextmanager
    def running_editor(self, *, seed=True):
        root = tk.Tk()
        root.withdraw()
        errors = []
        root.report_callback_exception = lambda *error: errors.append(error)
        store = Store(self.prefs, self.journal, set)
        if seed and not self.user.exists():
            self.installed.write_bytes(b'{"themes":[]}')
            self.user.write_text(json.dumps({"themes": samples()}))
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
                    self.assertEqual(list(editor.theme_picker.cards), [None, *sorted(editor.appearance.themes, key=lambda k: editor.appearance.themes[k].name.casefold())])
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
            self.assertEqual(json.loads(self.journal.read_bytes())["appearance_theme"], "theme:" + keys[-1])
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
            self.assertLessEqual(picker.window.winfo_height(), 680)
            cards = list(picker.cards.values())
            line = editor.appearance.typeface().metrics("linespace")
            for card in cards[1:]:
                self.assertEqual(len(card.master.find_withtag("swatch")), 5)
                self.assertTrue(card.master.find_withtag("sample-navigationBackground"))
            for columns in (3, 2, 1, 3):
                width = 70 + max(300, 17 * line) * columns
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
            self.assertFalse(preview.find_withtag("sample-navigationBackground"))
            self.assertFalse(preview.find_withtag("swatch"))
            self.assertTrue(picker.done.winfo_ismapped())
            self.windows.return_value = replace(self.system, scale=225)
            editor.apply_appearance()
            root.update()
            self.assertTrue(preview.find_withtag("sample-navigationBackground"))
            self.assertLess(picker.columns, 3)
            self.assertTrue(preview.find_withtag("selected"))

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

    def assert_preview(self, row, theme):
        self.assertEqual(row.itemcget("sample-navigationBackground", "fill"), theme.roles["navigationBackground"])
        for role in ("surface", "alternateSurface", "primaryAction", "secondaryAction"):
            self.assertEqual(row.itemcget(role, "fill"), theme.roles[role])
        labels = [row.itemcget(i, "text") for i in row.find_all() if row.type(i) == "text"]
        self.assertIn("Select Module", labels)
        self.assertTrue(any("Blue Hour" in label for label in labels))

    def test_appearance_fade(self):
        self.motion.return_value = True
        with self.running_editor(seed=False) as editor, patch("appearance.monotonic", return_value=10) as clock:
            app = editor.appearance
            fade = app.fade
            editor.open_themes()
            picker = editor.theme_picker
            root = editor.root
            root.update()
            key = next(iter(picker.toggles))
            other = partner(app.themes, app.themes[key])
            before = app.colors.bg
            self.assert_preview(picker.cards[key].master, app.themes[key])
            picker.toggles[key].invoke()
            self.assert_preview(picker.cards[other.id].master, other)
            self.assertIsNone(fade.job)
            self.assertEqual(root["bg"], before)
            self.assertIsNone(app.theme_id)
            picker.cards[other.id].invoke()
            self.assertEqual(app.theme_id, other.id)
            self.assertIsNotNone(fade.job)
            root.update_idletasks()
            self.assertEqual(fade.duration, .2)

            def tick(at):
                clock.return_value = at
                root.after_cancel(fade.job)
                fade.step()

            if sys.platform == "win32":
                self.assertEqual({w for w, start in fade.layers.values()}, {root, picker.window})
                layer = next(iter(fade.layers))
                with patch.object(layer, "paint", wraps=layer.paint) as paint:
                    tick(10.100)
                    self.assertAlmostEqual(paint.call_args.args[0], .75)
            else:
                self.assertEqual(root["bg"], before)
                tick(10.100)
                self.assertAlmostEqual(desktop_style.ease_out(.5), .68464, places=5)
                self.assertEqual(root["bg"], blend(before, app.colors.bg, desktop_style.ease_out(.5)))
                self.assertEqual(picker.window["bg"], root["bg"])
            editor.toggle_mode()
            self.assertEqual(app.theme_id, key)
            root.update_idletasks()
            tick(10.299)
            self.assertIsNotNone(fade.job)
            tick(10.301)
            self.assertIsNone(fade.job)
            self.assertFalse(fade.layers)
            self.assertEqual(root["bg"], app.colors.bg)
            self.assert_preview(picker.cards[key].master, app.themes[key])
            editor.select_theme(key)
            path = self.prefs.with_name("unrelated.json")
            path.write_text(json.dumps(samples(1)[0]))
            self.assertIn("Added 1", editor.import_themes([path]))
            self.assertIsNone(fade.job)
            editor.remove_theme(key)
            self.assertIsNotNone(fade.job)
            self.motion.return_value = False
            editor.apply_appearance()
            self.assertIsNone(fade.job)
            self.assertEqual(root["bg"], app.colors.bg)
            editor.toggle_mode()
            self.assertIsNone(fade.job)
            self.motion.return_value = True
            editor.reset_mode(None)
            self.assertIsNotNone(fade.job)
            self.windows.return_value = replace(self.system, high_contrast=True)
            editor.apply_appearance()
            self.assertIsNone(fade.job)
            self.assertFalse(fade.layers)
            editor.select_theme(other.id)
            self.assertIsNone(fade.job)
            self.windows.return_value = self.system
            editor.apply_appearance()
            self.assertIsNone(fade.job)
            self.assertEqual(app.theme_id, other.id)
            picker.close()
            root.withdraw()
            root.update()
            editor.reset_mode(None)
            self.assertIsNone(fade.job)

    def test_manager_export_routes(self):
        with self.running_editor(seed=False) as editor:
            editor.open_themes()
            picker = editor.theme_picker
            picker.manage.invoke()
            key = next(iter(picker.toggles))
            other = partner(editor.appearance.themes, editor.appearance.themes[key])
            folder = self.prefs.parent / "export"
            folder.mkdir()
            for kind, count in (("single", 1), ("pair", 2), ("collection", len(self.defaults))):
                target = folder / (kind + ".json")
                with patch("theme_picker.filedialog.asksaveasfilename", return_value=target):
                    picker.manager.export(None if kind == "collection" else key, kind)
                self.assertEqual(len(read_import([target])), count)
            with patch("theme_picker.filedialog.askdirectory", return_value=folder) as choose:
                picker.manager.export(key, "split")
                choose.assert_called_once()
            files = list(folder.glob("*.json"))
            self.assertEqual(len(files), 5)
            for file in files:
                data = file.read_bytes()
                self.assertEqual(json.loads(data)["Source"], SOURCE)
                self.assertEqual(data.count(b'"Source"'), 1)
            split = [f for f in files if f.stem not in ("single", "pair", "collection")]
            self.assertEqual({t["id"] for t in read_import(split)}, {key, other.id})

    def test_upgrade_previews_persistence_and_replacement(self):
        legacy = samples(3)
        self.journal.write_text(json.dumps({"custom_themes": legacy, "appearance_theme": "sample-0",
                                            "unknown": {"keep": True}}))
        original = self.journal.read_bytes()
        canonical = self.defaults
        combined = self.prefs.with_name("color-themes-v1.json")
        combined.write_text(json.dumps({"themes": legacy, "jamDefaultThemes": ["unused"]}))
        obsolete = combined.read_bytes()
        with self.running_editor(seed=False) as editor:
            app = editor.appearance
            self.assertEqual(list(app.themes), [item["id"] for item in canonical])
            self.assertIsNone(app.theme_id)
            editor.open_themes()
            picker = editor.theme_picker
            editor.root.update()
            self.assertEqual(len(picker.cards), 1 + len(canonical) // 2)
            self.assertEqual(len(picker.toggles), len(canonical) // 2)
            self.assertFalse(self.user.exists())
            names = [app.themes[k].name for k in picker.toggles]
            self.assertEqual(names, sorted(set(names)))
            key = next(iter(picker.toggles))
            other = partner(app.themes, app.themes[key]).id
            picker.toggles[key].focus_force()
            editor.root.update()
            picker.toggles[key].event_generate("<space>")
            editor.root.update()
            self.assertIn(other, picker.cards)
            self.assertIsNone(app.theme_id)
            self.assertEqual(self.journal.read_bytes(), original)
            path = self.prefs.with_name("new.json")
            path.write_text(json.dumps(legacy[1]))
            self.assertIn("Added 1", editor.import_themes([path]))
            self.assertIn(other, picker.cards)
            self.assertNotIn("sample-1", picker.toggles)
            picker.cards[other].invoke()
            self.assertEqual(app.theme_id, other)
            self.assertTrue(all(app.themes[k].dark == app.resources.dark for k in picker.toggles))
            picker.toggles[other].invoke()
            self.assertFalse(picker.cards[key].master.find_withtag("selected"))
            self.assertEqual(app.theme_id, other)
            picker.close()
            editor.mode_button.invoke()
            self.assertEqual(app.theme_id, key)
            editor.mode_button.invoke()
            self.assertEqual(app.theme_id, other)
            editor.remove_theme(key)
            editor.store.discard()
        with self.running_editor(seed=False) as editor:
            app = editor.appearance
            self.assertEqual(app.theme_id, other)
            self.assertNotIn(key, app.themes)
            self.assertIn("sample-1", app.themes)
            self.assertNotIn("sample-0", app.themes)
            self.assertEqual(editor.store.local["custom_themes"], legacy)
            self.assertEqual(editor.store.local["unknown"], {"keep": True})
            self.assertEqual(editor.store.local["legacy_appearance_theme"], "sample-0")
            editor.mode_button.invoke()
            self.assertIsNone(app.theme_id)
            self.assertIs(app.dark_override, not app.themes[other].dark)
            for event in ("<Button-3>", "<Shift-ButtonPress-1>"):
                editor.select_theme(other)
                editor.mode_button.event_generate(event)
                editor.mode_button.event_generate("<ButtonRelease-1>")
                self.assertIsNone(app.theme_id)
                self.assertIsNone(app.dark_override)

        self.assertEqual(combined.read_bytes(), obsolete)
        self.user.unlink()
        self.assertNotIn("sample-1", PaletteLibrary(self.journal).themes)
        self.assertFalse(self.user.exists())

    def test_missing_and_damaged_personal_themes(self):
        store = Store(self.prefs, self.journal, set)
        store.set_theme("theme:retired")
        store.palette.path.write_bytes(b"{")
        with self.running_editor(seed=False) as editor:
            self.assertIsNone(editor.appearance.theme_id)
            editor.open_themes()
            self.assertEqual(len(editor.appearance.themes), len(self.defaults))
            self.assertIn(None, editor.theme_picker.cards)
            self.assertTrue(editor.store.palette.warning)
            self.assertIn("Could not", editor.import_themes([BUNDLE]))
            self.assertEqual(store.palette.path.read_bytes(), b"{")

    def test_personal_theme_does_not_depend_on_installed_catalog(self):
        self.installed.unlink()
        path = self.prefs.with_name("personal.json")
        path.write_text(json.dumps({"themes": samples(2)}))
        with self.running_editor(seed=False) as editor:
            self.assertIsNone(editor.appearance.theme_id)
            self.assertFalse(editor.store.palette.warning)
            editor.open_themes()
            picker = editor.theme_picker
            editor.root.update()
            self.assertEqual(list(picker.cards), [None])
            self.assertTrue(picker.cards[None].master.find_withtag("selected"))
            picker.manage.invoke()
            with patch("theme_picker.filedialog.askopenfilenames", return_value=(path,)):
                picker.manager.add.invoke()
            picker.manager.close()
            picker.cards["sample-0"].invoke()
            self.assertFalse(self.installed.exists())
            picker.close()

        personal = self.user.read_bytes()
        replacement = json.dumps({"themes": [dict(samples(1)[0], id="other")]}).encode()
        catalog = BUNDLE.read_bytes()
        cases = [(None, 0), (b'{"themes":[]}', 0), (b"{", 0), (replacement, 1), (catalog, len(self.defaults))]

        def install(raw):
            if raw is None:
                self.installed.unlink(missing_ok=True)
            else:
                self.installed.write_bytes(raw)

        def check(editor, count):
            self.assertEqual(len(editor.appearance.themes), count + 2)
            self.assertEqual(editor.appearance.theme_id, "sample-0")
            self.assertEqual(editor.store.appearance_choice, "theme:sample-0")
            self.assertEqual(editor.root["bg"], samples(1)[0]["swatches"]["s1"])
            self.assertEqual(self.user.read_bytes(), personal)

        for index, (raw, count) in enumerate(cases):
            install(raw)
            with self.subTest(index=index), self.running_editor(seed=False) as editor:
                check(editor, count)
                following, expected = cases[(index + 1) % len(cases)]
                install(following)
                editor.open_themes()
                editor.root.update()
                check(editor, expected)
                self.assertTrue(editor.theme_picker.cards["sample-0"].master.find_withtag("selected"))
                self.assertFalse(editor.appearance.fade.job)
                self.assertEqual(self.installed.read_bytes() if self.installed.exists() else None, following)

    def test_reopen_picker_reloads_both_files_and_active_colors(self):
        items = samples(3)
        self.installed.write_text(json.dumps({"themes": items[:2]}))
        with self.running_editor(seed=False) as editor:
            editor.select_theme("sample-0")
            old = editor.root["bg"]
            items[0]["name"] = "Revised"
            items[0]["swatches"]["s1"] = "#432167"
            self.installed.write_text(json.dumps({"themes": items[:2]}))
            self.user.write_text(json.dumps({"themes": [dict(items[2], name="Aardvark")]}))
            editor.open_themes()
            picker = editor.theme_picker
            editor.root.update()
            self.assertEqual(list(picker.cards), [None, "sample-2", "sample-0", "sample-1"])
            self.assertEqual(editor.appearance.theme.name, "Revised")
            self.assertNotEqual(editor.root["bg"], old)
            self.assertEqual(editor.root["bg"], "#432167")
            picker.close()
            self.user.write_text(json.dumps({"themes": [dict(items[1], id="SAMPLE-0", name="Override")]}))
            editor.open_themes()
            self.assertEqual(editor.appearance.theme.name, "Override")
            self.assertEqual(editor.appearance.theme_id, "SAMPLE-0")
            self.assertEqual(len(editor.appearance.themes), 2)
            editor.theme_picker.close()
            self.installed.write_bytes(b'{"themes":[]}')
            self.user.unlink()
            editor.open_themes()
            editor.root.update()
            self.assertEqual(list(editor.theme_picker.cards), [None])
            self.assertIsNone(editor.appearance.theme_id)
            self.assertEqual(editor.store.appearance_choice, SYSTEM)
            self.assertTrue(editor.theme_picker.cards[None].master.find_withtag("selected"))

    def test_import_rejects_malformed_files(self):
        sample = samples(1)[0]
        path = self.prefs.with_name("colors.json")
        for raw in (b"{", b"[]", b"null", b'{"schemaVersion":2,"themes":{}}', b"\xff",
                    b'{"themes":[], "extra":{"a":1,"a":2}}', b'{"schemaVersion":2,"schemaVersion":1}',
                    b'{"themes":[], "extra":"\\ud800"}', b'{"themes":[], "collectionVersion":false}'):
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                read_import([path])
        for item in (None, {}, dict(sample, schemaVersion=2.0), dict(sample, sourceOrder=True),
                     dict(sample, pairedThemeId=" "), dict(sample, name=""), dict(sample, swatches=[]),
                     dict(sample, swatches={"s1": "invalid"}), dict(sample, id=sample["id"].upper()),
                     dict(sample, roles={**sample["roles"], "inputText": "absent"}),
                     dict(sample, treatments={"scrimOpacity": 2}), dict(sample, scrimOpacity=False)):
            existing = sample if item and item.get("id") == "SAMPLE-0" else dict(sample, id="x")
            path.write_text(json.dumps({"schemaVersion": 2, "themes": [existing, item]}))
            with self.assertRaises(ValueError):
                read_import([path])
        for bad in ("-1e-999", "1.00000000000000001"):
            path.write_text(json.dumps(sample).replace("0.45", bad))
            with self.assertRaises(ValueError):
                read_import([path])

    def test_manage_import_restart_and_remove(self):
        first, second = samples(2)
        single, collection = [self.prefs.with_name(name) for name in ("one.json", "pair.json")]
        single.write_text(json.dumps(first), encoding="utf-8-sig")
        collection.write_text(json.dumps({"themes": [dict(first, id="SAMPLE-0"), second]}))
        original = collection.read_bytes()
        with self.running_editor(seed=False) as editor:
            editor.open_themes()
            picker = editor.theme_picker
            picker.manage.invoke()
            manager = picker.manager
            editor.root.update()
            with patch("theme_picker.filedialog.askopenfilenames", return_value=(single, collection)):
                manager.add.invoke()
            self.assertEqual(len(manager.requests), len(self.defaults) + 2)
            self.assertIn("Skipped 1", manager.status["text"])
            self.assertIsNone(editor.appearance.theme_id)
            manager.back.invoke()
            editor.root.update()
            picker.cards[first["id"]].invoke()
            editor.store.discard()
        single.unlink()
        with self.running_editor(seed=False) as editor:
            self.assertEqual(editor.appearance.theme_id, first["id"])
            editor.open_themes()
            picker = editor.theme_picker
            picker.manage.invoke()
            manager = picker.manager
            editor.root.update()
            manager.requests[first["id"]].invoke()
            manager.cancel.invoke()
            self.assertEqual(len(manager.requests), len(self.defaults) + 2)
            manager.requests[first["id"]].invoke()
            manager.remove.invoke()
            self.assertIsNone(editor.appearance.theme_id)
            self.assertEqual(editor.store.local["appearance_theme"], SYSTEM)
            manager.back.invoke()
            editor.root.update()
            self.assertNotIn(first["id"], picker.cards)
            self.assertEqual(editor.root["bg"], Colors(self.system).bg)
        self.assertEqual(collection.read_bytes(), original)
        with self.running_editor(seed=False) as editor:
            self.assertEqual(len(editor.appearance.themes), len(self.defaults) + 1)
            self.assertIsNone(editor.appearance.theme_id)

    def test_manager_actions_and_escape_at_large_text(self):
        with self.running_editor() as editor:
            editor.open_themes()
            picker = editor.theme_picker
            picker.manage.invoke()
            manager = picker.manager
            for scale in (100, 225, 100):
                self.windows.return_value = replace(self.system, scale=scale)
                editor.apply_appearance()
                editor.root.update()
                for widget in (manager.add, manager.back):
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreaterEqual(widget.winfo_x(), 0)
                    self.assertLessEqual(widget.winfo_x() + widget.winfo_width(), widget.master.winfo_width())
            manager.window.focus_force()
            editor.root.update()
            manager.window.event_generate("<Escape>")
            editor.root.update()
            self.assertIsNone(picker.manager)
            self.assert_focus_returned(picker.manage)
            self.assertTrue(picker.done.winfo_ismapped())

    def test_export_metadata_and_conflicts(self):
        library = PaletteLibrary(self.journal)
        first, second = samples(2)
        first.update(id="manual-light", pairedThemeId="PARTNER", name="Example", description="",
                     treatments={"hover": "old", "scrimOpacity": 0, "more": {"Source": "custom"}})
        second.update(id="partner", pairedThemeId="Manual-light", name="Example", scrimOpacity=.48)
        path = self.prefs.with_name("example.json")
        path.write_text(json.dumps({"themes": [first, second], "Source": "old", "outside": 3}))
        library.personal.document["extra"] = {"Source": "keep"}
        library.add([path])
        self.assertIn("Skipped 2", library.add([path]))
        self.assertEqual(library.themes["manual-light"].scrim_opacity, 0)
        self.assertEqual(library.themes["partner"].scrim_opacity, .48)
        self.assertEqual(json.loads(library.path.read_bytes())["Source"], SOURCE)
        library = PaletteLibrary(self.journal)
        for kind, count in (("single", 1), ("pair", 2), ("collection", len(self.defaults) + 2), ("split", 1)):
            target = path.parent if kind == "split" else path.with_name(kind + ".json")
            files = library.export(target, "manual-light", kind)
            if kind == "split":
                self.assertEqual([f.name for f in files], ["Example Light.json", "Example Dark.json"])
                self.assertEqual(len(read_import(files)), 2)
            for file in files:
                content = json.loads(file.read_bytes())
                self.assertEqual(content["Source"], SOURCE)
                self.assertEqual(content["extra"], {"Source": "keep"})
                self.assertNotIn("outside", content)
                self.assertEqual(len(content["themes"]), count)
                if kind == "pair":
                    light, dark = content["themes"]
                    self.assertEqual(light["appearance"], "light")
                    self.assertNotIn("scrimOpacity", light)
                    self.assertNotIn("description", dark)
                    self.assertEqual(dark["treatments"], {"more": {"Source": "custom"}})
                    self.assertEqual(dark["pairedThemeId"], "PARTNER")
                    self.assertEqual(dark["scrimOpacity"], 0)
            with self.assertRaises(FileExistsError):
                library.export(target, "manual-light", kind)
        files[0].unlink()
        with self.assertRaises(FileExistsError):
            library.export(path.parent, "manual-light", "split")
        self.assertFalse(files[0].exists())
        library.path.write_bytes(b"{}")
        with self.assertRaises(OSError):
            library.remove("partner")
        self.assertIn("partner", library.themes)
        self.assertEqual(library.path.read_bytes(), b"{}")

    def test_empty_library_and_invalid_links(self):
        self.installed.write_bytes(b'{"themes":[]}')
        self.assertFalse(PaletteLibrary(self.journal).themes)
        first, second = samples(2)
        first.update(pairedThemeId=second["id"])
        for other in (second, dict(second, appearance="dark", pairedThemeId=first["id"])):
            themes = load_themes([first, other])
            self.assertIsNone(partner(themes, themes[first["id"]]))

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
            self.assertEqual(list(picker.cards), [None, *sorted(editor.appearance.themes, key=lambda k: editor.appearance.themes[k].name.casefold())])
            self.assertTrue(picker.cards[None].master.find_withtag("selected"))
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
                    self.assertEqual(json.loads(self.journal.read_bytes())["appearance_theme"], "theme:" + key)
                    self.assertEqual([k for k, b in picker.cards.items() if b.master.find_withtag("selected")], [key])
                    row = picker.cards[key].master
                    self.assertEqual([row.itemcget(i, "fill") for i in row.find_withtag("swatch")],
                                     list(theme.swatches))
                    self.assert_preview(row, theme)
                    labels = [row.itemcget(i, "text") for i in row.find_all() if row.type(i) == "text"]
                    for label in (theme.description, "Dark" if theme.dark else "Light",
                                  "Conf Control", "Auto Shaders", "Subtitle Control",
                                  "Per-Show Settings", "Screenshot Sorter", "Open"):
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
                self.assertIn(f"Switch to {target} mode", editor.mode_hint["text"])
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
                self.assertIs(app.dark_override, not theme.dark)
            editor.select_theme(None)
            button.invoke()
            editor.open_themes()
            editor.root.update()
            self.assertIn("System Default", editor.theme_picker.note["text"])
            self.assertIn("mode", editor.theme_picker.status["text"])
            self.assertFalse(editor.theme_picker.cards[None].master.find_withtag("selected"))
            editor.theme_picker.close()
        with self.running_editor() as editor:
            app = editor.appearance
            self.assertIs(app.resources.dark, not self.system.dark)
            editor.mode_button.event_generate("<Button-3>")
            self.assertIsNone(app.dark_override)
            self.assertEqual(app.resources, self.system)
            self.assertEqual(editor.store.local["appearance_theme"], SYSTEM)
            editor.select_theme(next(iter(app.themes)))
            self.windows.return_value = replace(self.system, high_contrast=True)
            editor.apply_appearance()
            editor.mode_button.event_generate("<Button-3>")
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
            self.assertEqual(store.local["appearance_theme"], "theme:" + key)
            self.assertEqual(store.switcher_opacity, 75)
            self.assertEqual(self.prefs.read_text(), "{}")
