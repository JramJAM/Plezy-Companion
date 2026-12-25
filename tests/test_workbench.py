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
from theme_dialogs import show_license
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

    def test_sidebar_margin_and_license(self):
        root, sidebar = self.root, self.editor.sidebar
        body = sidebar.viewport.body
        original = (Path(__file__).resolve().parents[1] / "LICENSE").read_bytes()
        self.editor.open_page("Conf Control")
        self.editor.config.insert("end", "\n# draft")
        for index, close in enumerate(("button", "escape", "system")):
            if index:
                sidebar.toggle.invoke()
            root.update()
            x, y, size = sidebar.click.bounds()
            self.assertEqual(size, round(root.winfo_fpixels("1i") / 12))
            for dx in (0, size - 1):
                for dy in (0, size - 1):
                    self.assertIs(root.winfo_containing(x + dx, y + dy), body)
            point = dict(x=x - body.winfo_rootx() + size // 2, y=y - body.winfo_rooty() + size // 2)
            prior = body.winfo_geometry()
            body.event_generate("<ButtonPress-1>", state=1, **point)
            body.event_generate("<ButtonRelease-1>", state=257, **point)
            root.update()
            dialog = root.children["license"]
            self.assertIs(root.grab_current(), dialog)
            self.assertEqual(str(dialog.transient()), str(root))
            self.assertTrue(all(dialog.resizable()))
            self.assertIn(root.title(), dialog.title())
            show_license(root)
            self.assertIs(root.children["license"], dialog)
            text = dialog.nametowidget("body.terms")
            self.assertEqual(text["wrap"], "word")
            self.assertEqual(text.yview()[0], 0)
            text.insert("1.0", "ignored")
            self.assertEqual(text.get("1.0", "end-1c").encode(), original)
            text.tag_add("sel", "1.0", "1.end")
            self.assertTrue(text.tag_ranges("sel"))
            text.yview_moveto(1)
            self.assertGreater(text.yview()[0], 0)
            if close == "button":
                dialog.children["close"].invoke()
            elif close == "escape":
                text.focus_force()
                root.update()
                text.event_generate("<Escape>")
            else:
                root.tk.call(dialog.protocol("WM_DELETE_WINDOW"))
            root.update()
            self.assertIsNone(root.grab_current())
            self.assertNotIn("license", root.children)
            self.assertEqual(prior, body.winfo_geometry())
            self.assertTrue(self.editor.text().endswith("# draft"))

    def test_sidebar_margin_cancellations(self):
        root, sidebar = self.root, self.editor.sidebar
        body = sidebar.viewport.body
        root.focus_force()
        root.update()
        x, y, size = sidebar.click.bounds()
        x, y = x - body.winfo_rootx(), y - body.winfo_rooty()

        def press(state=1, offset=0, button=1):
            body.event_generate(f"<ButtonPress-{button}>", x=x + offset, y=y, state=state)

        def release(state=1, offset=0, button=1):
            body.event_generate(f"<ButtonRelease-{button}>", x=x + offset, y=y, state=state | 0x100)
            self.assertNotIn("license", root.children)
            self.assertIsNone(root.grab_current())

        for state in (0, 5, 65, 129, 0x20001, 0x201):
            press(state)
            release()
            press()
            release(state)
        for button in (2, 3):
            press(button=button)
            release(button=button)
        press(offset=size)
        release()
        press()
        release(offset=size)
        for event in ("<KeyRelease-Shift_L>", "<KeyPress-Control_L>", "<FocusOut>", "<Unmap>"):
            press()
            self.assertIs(root.grab_current(), body)
            target = body if event == "<Unmap>" else root
            target.event_generate(event)
            release()
        for offset in (size - 1, size):
            press()
            body.event_generate("<Motion>", x=x + offset, y=y, state=257)
            body.event_generate("<Motion>", x=x, y=y, state=257)
            release()
        press()
        body.event_generate("<Leave>", x=-1, y=0)
        body.event_generate("<Enter>")
        release()
        press()
        body.grab_release()
        release()
        root.geometry("550x320")
        root.update()
        sidebar.viewport.canvas.yview_moveto(1)
        root.update()
        self.assertEqual(sidebar.click.bounds(), (root.winfo_rootx(), root.winfo_rooty(), size))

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
        self.assertEqual(tree.set("0", "active"), "● Active")
        self.assertEqual(tree.set("1", "active"), "")
        tree.focus_force()
        self.root.update()
        tree.event_generate("<Return>")
        self.root.update()
        self.assertEqual(editor.active_index(), 1)
        self.assertEqual(tree.selection(), ("1",))
        self.assertNotIn("Second", editor.playback_status)

    def test_sidebar_settings_persist_across_navigation_and_reload(self):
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
            self.assertEqual(editor.tab_marks[name]["bg"], editor.colors.navigation_edge)
        self.assertTrue(editor.dirty())
        reopened = Store(self.prefs, self.journal, set)
        self.assertEqual(reopened.launch_options, dict.fromkeys(LAUNCH_OPTIONS, True))

    def test_sidebar_order_collapse_and_commands(self):
        e = self.editor
        self.assertEqual(self.root.minsize(), (550, 320))
        self.assertFalse(e.sidebar.collapsed)
        self.root.geometry("1350x720")
        e.open_page("Conf Control")
        self.root.update()
        e.config.insert("end", "\n# draft")
        initial = e.config.winfo_width()
        side_width = e.sidebar.viewport.shell.winfo_width()
        for collapsed in (False, True, False):
            if collapsed != e.sidebar.collapsed:
                e.sidebar.toggle.invoke()
                self.root.update()
            self.assertEqual(e.sidebar.collapsed, collapsed)
            self.assertEqual(e.sidebar.toggle["text"], "Expand sidebar" if collapsed else "Collapse sidebar")
            self.assertTrue(e.text().endswith("# draft"))
            self.assertEqual(e.heading["text"], e.page)
            self.assertEqual(e.config.winfo_width() - initial, side_width - e.sidebar.viewport.shell.winfo_width())
            if collapsed:
                self.assertGreater(e.config.winfo_width(), initial + 100)
            for button in e.sidebar.buttons:
                self.assertEqual(str(button["compound"]), "image" if collapsed else "left")
                self.assertTrue(button["text"])
                self.assertTrue(button["image"])
                self.assertTrue(button.winfo_ismapped())
            actions = (e.switcher_button, e.reload_button, e.launch_button, e.startup_button, e.live_button)
            for previous, current in zip(actions, actions[1:]):
                if current is e.launch_button and not collapsed:
                    self.assertEqual(current.winfo_y(), previous.winfo_y())
                    self.assertGreaterEqual(current.winfo_x(), previous.winfo_x() + previous.winfo_width())
                else:
                    self.assertGreaterEqual(current.winfo_y(), previous.winfo_y() + previous.winfo_height())
            self.assertIs(e.reload_button.tk_focusNext(), e.startup_button)  # Launch is disabled in fixtures.
            self.assertIs(e.startup_button.tk_focusNext(), e.live_button)
        e.show(0)
        self.root.geometry("550x320")
        self.root.update()
        self.assertEqual(self.root.winfo_height(), 320)
        self.assertTrue(e.sidebar.viewport.vertical.winfo_ismapped())
        e.live_button.focus_force()
        self.root.update()
        self.assertGreater(e.sidebar.viewport.canvas.yview()[0], 0)
        e.live_button.invoke()
        self.assertTrue(e.player.enabled(e.document["active"]))
        self.assertEqual(e.live_button["text"], "Disable live switching")
        e.live_button.invoke()
        self.assertFalse(e.player.enabled(e.document["active"]))
        e.error = "Fixture error"
        e.reload_button.invoke()
        self.assertFalse(e.error)
        self.assertIn("Plezy is closed", e.playback_status)
        self.assertIn("Plezy", e.connection["text"])

    def test_rail_keeps_commands_and_focus_labels_through_theme_changes(self):
        e = self.editor
        e.sidebar.toggle.focus_force()
        e.sidebar.toggle.invoke()
        self.root.update()
        for name, button in e.navigation.items():
            button.focus_force()
            self.root.update()
            self.assertTrue(e.mode_hint.winfo_ismapped())
            self.assertEqual(e.mode_hint["text"], name)
            button.invoke()
            self.assertEqual(e.page, name)
        e.mode_button.invoke()
        self.root.update()
        self.assertTrue(e.sidebar.collapsed)
        self.assertEqual(str(e.switcher_button["compound"]), "image")
        e.switcher_button.invoke()
        self.root.update()
        self.assertTrue(e.switcher.window.winfo_ismapped())
        e.sidebar.toggle.invoke()
        self.root.update()
        self.assertFalse(e.sidebar.collapsed)
        self.assertEqual(str(e.switcher_button["compound"]), "left")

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
            self.assertEqual(e.connection["text"], "Playback: Sample series | Preset: First")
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

    def test_header_and_switchers_track_confirmed_shader_across_polls(self):
        e = self.editor
        self.root.after_cancel(e.tick_job)
        e.tick_job = None
        e.live_task.result(timeout=3)
        e.pids = {42}
        e.document["active"] = e.store.disk["active"] = e.player.decorate("contrast=5", True)
        e.store.save_auto_shaders({"enabled": True, "middle": "NVScaler", "high": "ArtCNN C4F16"})
        e.shader_view.enabled.set(True)
        pipe = ShaderPipe()
        pipe.props["media-title"] = "Episode one"
        e.player.pipe = pipe
        e.open_switcher()
        sw = e.switcher

        def check(title, shader=""):
            self.assertEqual(e.connection["text"], f"Playback: {title} | Preset: First"
                             + (f" | Shader: {shader}" if shader else ""))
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
            e.open_page("Auto Shaders")
            self.assertEqual(e.shader_view.active_band, "middle")
            self.assertEqual(e.shader_view.rows["middle"][0]["bg"], e.colors.highlight)
            e.playing_show = ("series", "Sample series")
            e.update_status()
            self.assertEqual(e.connection["text"], "Playback: Sample series | Preset: First | Shader: NVScaler")
            self.assertEqual(sw.status["text"], "Sample series  ·  NVScaler")
            sw.set_compact(True)
            # Each refresh consumes the previous poll and starts the next one.
            pipe.props.update({"playlist/0/id": 2, "media-title": "Episode two", "file-size": 30000000})
            refresh("Episode one", "NVScaler")
            self.assertEqual(e.shader_view.active_band, "middle")
            refresh("Episode two")
            self.assertIsNone(e.shader_view.active_band)
            refresh("Episode two", "ArtCNN C4F16")
            self.assertEqual(e.shader_view.active_band, "high")
            self.assertEqual(e.shader_view.rows["middle"][0]["bg"], e.colors.bg)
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
            e.shader_view.enabled.set(False)
            e.update_status()
            self.assertIsNone(e.shader_view.active_band)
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
            self.assertLessEqual(label.winfo_x() + label.winfo_width(), label.master.winfo_width())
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
        self.assertEqual(label["bg"], e.colors.bg)
        self.assertEqual(label["fg"], e.colors.text)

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
