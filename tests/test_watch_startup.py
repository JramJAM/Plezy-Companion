# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise screenshot startup choices with synthetic Plezy launches."""

from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from editor import Editor
from presets import Store


OPTION = "start_screenshot_watching"
LABEL = "Start screenshot watching when Plezy launches"


class WatchStartupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.destination = base / "Organized pictures"
        self.destination.mkdir()
        self.prefs = base / "prefs.json"
        self.prefs.write_text("{}")
        self.journal = base / "changes.json"
        self.store = self.reopen()
        self.find_plezy = Mock(return_value=set())
        scan = patch("organizer.Watcher.scan", return_value="Waiting for a screenshot.")
        self.scans = scan.start()
        self.addCleanup(scan.stop)

    def reopen(self):
        return Store(self.prefs, self.journal, set)

    def open_editor(self):
        root = self.root = tk.Tk()
        root.withdraw()
        editor = self.editor = Editor(root, self.store, None, fixture=True)
        self.view = editor.organizer
        self.addCleanup(editor.pool.shutdown)
        self.addCleanup(self.view.pool.shutdown)
        self.addCleanup(editor.close)
        editor.find_plezy = self.find_plezy
        editor.poll_live = Mock()
        root.after_cancel(editor.tick_job)
        editor.tick_job = None
        root.update()
        self.option = editor.launch_vars[OPTION]
        self.index = list(editor.launch_vars).index(OPTION)
        self.assertEqual(editor.startup_menu.entrycget(self.index, "label"), LABEL)

    def observe(self, *pids):
        self.find_plezy.return_value = set(pids)
        self.editor.tick()
        self.root.after_cancel(self.editor.tick_job)
        self.editor.tick_job = None
        self.root.update()

    def wait_for_scan(self):
        deadline = time.monotonic() + 4
        while not self.scans.called and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertTrue(self.scans.called, self.view.detail["text"])
        self.assertIsNotNone(self.view.watch)

    def test_launch_once_and_wait_for_relaunch_after_manual_stop(self):
        self.store.save_organizer(enabled=False, destination=str(self.destination))
        self.open_editor()
        self.assertFalse(self.option.get())
        self.view.startup.invoke()
        self.assertTrue(self.option.get())
        self.assertTrue(self.reopen().launch_options[OPTION])
        self.observe()
        self.assertIsNone(self.view.watch)
        self.observe(42)
        self.wait_for_scan()
        first = self.view.watch
        self.observe(42)
        self.assertIs(self.view.watch, first)
        self.view.toggle.invoke()
        self.assertTrue(self.option.get())
        self.assertTrue(self.reopen().launch_options[OPTION])
        self.observe(42)
        self.assertIsNone(self.view.watch)
        self.observe()
        self.assertIsNone(self.view.watch)
        self.scans.reset_mock()
        self.observe(43)
        self.wait_for_scan()
        self.assertIsNot(self.view.watch, first)

    def test_manual_start_is_independent_of_launch_option(self):
        self.open_editor()
        self.view.destination.set(str(self.destination))
        self.view.toggle.invoke()
        self.wait_for_scan()
        self.assertFalse(self.option.get())
        self.assertFalse(self.reopen().launch_options.get(OPTION, False))
        first = self.view.watch
        self.observe(42)
        self.assertIs(self.view.watch, first)
        self.view.toggle.invoke()
        self.observe(43)
        self.assertIsNone(self.view.watch)

    def test_previous_enabled_setting_fills_only_an_unset_option(self):
        self.store.save_organizer(enabled=True, destination=str(self.destination))
        self.store = self.reopen()
        self.open_editor()
        self.assertTrue(self.option.get())
        self.observe()
        self.assertIsNone(self.view.watch)
        self.observe(42)
        self.wait_for_scan()
        self.editor.startup_menu.invoke(self.index)
        self.assertFalse(self.reopen().launch_options[OPTION])
        self.assertTrue(self.view.startup.instate(["!selected"]))
        self.assertIsNotNone(self.view.watch)
        self.observe()
        self.assertIsNone(self.view.watch)
        self.observe(43)
        self.assertIsNone(self.view.watch)

    def test_unavailable_destination_allows_manual_recovery(self):
        self.store.save_organizer(destination=str(self.destination / "missing"))
        self.store.configure_launch(OPTION, True)
        self.open_editor()
        self.observe(42)
        deadline = time.monotonic() + 4
        while self.view.watch and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertIsNone(self.view.watch)
        self.assertTrue(self.view.controls[0].instate(["!disabled"]))
        self.observe(42)
        self.assertIsNone(self.view.watch)
        self.view.destination.set(str(self.destination))
        self.view.toggle.invoke()
        self.wait_for_scan()
        self.assertTrue(self.reopen().launch_options[OPTION])

    def test_missing_destination_keeps_preference_without_starting(self):
        self.store.configure_launch(OPTION, True)
        self.open_editor()
        self.observe(42)
        self.assertIsNone(self.view.watch)
        self.scans.assert_not_called()
        self.assertTrue(self.option.get())
        self.assertTrue(self.reopen().launch_options[OPTION])
