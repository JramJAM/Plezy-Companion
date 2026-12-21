# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Use real disposable folders with simulated, authenticated MPV notifications."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from organizer import Watcher
from desktop import open_folder
from presets import Store
from test_capture_files import PNG


def write_capture(path, data=PNG):
    path.write_bytes(data)
    # Filesystem timestamps can lag the high-resolution watcher clock by a tick.
    saved = time.time_ns()
    os.utime(path, ns=(saved, saved))


class FixturePipe:
    def __init__(self, folder):
        self.folder = folder
        self.pid = SimpleNamespace(value=42)
        self.on_event = None
        self.closed = False
        self.notifications = []
        self.commands = []

    def command(self, *args):
        self.commands.append(args)
        if args == ("request_log_messages", "info"):
            return
        if args == ("get_property", "options/screenshot-directory"):
            while self.notifications:
                self.on_event(self.notifications.pop(0))
            return "~/Pictures"
        if args == ("expand-path", "~/Pictures"):
            return str(self.folder)
        raise AssertionError(args)

    def confirm(self, path, **changes):
        message = dict(event="log-message", level="info", prefix="cplayer", text=f"Screenshot: '{path}'\n")
        self.notifications.append({**message, **changes})

    def close(self):
        self.closed = True


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name).resolve()
        self.destination = self.source / "Organized"
        self.destination.mkdir()
        self.shot = self.source / "mpv-shot0001.png"
        self.old = self.source / "mpv-shot0002.png"
        self.old.write_bytes(PNG)
        self.pipe = FixturePipe(self.source)
        pipe = patch("organizer.Pipe", return_value=self.pipe)
        pipe.start()
        self.addCleanup(pipe.stop)
        self.identify = Mock(return_value=("video", "id", "Series"))
        self.watch = Watcher(self.destination, SimpleNamespace(name="pipe", capture_context=self.identify))
        self.addCleanup(self.watch.close)
        self.watch.start()
        self.clock = 1
        self.sample = time.time_ns() - 100_000_000
        self.scan()

    def scan(self, playback="video", pids=(42,)):
        self.clock += 2
        with patch("organizer.time.monotonic", return_value=self.clock):
            return self.watch.scan(pids, playback, self.sample)

    def test_confirmation_required_even_for_matching_names(self):
        self.old.write_bytes(PNG)
        self.pipe.confirm(self.old)
        write_capture(self.shot)
        self.pipe.confirm(self.shot, prefix="other")
        self.pipe.confirm(self.shot, event="client-message")
        self.pipe.confirm(self.shot, level="error")
        self.pipe.confirm(self.shot, text=f"Starting screenshot: '{self.shot}'")
        self.pipe.confirm(self.shot, text=f"Screenshot: '{self.shot}'\nextra")
        self.pipe.confirm(self.destination / self.shot.name)
        self.scan()
        self.scan()
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(self.old.read_bytes(), PNG)
        self.assertTrue(self.shot.is_file())
        self.assertEqual(self.identify.call_count, 0)
        self.assertEqual(self.pipe.commands.count(("request_log_messages", "info")), 1)

    def test_confirmation_with_timestamp_before_watching_stays_put(self):
        write_capture(self.shot)
        earlier = self.watch.started - 1_000_000_000
        os.utime(self.shot, ns=(earlier, earlier))
        self.pipe.confirm(self.shot)
        self.scan()
        self.scan()
        self.assertEqual(self.shot.read_bytes(), PNG)
        self.assertEqual(self.watch.count, 0)

    def test_flat_show_move_and_name_reuse(self):
        for _ in range(2):
            write_capture(self.shot)
            self.pipe.confirm(self.shot)
            self.scan()
            self.assertTrue(self.shot.exists())
            self.scan()
            self.assertFalse(self.shot.exists())
        folder = self.destination / "Series"
        self.assertEqual({p.name for p in folder.iterdir()}, {self.shot.name, "mpv-shot0001 (2).png"})
        self.assertEqual(self.watch.count, 2)

    def test_follow_new_folder_without_backfill_or_loop(self):
        new = self.source / "Other"
        new.mkdir()
        preexisting = new / self.old.name
        preexisting.write_bytes(PNG)
        self.pipe.folder = new
        self.pipe.confirm(preexisting)
        self.scan()
        self.pipe.confirm(preexisting)
        write_capture(self.shot)
        self.pipe.confirm(self.shot)
        fresh = new / "Show's episode [01-23-45.678].png"
        write_capture(fresh)
        self.pipe.confirm(fresh)
        self.scan()
        self.scan()
        self.assertTrue(preexisting.is_file())
        self.assertTrue(self.shot.is_file())
        self.assertFalse(fresh.exists())
        self.assertEqual((self.destination / "Series" / fresh.name).read_bytes(), PNG)
        self.assertEqual(self.watch.count, 1)

    def test_changed_or_partial_file_stays_put(self):
        partial = self.shot.with_name("partial.png")
        write_capture(partial, PNG[:-12])
        write_capture(self.shot)
        self.pipe.confirm(self.shot)
        self.pipe.confirm(partial)
        self.scan()
        replacement = self.shot.with_name("other.png")
        replacement.write_bytes(PNG)
        replacement.replace(self.shot)
        self.scan()
        self.scan()
        self.assertEqual(self.watch.count, 0)
        self.assertTrue(self.shot.exists())
        self.assertTrue(partial.exists())

    def test_change_during_write_cannot_reassign(self):
        write_capture(self.shot)
        self.pipe.confirm(self.shot)
        self.scan()
        self.identify.return_value = ("next", "other", "Other")
        self.scan("next")
        self.assertEqual((self.destination / "Unsorted" / self.shot.name).read_bytes(), PNG)
        self.assertFalse(self.shot.exists())

    def test_stale_playback_and_bursts(self):
        self.sample = 1
        self.scan()
        for i in range(3, 9):
            path = self.source / f"mpv-shot{i:04}.png"
            write_capture(path)
            self.pipe.confirm(path)
        self.scan()
        self.scan()
        self.assertEqual(len(list((self.destination / "Unsorted").iterdir())), 6)
        self.assertEqual(self.identify.call_count, 0)

    def test_unknown_show_is_distinct_from_uncertain_source(self):
        self.identify.return_value = None
        write_capture(self.shot)
        self.pipe.confirm(self.shot)
        self.scan()
        self.scan()
        self.assertEqual((self.destination / "Unsorted" / self.shot.name).read_bytes(), PNG)
        for folder in ("relative", self.destination, self.source / "missing"):
            self.pipe.folder = folder
            write_capture(self.shot)
            self.pipe.confirm(self.shot)
            self.scan()
            self.assertIsNone(self.watch.source)
            self.assertTrue(self.shot.exists())

    def test_no_move_after_disconnect_or_stop(self):
        write_capture(self.shot)
        self.pipe.confirm(self.shot)
        self.scan()
        self.scan(pids=())
        self.assertTrue(self.pipe.closed)
        self.scan()
        self.scan()
        self.assertEqual(self.watch.count, 0)
        shot = self.source / "mpv-shot0003.png"
        write_capture(shot)
        self.pipe.confirm(shot)
        self.scan()
        self.watch.stopped.set()
        self.scan()
        self.assertEqual(self.watch.count, 0)

    def test_open_folder_validates_destination_and_passes_one_literal_path(self):
        folder = self.destination / "Café & Shows"
        folder.mkdir()
        with (patch("desktop.os.startfile", create=True) as start,
              patch("desktop.subprocess.run") as run, patch("desktop.shutil.which", return_value="xdg-open")):
            for invalid in ("", ".", "relative", str(self.old), str(self.shot)):
                with self.assertRaises(ValueError):
                    open_folder(invalid)
            start.assert_not_called()
            run.assert_not_called()
            open_folder(str(folder))
            if sys.platform == "win32":
                start.assert_called_once_with(str(folder), "explore")
            else:
                self.assertEqual(run.call_args.args[0], ["xdg-open", str(folder)])
                with patch("desktop.shutil.which", return_value=None):
                    open_folder(str(folder))
                    self.assertEqual(run.call_args.args[0], ["gio", "open", str(folder)])

    def test_destination_replacement(self):
        self.destination.rename(self.source / "previous")
        self.destination.mkdir()
        with self.assertRaises(OSError):
            self.scan()

    def test_copy_settings_keep_destination_without_authorizing_moves(self):
        prefs = self.source / "prefs.json"
        prefs.write_text("{}")
        journal = self.source / "changes.json"
        old = dict(enabled=True, source=str(self.source), destination=str(self.destination), nested=True)
        journal.write_text(json.dumps({"screenshot_organizer": old, "screenshots": {"legacy": True}}))
        store = Store(prefs, journal, set)
        self.assertEqual(store.organizer, dict(destination=str(self.destination), enabled=False))
        store.save_organizer(enabled=True)
        store.discard()
        with self.assertRaises(OSError):
            store.save_organizer(enabled=True, destination="relative")
        reopened = Store(prefs, journal, set)
        self.assertEqual(reopened.local["screenshot_organizer"], dict(enabled=True, destination=str(self.destination)))
        self.assertTrue(reopened.local["screenshots"]["legacy"])
        self.assertEqual(prefs.read_text(), "{}")
