# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Run the editor and local pipe with synthetic presets, player replies and files."""
import ctypes
from ctypes import wintypes as w
from concurrent.futures import Future
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from editor import Editor
from live import LivePlayer, MpvError, Pipe
from presets import Store
from desktop import close_handle, restore_window, single_instance
if sys.platform == "win32":
    from windows import api, kernel


class PlayerStub:
    def __init__(self):
        self.idle = self.paused = False
        self.cue = "cue"
        self.calls = []
        self.pid = w.ULONG(42)
        self.closed = False

    def available(self):
        return 0

    def close(self):
        self.closed = True

    def command(self, op, key, *args):
        self.calls.append((op, key, *args))
        if op == "get_property":
            return {"idle-active": self.idle, "pause": self.paused, "eof-reached": False,
                    "time-pos": 12, "sub-text": self.cue, "video-params/w": 1920,
                    "options/deband": "no", "options/sub-scale": 1, "path": "",
                    "options/screenshot-directory": "~/Original", "options/screenshot-template": "shot-%n"}.get(key)
        if key == "file-local-options/sub-ass-override":
            self.cue = ""
        if key == "rejected":
            raise MpvError("fixture")


class LiveTests(unittest.TestCase):
    def setUp(self):
        if sys.platform.startswith("linux"):
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            environment = patch.dict(os.environ, XDG_RUNTIME_DIR=directory.name)
            environment.start()
            self.addCleanup(environment.stop)

    def test_idle_playing_paused_restore_and_disconnect(self):
        player = LivePlayer(Path("synthetic.json"))
        stub = PlayerStub()
        startup = player.decorate("", True)
        desired = player.decorate("deband=yes", True)
        with patch("live.Pipe", return_value=stub):
            stub.idle = True
            self.assertEqual(player.poll({42}, startup, desired)[0], ("waiting", ()))
            stub.idle = False
            self.assertTrue(player.poll({42}, startup, desired)[3])
            self.assertIn(("set", "deband", "yes"), stub.calls)
            stub.paused = True
            self.assertTrue(player.poll({42}, startup, desired, {}, {"position": "center", "size": 115})[3])
            self.assertIn(("set_property", "file-local-options/sub-pos", 55), stub.calls)
            self.assertIn(("set_property", "file-local-options/sub-scale", 1.15), stub.calls)
            self.assertIn(("seek", 12, "absolute+exact"), stub.calls)
            self.assertEqual(player.poll({42}, startup, startup)[0], ("live", ()))
            self.assertIn(("set_property", "deband", "no"), stub.calls)
            self.assertEqual(player.poll(set(), startup, desired)[0], ("off", ()))
            self.assertTrue(stub.closed)

    def test_native_screenshot_options_still_apply_and_restore(self):
        player = LivePlayer(Path("synthetic.json"))
        stub = PlayerStub()
        startup = player.decorate("", True)
        desired = player.decorate("screenshot-dir=~/Pictures\nscreenshot-template=Frame-%n", True)
        with patch("live.Pipe", return_value=stub):
            self.assertEqual(player.poll({42}, startup, desired)[0], ("live", ()))
            self.assertIn(("set", "screenshot-directory", "~/Pictures"), stub.calls)
            self.assertIn(("set", "screenshot-template", "Frame-%n"), stub.calls)
            self.assertEqual(player.poll({42}, startup, startup)[0], ("live", ()))
            self.assertIn(("set_property", "screenshot-directory", "~/Original"), stub.calls)
            self.assertIn(("set_property", "screenshot-template", "shot-%n"), stub.calls)

    def test_preserve_external_ipc_and_report_unsupported_options(self):
        player = LivePlayer(Path("synthetic.json"))
        external = "input-ipc-server=other"
        self.assertEqual(player.strip(external), external)
        with self.assertRaises(ValueError):
            player.decorate(external, True)
        for text in ("", "gamma=-12", "# note\r\n"):
            self.assertEqual(player.strip(player.decorate(text, True)), text)
        player.pipe = PlayerStub()
        self.assertEqual(player.apply({"hdr-enabled": "yes", "rejected": "1"}),
                         ("partial", ("hdr-enabled", "rejected")))
        with patch.object(player.pipe, "command", return_value={
            "applied": {"input-ipc-server": "other"}, "baseline": {}
        }):
            player.read_core_state(player.line)
            self.assertEqual(player.applied, {})

    @unittest.skipUnless(sys.platform == "win32", "Win32 mutex and named pipe")
    def test_real_windows_mutex_and_pipe_with_simulated_server(self):
        token = uuid.uuid4().hex
        handle = single_instance(token)
        self.assertTrue(handle)
        try:
            self.assertIsNone(single_instance(token))
        finally:
            close_handle(handle)
        create = api(kernel, "CreateNamedPipeW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD,
                     w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.LPVOID)
        write = api(kernel, "WriteFile", w.BOOL, w.HANDLE, w.LPCVOID, w.DWORD,
                    ctypes.POINTER(w.DWORD), w.LPVOID)
        name = "\\\\.\\pipe\\jam-fixture-" + token
        server = create(name, 3, 8, 1, 4096, 4096, 1000, None)
        self.assertNotEqual(server, ctypes.c_void_p(-1).value)
        self.addCleanup(close_handle, server)
        client = Pipe(name, {os.getpid()})
        self.addCleanup(client.close)
        reply = b'{"event":"tick"}\n{"request_id":1,"error":"success","data":42}\n'
        written = w.DWORD()
        self.assertTrue(write(server, reply, len(reply), ctypes.byref(written), None))
        self.assertEqual(client.command("get_property", "example"), 42)
        with self.assertRaises(TimeoutError):
            client.command("get_property", "no-reply")


class EditorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        if sys.platform.startswith("linux"):
            environment = patch.dict(os.environ, XDG_RUNTIME_DIR=temp.name)
            environment.start()
            self.addCleanup(environment.stop)
        self.prefs = Path(temp.name) / "prefs.json"
        self.journal = Path(temp.name) / "changes.json"
        self.prefs.write_text("{}")
        root = self.root = tk.Tk()
        self.errors = []
        root.report_callback_exception = lambda *exc: self.errors.append(exc)
        self.store = Store(self.prefs, self.journal, set)
        self.editor = Editor(root, self.store, None, fixture=True)
        self.addCleanup(self.finish)
        root.update()
        self.editor.open_page("Conf Control")
        root.update()

    def finish(self):
        self.editor.show("current")
        self.editor.close()
        self.editor.pool.shutdown(wait=True)
        self.editor.playback_checks.shutdown(wait=True)
        self.assertFalse(self.errors, self.errors)

    def wait_for_checks(self):
        end = time.monotonic() + 4
        while self.editor.checks and time.monotonic() < end:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(self.editor.checks)

    def test_keyboard_drafts_deband_favorites_and_comparison(self):
        e = self.editor
        e.add()
        e.name.set("Snowfall")
        e.config.insert("end", "deband=yes")
        e.deband_values["deband-iterations"].set("17")
        self.assertFalse(e.save())
        e.deband_values["deband-iterations"].set("2")
        e.config.focus_force()
        self.root.update()
        e.config.event_generate("<Control-Return>")
        self.root.update()
        self.assertEqual(e.text(), "deband=yes\ndeband-iterations=2")
        self.assertEqual(e.active_index(), 0)
        e.toggle_favorite()
        e.duplicate()
        e.name.set("Rainfall")
        e.config.insert("end", "\n# edited")
        self.assertTrue(e.save())
        e.toggle_favorite()
        e.open_switcher()
        e.set_comparison_preset("A", 0)
        e.set_comparison_preset("B", 1)
        e.toggle_comparison()
        self.assertEqual(e.active_index(), 1)
        e.switcher.set_compact(True)
        e.use_favorite(1)
        self.assertEqual(e.active_index(), 0)
        e.config.insert("end", "\n# unsaved")
        with patch("theme_dialogs.askyesnocancel", return_value=None):
            e.reload()
            self.assertTrue(e.dirty())
        reopened = Store(self.prefs, self.journal, set)
        self.assertTrue(reopened.compact_mode)
        self.assertEqual(reopened.favorite_rows(reopened.current["presets"]), {1: 0, 2: 1})
        self.assertEqual(reopened.comparison_rows(reopened.current["presets"]), {"A": 0, "B": 1})
        self.assertNotIn("unsaved", json.dumps(reopened.current))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux A/B shortcuts")
    def test_paused_comparison_with_switcher_and_desktop_command(self):
        import linux_desktop as desktop
        import linux_start

        e = self.editor
        for index, name in enumerate(("Morning", "Evening")):
            e.add()
            e.name.set(name)
            e.config.insert("end", f"contrast={index}")
            self.assertTrue(e.save(activate=True))
            e.set_comparison_preset("AB"[index], index)
        e.open_switcher()
        self.root.update()
        switcher = e.switcher
        player = PlayerStub()
        player.paused = True
        isolated = desktop.address(self.journal)
        with (patch.object(e, "fixture", False), patch.object(e, "poll_live"),
              patch.object(e, "find_plezy", return_value={42}), patch("live.Pipe", return_value=player),
              patch.object(desktop, "address", return_value=isolated), desktop.single_instance() as server):
            desktop.listen(server, e)
            e.pids = e.observed_pids = {42}
            e.shortcut_video_active = True
            switcher.open_key_recorder()
            self.root.update()
            switcher.key_recorder.field.event_generate("<KeyPress-k>")
            switcher.key_recorder.save.invoke()
            self.root.update()
            self.assertEqual(e.comparison_shortcut.label, "K")
            self.assertFalse(e.favorite_rows)
            switcher.key_button.focus_force()
            self.root.update()
            switcher.key_button.event_generate("<KeyPress-k>")
            switcher.key_button.event_generate("<KeyRelease-k>")

            def process_shortcut():
                self.root.update()
                self.root.after_cancel(e.shortcut_job)
                e.poll_shortcuts()
                self.wait_for_checks()

            process_shortcut()
            self.assertEqual(e.active_index(), 0)
            switcher.window.withdraw()
            self.root.update()
            linux_start.main(["--compare"])
            process_shortcut()
            self.assertEqual(e.active_index(), 1)
            player.idle = True
            linux_start.main(["--compare"])
            process_shortcut()
            self.assertEqual(e.active_index(), 1)
            self.assertFalse(e.shortcut_video_active)
            self.root.tk.deletefilehandler(server)

    def test_async_playback_checks_and_override_isolation(self):
        e = self.editor
        e.add()
        e.name.set("Clouds")
        self.assertTrue(e.save())
        e.toggle_live()
        e.pids = {42}
        e.playing_show = ("series", "Demo")
        e.playing_locator = ("file", "example", "")
        e.refresh_subtitles()
        e.subtitle_size.set(125)
        # Keep the periodic fixture tick consistent with the simulated playback during both callbacks.
        with (patch.object(e, "find_plezy", return_value={42}), patch.object(e, "poll_live"),
              patch.object(e.player, "current_locator", return_value=e.playing_locator)):
            e.save_subtitles()
            e.save(activate=True)
            self.wait_for_checks()
            self.assertEqual(self.store.show_row("series", e.document["presets"]), 0)
            self.assertEqual(self.store.subtitles["series"]["size"], 125)
            e.preset_override.set(True)
            e.toggle_preset_override()
            e.global_override.set(True)
            e.toggle_global_subtitles()
            self.assertEqual(self.store.show_row("series", e.document["presets"]), 0)
            self.assertEqual(self.store.subtitles["series"]["size"], 125)
            e.global_override.set(False)
            e.toggle_global_subtitles()
            e.save_subtitles(reset=True)
            e.playing_show = None
            self.wait_for_checks()
            self.assertIn("series", self.store.subtitles)
        e.pids = set()

    def test_modal_actions_recheck_targets(self):
        e = self.editor
        e.add()
        e.name.set("Review target")
        self.assertTrue(e.save())
        before = e.store.current
        with patch("theme_dialogs.askyesno", side_effect=lambda *a, **k: e.show("current") or True), \
                patch("theme_dialogs.showinfo") as warning:
            e.delete()
            warning.assert_called_once()
        self.assertEqual(e.store.current, before)
        with patch.object(e, "fixture", False), patch.object(e, "executable", self.prefs), \
                patch.object(e, "find_plezy", side_effect=[{42}, {43}]), \
                patch("theme_dialogs.askyesno", return_value=True), patch("theme_dialogs.showerror"), \
                patch("editor.request_close") as close:
            e.open_plezy()
            close.assert_not_called()

    def test_changed_video_cannot_receive_the_previous_series_choice(self):
        e = self.editor
        e.add()
        e.name.set("Changing video")
        self.assertTrue(e.save())
        e.toggle_live()
        e.pids = {42}
        e.playing_locator = ("file", "before", "")
        e.playing_show = ("series", "Demo")
        with patch.object(e.player, "current_locator", return_value=("file", "after", "")), \
                patch.object(e, "poll_live"):
            self.assertTrue(e.save(activate=True))
            self.wait_for_checks()
            self.assertIsNone(e.pending_show_choice)
            self.assertIsNone(e.store.show_row("series", e.document["presets"]))
        e.pids = set()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux modal windows")
    def test_player_start_waits_to_change_windows_during_a_dialog(self):
        e = self.editor
        for key in ("open_switcher", "minimize_editor"):
            e.store.configure_launch(key, True)
        dialog = tk.Toplevel(self.root)
        self.root.update()
        dialog.grab_set()
        with patch.object(e, "find_plezy", return_value={42}), patch.object(e, "poll_live"), \
                patch.object(e, "open_switcher") as show, patch.object(self.root, "iconify") as minimize:
            for _ in range(2):
                self.root.after_cancel(e.tick_job)
                e.tick()
            show.assert_not_called()
            minimize.assert_not_called()
            dialog.destroy()
            for _ in range(2):
                self.root.after_cancel(e.tick_job)
                e.tick()
            show.assert_called_once()
            minimize.assert_called_once()

    @unittest.skipUnless(sys.platform.startswith("linux"), "X11 playback hints")
    def test_x11_hint_does_not_hide_live_switching_status(self):
        e = self.editor
        e.pids = {42}
        with patch.dict(os.environ, XDG_SESSION_TYPE="x11"):
            e.update_status()
            self.assertIn("Live switching is off", e.connection["text"])
            e.document["active"] = self.store.disk["active"] = e.player.line
            e.live_status = ("partial", ("vo",))
            e.update_status()
            self.assertIn("partially applied", e.connection["text"])
            self.assertIn("vo", e.playback_status)
            e.live_status = ("waiting", ())
            e.update_status()
            self.assertIn("Wayland", e.playback_status)

    def test_launch_guard_failed_poll_recovery_and_monitor_bounds(self):
        e = self.editor
        with patch("editor.launch") as launch:
            e.open_plezy()
            launch.assert_not_called()
        e.live_task.result(timeout=3)
        e.live_task = Future()
        e.live_task.set_exception(RuntimeError("private detail"))
        e.poll_live()
        self.assertNotIn("private detail", e.error)
        self.assertIn("Playback", e.error)
        self.assertEqual(e.live_task.result(timeout=3)[0], ("off", ()))
        with patch("desktop.work_area", return_value=(0, 0, 800, 600)):
            restore_window(self.root, [-3000, 9000, 2500, 2000])
            self.root.update()
            self.assertGreaterEqual(self.root.winfo_x(), 0)
            self.assertLessEqual(self.root.winfo_width() + self.root.winfo_x(), 800)
            self.assertLessEqual(self.root.winfo_height() + self.root.winfo_y(), 600)
            view = e.viewport
            self.assertEqual(view.horizontal.winfo_ismapped(),
                             view.body.winfo_reqwidth() > view.canvas.winfo_width())
            self.root.geometry("550x390")
            self.root.update()
            self.assertEqual(view.horizontal.winfo_ismapped(), view.body.winfo_reqwidth() > view.canvas.winfo_width())
            self.assertTrue(e.viewport.vertical.winfo_ismapped())
