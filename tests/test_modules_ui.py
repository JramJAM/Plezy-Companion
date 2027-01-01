# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check Workbench controls with temporary profiles and no player."""
from pathlib import Path
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from theme_samples import samples
from editor import Editor
from live import Playback
from presets import Store
from theme_library import load_themes


class ModuleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        prefs = Path(folder.name) / "prefs.json"
        prefs.write_text("{}")
        self.open_editor(prefs)

    def open_editor(self, prefs):
        self.store = Store(prefs, prefs.with_name("changes.json"), set)
        self.root = tk.Tk()
        self.root.withdraw()
        self.editor = Editor(self.root, self.store, None, fixture=True)
        self.addCleanup(self.editor.pool.shutdown)
        self.addCleanup(self.editor.close)
        self.root.update()

    def open_video(self, playback):
        editor = self.editor
        # Keep the fixture's normal closed-player poll from replacing the simulated video.
        self.root.after_cancel(editor.tick_job)
        editor.tick_job = None
        editor.pids = {42}
        self.store.disk["active"] = editor.document["active"] = editor.player.line
        editor.playing_video = playback
        editor.shortcut_video_active = True
        editor.open_page("Subtitle Control")
        editor.refresh_subtitles()
        self.root.deiconify()
        self.root.update()
        self.assertFalse(editor.global_override.get())
        self.assertTrue(editor.subtitle_save.instate(["!disabled"]))

    def click(self, button):
        self.assertTrue(button.winfo_ismapped())
        x, y = button.winfo_width() // 2, button.winfo_height() // 2
        button.event_generate("<ButtonPress-1>", x=x, y=y)
        button.event_generate("<ButtonRelease-1>", x=x, y=y)
        self.root.update()

    def submit_subtitles(self, button, playback):
        editor = self.editor
        with patch.object(editor, "poll_live"), patch.object(
                editor.player, "current_playback", return_value=playback) as check:
            self.click(button)
            deadline = time.monotonic() + 4
            while editor.checks and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
            self.assertFalse(editor.checks)
            check.assert_called_once_with({42})

    def test_movie_position_click_size_drag_and_reset(self):
        editor = self.editor
        movie = Playback("a" * 64, "token")
        self.open_video(movie)
        self.click(editor.subtitle_position.faces[1])
        scale = editor.subtitle_size
        x, y = scale.coords()
        target, _ = scale.coords(135)
        track, = scale.winfo_children()
        track.event_generate("<ButtonPress-1>", x=x - track.winfo_x(), y=y)
        track.event_generate("<B1-Motion>", x=target - track.winfo_x(), y=y)
        track.event_generate("<ButtonRelease-1>", x=target - track.winfo_x(), y=y)
        self.root.update()
        settings = {"position": "center", "size": 135}
        self.assertEqual(editor.subtitle_controls(), settings)
        self.submit_subtitles(editor.subtitle_save, movie)
        self.assertEqual(self.store.video_subtitles, {movie.key: settings})
        self.assertEqual(self.store.subtitles, {})
        self.assertEqual(self.store.global_subtitles, {})
        self.submit_subtitles(editor.subtitle_reset, movie)
        self.assertEqual(self.store.video_subtitles, {})
        self.assertEqual(editor.subtitle_controls(), {"position": "bottom", "size": 100})

    def test_temporary_video_never_writes_a_profile_override(self):
        editor = self.editor
        temporary = Playback(None, "token")
        self.open_video(temporary)
        self.click(editor.subtitle_position.buttons[2])
        self.submit_subtitles(editor.subtitle_save, temporary)
        self.assertTrue(editor.subtitle_reset.instate(["!disabled"]))
        self.assertEqual(editor.subtitle_controls()["position"], "top")
        self.assertFalse(self.store.journal.exists())
        self.submit_subtitles(editor.subtitle_reset, temporary)
        self.assertEqual(editor.subtitle_controls()["position"], "bottom")
        self.assertFalse(self.store.journal.exists())

    def test_changed_movie_rejects_pending_apply(self):
        self.open_video(Playback("a" * 64, "original"))
        self.click(self.editor.subtitle_position.buttons[2])
        self.submit_subtitles(self.editor.subtitle_save, Playback("b" * 64, "next"))
        self.assertTrue(self.editor.error)
        self.assertFalse(self.store.journal.exists())

    def test_position_buttons_and_scope(self):
        editor = self.editor
        editor.open_page("Subtitle Control")
        selector = editor.subtitle_position
        self.assertTrue(all(button.instate(["disabled"]) for button in selector.buttons))
        editor.global_override.set(True)
        editor.toggle_global_subtitles()
        selector.buttons[1].invoke()
        editor.subtitle_size.set(125)
        editor.appearance.themes = load_themes(samples(1))
        editor.select_theme("sample-0")
        self.assertEqual(editor.subtitle_controls(), {"position": "center", "size": 125})
        self.assertTrue(selector.buttons[1].instate(["selected"]))
        editor.subtitle_save.invoke()
        self.assertEqual(self.store.global_subtitles["settings"], editor.subtitle_controls())
        editor.global_override.set(False)
        editor.toggle_global_subtitles()
        self.assertTrue(editor.subtitle_save.instate(["disabled"]))

    def show_scope(self):
        self.editor.open_page("Subtitle Control")
        self.root.geometry("1400x760")
        self.root.deiconify()
        self.root.update()
        return self.editor.scope_divider

    def drag_scope(self, distance):
        handle = self.editor.scope_divider.handle
        x, y = handle.winfo_width() // 2, handle.winfo_height() // 2
        destination = handle.winfo_rootx() + x + distance
        handle.event_generate("<ButtonPress-1>", x=x, y=y)
        handle.event_generate("<B1-Motion>", x=x + distance, y=y)
        self.root.update()
        # The handle has moved under the pointer since the motion event.
        handle.event_generate("<ButtonRelease-1>", x=destination - handle.winfo_rootx(), y=y)
        self.root.update()

    def assert_scope_readable(self):
        editor = self.editor
        divider = editor.scope_divider
        checkbox = next(w for w in divider.scope.winfo_children() if isinstance(w, ttk.Checkbutton))
        for control in (checkbox, divider.controls, *editor.subtitle_position.buttons,
                        editor.subtitle_size, editor.subtitle_save, editor.subtitle_reset):
            self.assertTrue(control.winfo_ismapped(), control)
            self.assertGreaterEqual(control.winfo_width(), control.winfo_reqwidth(), control)
        for label in (editor.subtitle_hint, editor.subtitle_status):
            self.assertGreaterEqual(label.winfo_height(), label.winfo_reqheight(), label)
        return checkbox

    def test_scope_drag_limits_keep_controls_readable(self):
        divider = self.show_scope()
        checkbox = self.assert_scope_readable()
        compact = checkbox.winfo_reqwidth() + 2 * int(divider.scope["padx"])
        self.assertEqual(divider.scope.winfo_width(), compact)
        self.assertIsNone(self.store.scope_width)
        self.drag_scope(-3000)
        self.assertGreater(divider.scope.winfo_width(), compact)
        self.assertEqual(self.store.scope_width, divider.scope.winfo_width())
        self.assert_scope_readable()
        self.drag_scope(3000)
        self.assertEqual(divider.scope.winfo_width(), compact)
        self.assertIsNone(self.store.scope_width)
        self.assert_scope_readable()

    def test_scope_width_survives_resize_and_reopen_until_end(self):
        # Exercise a small desktop even when the host can show the full 1400px.
        self.root.maxsize(1024, 768)
        divider = self.show_scope()
        compact = divider.scope.winfo_width()
        self.drag_scope(-220)
        preferred = self.store.scope_width
        self.assertEqual(preferred, compact + 220)
        self.root.geometry("590x420")
        self.root.update()
        self.assertLess(divider.scope.winfo_width(), preferred)
        self.assert_scope_readable()
        self.assertEqual(self.store.scope_width, preferred)
        self.editor.close()
        self.open_editor(self.store.preferences)
        self.root.maxsize(1024, 768)
        divider = self.show_scope()
        self.assertEqual(divider.scope.winfo_width(), preferred)
        divider.handle.focus_force()
        self.root.update()
        divider.handle.event_generate("<End>")
        self.root.update()
        self.assertEqual(divider.scope.winfo_width(), compact)
        self.assertIsNone(Store(self.store.preferences, self.store.journal, set).scope_width)
        self.assert_scope_readable()

    def test_series_inspector_tracks_search_and_selection(self):
        self.store.remember_titles({"one": "Demo One", "two": "Demo Two"})
        self.editor.open_page("Per-Show Settings")
        library = self.editor.show_library
        library.search.set("two")
        self.assertEqual(library.title["text"], "Demo Two")
        library.position.set("Middle")
        library.size.set(110)
        library.buttons[2].invoke()
        self.assertEqual(self.store.subtitles["two"], {"position": "center", "size": 110})
        library.search.set("missing")
        self.assertEqual(library.title["text"], "No show selected")
        self.assertTrue(all(button.instate(["disabled"]) for button in library.buttons))

    def test_shader_saving_button_is_independent(self):
        view = self.editor.shader_view
        self.store.preferences.write_bytes(b'{"shader_preset_scope":"library"}')
        with patch("shader_view.theme_dialogs.showinfo") as info:
            view.stop_saving.invoke()
            self.assertIn("now", info.call_args.args[1])
            view.stop_saving.invoke()
            self.assertIn("already", info.call_args.args[1])
        self.assertFalse(view.enabled.get())
        self.assertEqual(self.store.preferences.read_bytes(), b'{"shader_preset_scope":"off"}')
        with patch("shader_view.theme_dialogs.showerror") as error:
            with patch.object(self.store, "is_running", return_value=True):
                view.stop_saving.invoke()
            self.assertIn("Close Plezy", error.call_args.args[1])
            with patch.object(self.store, "stop_remembering_shaders", side_effect=OSError):
                view.stop_saving.invoke()
            self.assertIn("Could not confirm", error.call_args.args[1])

    def test_global_shader_rules_save_reopen_and_invalid_cutoffs(self):
        self.editor.open_page("Auto Shaders")
        view = self.editor.shader_view
        self.assertFalse(view.enabled.get())
        self.root.deiconify()
        self.root.update()
        def visible_labels(widget):
            for child in widget.winfo_children():
                if child.winfo_ismapped():
                    if isinstance(child, tk.Label):
                        yield child["text"]
                    yield from visible_labels(child)

        labels = list(visible_labels(self.editor.pages["Auto Shaders"]))
        self.assertTrue(view.stop_saving.winfo_ismapped())
        warning = view.stop_saving.master.winfo_children()[0]
        self.assertIn("conflict", warning["text"])
        self.assertTrue(any("in-player shader selector" in label and "different preset or Off" in label
                            for label in labels))
        self.assertTrue(any("Remember Player Changes" in label and "Shader Preset" in label for label in labels))
        self.assertFalse(view.enabled.get())
        self.assertEqual([x.get() for x in view.cutoffs], ["10", "20", "30"])
        self.assertEqual([picker.get() for picker in view.pickers.values()], ["Keep Plezy setting"] * 4)
        for band, shader in zip(view.pickers, ("Anime4K Fast A", "NVScaler", "Off", "ArtCNN C4F16")):
            view.pickers[band].set(shader)
            view.pickers[band].event_generate("<<ComboboxSelected>>")
        view.cutoffs[0].set("8.5")
        view.cutoffs[2].set("45.5")
        view.toggle.invoke()
        self.assertEqual(self.store.preferences.read_text(), "{}")
        with self.assertRaises(OSError):
            self.store.save_auto_shaders({"high": "unavailable preset"})
        saved = Store(self.store.preferences, self.store.journal, set).auto_shaders
        self.assertEqual(saved, dict(enabled=True, lower=8.5, upper=20, low="Anime4K Fast A",
                                     middle="NVScaler", high="Off", gigas="ArtCNN C4F16", gigas_cutoff=45.5))
        with patch("shader_view.theme_dialogs.showerror") as error:
            view.cutoffs[1].set("8.5")
            view.save_button.invoke()
            error.assert_called_once()
            self.assertEqual(self.store.auto_shaders, saved)
            view.toggle.invoke()
            self.assertFalse(self.store.auto_shaders["enabled"])
            self.assertEqual(self.store.auto_shaders["upper"], 20)
            view.cutoffs[1].set("25")
            with patch.object(self.store, "save_auto_shaders", side_effect=OSError):
                view.toggle.invoke()
            self.assertFalse(view.enabled.get())

    def test_shader_toggles_share_state_validation_and_storage(self):
        editor = self.editor
        editor.open_page("Auto Shaders")
        self.root.deiconify()
        editor.open_switcher()
        sw, view = editor.switcher, editor.shader_view
        controls = (view.toggle, sw.shader_toggle, sw.compact_shader_toggle)

        def check(enabled):
            for control in controls:
                self.assertEqual(control.instate(["selected"]), enabled)
            saved = Store(self.store.preferences, self.store.journal, set).auto_shaders
            self.assertEqual(saved["enabled"], enabled)
            self.assertEqual(saved["gigas_cutoff"], 35)

        view.cutoffs[2].set("35")
        for i, control in enumerate(controls * 2):
            sw.set_compact(control is sw.compact_shader_toggle)
            self.root.update()
            self.assertTrue(control.winfo_ismapped())
            if control is not view.toggle:
                for other in control.master.grid_slaves(column=0):
                    self.assertLess(other.winfo_x() + other.winfo_width(), control.winfo_x())
                self.assertLessEqual(control.winfo_x() + control.winfo_reqwidth(), control.master.winfo_width())
            with patch.object(editor, "poll_live") as poll:
                control.invoke()
                poll.assert_called_once()
            check(i % 2 == 0)

        editor.open_page("Select Module")
        with patch("shader_view.theme_dialogs.showerror") as error:
            view.cutoffs[2].set("5")
            sw.compact_shader_toggle.invoke()
            self.assertIs(error.call_args.kwargs["parent"], sw.window)
            check(False)
            view.cutoffs[2].set("35")
            sw.compact_shader_toggle.invoke()
            check(True)
            sw.set_compact(False)
            with patch.object(self.store, "save_auto_shaders", side_effect=OSError):
                sw.shader_toggle.invoke()
            self.assertEqual(error.call_count, 2)
            check(True)
        self.assertEqual(self.store.preferences.read_text(), "{}")

    def test_module_cards_navigation_and_startup_commands(self):
        editor = self.editor
        modules = ["Conf Control", "Auto Shaders", "Subtitle Control", "Per-Show Settings", "Screenshot Sorter"]
        self.assertEqual(list(editor.navigation), ["Select Module", *modules])
        editor.navigation["Select Module"].invoke()
        self.assertEqual(set(editor.launch_vars),
                         {"auto_launch", "open_switcher", "minimize_editor", "start_screenshot_watching"})
        self.assertEqual(editor.startup_menu.index("end") + 1, len(editor.launch_vars))
        home = editor.pages["Select Module"]
        self.root.deiconify()
        self.root.update()
        tabs = [editor.navigation[name] for name in modules]
        for left, right in zip(tabs, tabs[1:]):
            self.assertLessEqual(left.winfo_rootx() + left.winfo_width(), right.winfo_rootx())
        group = home.children["module_list"]
        heading = editor.titles["Select Module"]
        self.assertEqual(heading["text"], "Select Module")
        self.assertLess(heading.winfo_rooty() + heading.winfo_height(), group.winfo_rooty())
        buttons = group.winfo_children()
        self.assertEqual([button["text"] for button in buttons], modules)
        for index, button in enumerate(buttons):
            face, = button.winfo_children()
            self.assertEqual(face.itemcget("title", "text"), modules[index])
            self.assertTrue(face.itemcget("description", "text"))
            face.event_generate("<Enter>")
            self.assertEqual(float(face.itemcget("edge", "width")), 2)
            face.event_generate("<Leave>")
            self.click(face)
            self.assertEqual(editor.page, modules[index])
            editor.navigation["Select Module"].invoke()
            self.root.update()
            button.focus_force()
            self.root.update()
            self.assertEqual(float(face.itemcget("edge", "width")), 3)
            button.event_generate("<Return>" if index % 2 else "<space>")
            self.root.update()
            self.assertEqual(editor.page, modules[index])
            editor.navigation["Select Module"].invoke()
            self.root.update()
            self.assertEqual(editor.page, "Select Module")

    def test_home_cards_follow_visible_width_and_keep_descriptions(self):
        e = self.editor
        e.open_page("Select Module")
        group = e.pages["Select Module"].children["module_list"]
        self.root.deiconify()
        sizes = []
        for width in (1250, 950, 740, 550, 1250):
            self.root.geometry(f"{width}x520")
            self.root.update()
            first, second, third, fourth, fifth = group.winfo_children()
            self.assertEqual(len({b.winfo_width() for b in group.winfo_children()}), 1)
            self.assertLessEqual(group.winfo_x() + group.winfo_width(), e.viewport.canvas.winfo_width())
            sizes.append(group.winfo_width())
            if second.winfo_x() > first.winfo_x():
                self.assertEqual(first.winfo_y(), second.winfo_y())
                self.assertEqual(first.winfo_x(), third.winfo_x())
                self.assertEqual(second.winfo_x(), fourth.winfo_x())
                self.assertLess(first.winfo_width(), second.winfo_x())
                self.assertLess(first.winfo_height(), third.winfo_y())
                self.assertLess(third.winfo_y(), fifth.winfo_y())
                self.assertLessEqual(group.winfo_width() - second.winfo_x() - second.winfo_width(), 1)
            else:
                self.assertEqual(first.winfo_width(), group.winfo_width())
            for button in group.winfo_children():
                face, = button.winfo_children()
                self.assertLess(face.bbox("title")[3], face.bbox("description")[1])
                left, top, right, bottom = face.bbox("description")
                self.assertGreater(left, 0)
                self.assertLess(right, face.winfo_width())
                self.assertLess(bottom, face.winfo_height())
        self.assertEqual(sizes[0], sizes[-1])
        self.assertTrue(all(a > b for a, b in zip(sizes[:3], sizes[1:4])))

    def wait_for_organizer(self, predicate):
        deadline = time.monotonic() + 6
        while not predicate() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.02)
        self.assertTrue(predicate(), self.editor.organizer.detail["text"])

    def test_open_folder_uses_displayed_destination_without_changing_watch_or_settings(self):
        self.editor.open_page("Screenshot Sorter")
        view = self.editor.organizer
        self.assertEqual(view.open_button["text"], "Open Folder")
        destination = self.store.journal.parent.resolve() / "Sample pictures"
        destination.mkdir()
        view.destination.set(str(destination))
        self.root.update()
        for watching in (False, True):
            if watching:
                view.toggle.invoke()
                self.wait_for_organizer(lambda: self.store.organizer.get("destination") == str(destination))
            watcher = view.watch
            self.assertEqual(watcher is not None, watching)
            before = self.store.journal.read_bytes() if watching else None
            workers = []
            with (patch("organizer_view.open_folder", side_effect=lambda raw: workers.append(threading.get_ident()))
                  as launch, patch("theme_dialogs.showerror") as error):
                view.open_button.invoke()
                self.wait_for_organizer(lambda: workers and view.open_button.instate(["!disabled"]))
                launch.assert_called_once_with(str(destination))
                self.assertNotEqual(workers[0], threading.get_ident())
                error.assert_not_called()
            self.assertIs(view.watch, watcher)
            self.assertEqual(view.destination.get(), str(destination))
            self.assertEqual(view.preview_root["text"], destination.name)
            if watching:
                self.assertEqual(self.store.journal.read_bytes(), before)
            else:
                self.assertFalse(self.store.journal.exists())

    def test_open_folder_failure_reports_on_ui_thread_and_allows_retry(self):
        self.editor.open_page("Screenshot Sorter")
        view = self.editor.organizer
        view.destination.set("Sample folder")
        self.root.update()
        for failure in (ValueError("Choose a folder."), OSError("Unavailable")):
            dialogs = []
            with (patch("organizer_view.open_folder", side_effect=failure) as launch,
                  patch("theme_dialogs.showerror", side_effect=lambda *a, **kw: dialogs.append(threading.get_ident()))
                  as error):
                view.open_button.invoke()
                self.wait_for_organizer(lambda: dialogs and view.open_button.instate(["!disabled"]))
                launch.assert_called_once_with("Sample folder")
                error.assert_called_once()
                self.assertEqual(dialogs, [threading.get_ident()])
            self.assertEqual(view.destination.get(), "Sample folder")
            self.assertIsNone(view.watch)
            self.assertFalse(self.store.journal.exists())

    def test_organizer_opt_in_move_stop_and_reopen(self):
        from test_organizer import FixturePipe, write_capture
        from test_capture_files import PNG

        editor = self.editor
        self.root.after_cancel(editor.tick_job)
        editor.tick_job = None
        editor.pids = {42}
        editor.playing_video = "sample"
        editor.video_sample = time.time_ns() - 100_000_000
        editor.navigation["Screenshot Sorter"].invoke()
        view = editor.organizer
        self.assertIsNone(view.watch)
        self.assertTrue(view.browse_button.instate(["!disabled"]))
        self.assertTrue(view.open_button.instate(["disabled"]))
        source = self.store.journal.parent.resolve()
        dest = source / "Organized"
        dest.mkdir()
        view.destination.set("relative")
        view.toggle.invoke()
        self.wait_for_organizer(lambda: view.watch is None)
        self.assertFalse(self.store.organizer)
        view.destination.set(str(dest))
        pipe = FixturePipe(source)
        # Playback polling is disabled in this fixture. Keep the wall clock
        # near the sample while the real monotonic move delay still elapses.
        watcher_time = patch("organizer.time", wraps=time)
        clock = watcher_time.start()
        self.addCleanup(watcher_time.stop)
        clock.time_ns.return_value = editor.video_sample + 100_000_000
        with (patch.object(editor.player, "capture_context", return_value=("sample", "id", "Rain")),
              patch("organizer.Pipe", return_value=pipe)):
            view.toggle.invoke()
            self.wait_for_organizer(lambda: "0 moved" in view.status["text"])
        self.assertEqual(view.source["text"], str(source))
        self.assertFalse(Store(self.store.preferences, self.store.journal, set).launch_options.get("start_screenshot_watching"))
        editor.open_page("Conf Control")
        shot = source / "mpv-shot0001.png"
        clock.time_ns.return_value += 500_000_000
        with patch("test_organizer.time", clock):
            write_capture(shot)
        pipe.confirm(shot)
        self.wait_for_organizer(lambda: "1 moved" in view.status["text"])
        self.assertEqual((dest / "Rain" / shot.name).read_bytes(), PNG)
        self.assertFalse(shot.exists())
        view.toggle.invoke()
        saved = Store(self.store.preferences, self.store.journal, set).organizer
        self.assertEqual(saved, dict(destination=str(dest)))
        self.assertIsNone(view.watch)
        self.wait_for_organizer(lambda: pipe.closed)
