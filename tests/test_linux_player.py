# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Disposable Linux Plezy profiles and real process, socket and SQLite checks."""
from contextlib import closing
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
if sys.platform.startswith("linux"):
    import linux_player as player
    from live import LivePlayer
    from shows import media_locator, resolve_show


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux player integration")
class LinuxPlayerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.data = self.base / "Données de test"
        self.config = self.base / "settings"
        environment = patch.dict(os.environ, {
            "HOME": temp.name, "XDG_CONFIG_HOME": str(self.config),
            "XDG_DATA_HOME": str(self.data), "XDG_RUNTIME_DIR": temp.name,
            "JAM_PLEZY_PREFERENCES": "", "JAM_PLEZY_EXECUTABLE": "",
        })
        environment.start()
        self.addCleanup(environment.stop)

    @staticmethod
    def profile(data, directory="plezy"):
        prefs = data / directory / player.PREFERENCES
        prefs.parent.mkdir(parents=True)
        prefs.write_bytes(b"{}")
        return prefs

    def test_flutter_profile_priority_and_per_profile_journal(self):
        with self.assertRaises(FileNotFoundError):
            player.discover()
        legacy = self.profile(self.data)
        original, journal, _ = player.discover()
        self.assertEqual(original, legacy)
        self.assertTrue(journal.is_relative_to(self.config))
        current = self.profile(self.data, player.APP_ID)
        selected, other, _ = player.discover()
        self.assertEqual(selected, current)
        self.assertNotEqual(other, journal)
        with patch.dict(os.environ, JAM_PLEZY_PREFERENCES=str(legacy)), self.assertRaises(ValueError):
            player.discover()
        current.unlink()
        current.symlink_to(legacy)
        with self.assertRaises(ValueError):
            player.discover()

    def test_flatpak_stale_multiple_and_explicit_selection(self):
        native = self.profile(self.data)
        sandbox = self.profile(self.base / ".var/app" / player.APP_ID / "data", player.APP_ID)
        with patch.object(player, "_flatpak_installed", return_value=False):
            self.assertEqual(player.discover()[0], native)
        with patch.object(player, "_flatpak_installed", return_value=True):
            with self.assertRaisesRegex(ValueError, "Multiple"):
                player.discover()
            with patch.object(player, "_choose", return_value=None):
                self.assertIsNone(player.discover(object()))
            os.environ["JAM_PLEZY_PREFERENCES"] = str(sandbox)
            selected, journal, executable = player.discover()
            self.assertEqual(selected, sandbox)
            self.assertEqual(executable.command[1:], ("run", player.APP_ID))
            self.assertTrue(Path(player.socket_name(selected)).is_relative_to(sandbox.parent.parent))
            os.environ["JAM_PLEZY_EXECUTABLE"] = "/usr/bin/example"
            with self.assertRaisesRegex(ValueError, "launcher"):
                player.discover()

    def test_native_process_and_safe_cooperative_restart(self):
        # Linux reports the symlink name in /proc. Multicall sleep rejects the name "plezy".
        sleeper = self.base / "plezy"
        sleeper.symlink_to(sys.executable)
        script = "import time; print('ready', flush=True); time.sleep(10)"
        with subprocess.Popen([sleeper, "-ISB", "-c", script], stdout=subprocess.PIPE) as process:
            try:
                self.assertEqual(process.stdout.readline(), b"ready\n")
                found = player.plezy_pids()
                self.assertIn(process.pid, found)
                player.request_close(found)
                self.assertIsNone(process.poll())
                with self.assertRaises(OSError):
                    player.request_close(set())
            finally:
                process.terminate()

    def test_explicit_portable_launcher_and_duplicate_guard(self):
        portable = self.base / "Lecteur vidéo.AppImage"
        portable.write_text('#!/bin/sh\nexec /bin/sleep 10\n')
        portable.chmod(0o700)
        self.profile(self.data)
        os.environ["JAM_PLEZY_EXECUTABLE"] = str(portable)
        executable = player.discover()[2]
        self.assertTrue(executable.is_file())
        with patch.object(player.os, "scandir", return_value=os.scandir(self.base)):
            pid = player.launch(executable)
        process = player._child
        try:
            self.assertIn(pid, player.plezy_pids())
            with self.assertRaises(OSError):
                player.launch(executable)
        finally:
            process.terminate()
            process.wait()
            player._child = None

    def test_ipc_rejects_wrong_owner_and_handles_events_timeout_and_disconnect(self):
        live = LivePlayer(self.profile(self.data))
        server = socket.socket(socket.AF_UNIX)
        self.addCleanup(server.close)
        server.bind(live.name)
        server.listen()
        with self.assertRaisesRegex(OSError, "different process"):
            player.Pipe(live.name, set())
        server.accept()[0].close()
        client = player.Pipe(live.name, {os.getpid()})
        self.addCleanup(client.close)
        peer, _ = server.accept()
        self.addCleanup(peer.close)
        peer.sendall(b'{"event":"tick"}\n{"request_id":1,"error":"success","data":42}\n'
                     b'{"request_id":2,"error":"unavailable"}\n')
        self.assertEqual(client.command("get_property", "example"), 42)
        with self.assertRaises(player.MpvError):
            client.command("get_property", "example")
        with self.assertRaises(TimeoutError):
            client.command("get_property", "example")
        peer.close()
        with self.assertRaises(OSError):
            client.command("get_property", "example")

    def test_private_socket_paths_and_player_owned_video_output(self):
        prefs = self.profile(self.data)
        live = LivePlayer(prefs)
        self.assertNotEqual(live.name, LivePlayer(self.base / "other").name)
        self.assertEqual(live.decorate("", True), live.line)
        public = self.base / "world"
        public.mkdir()
        public.chmod(0o755)
        with patch.dict(os.environ, XDG_RUNTIME_DIR=str(public)), self.assertRaisesRegex(ValueError, "private"):
            LivePlayer(prefs).decorate("", True)
        with self.assertRaisesRegex(ValueError, "shorter"):
            player.check_socket_directory(str(self.base / ("x" * 108)))
        live.pipe = Mock()
        live.read_core_state("vo=dummy\ntarget-peak=100")
        self.assertEqual(live.apply({"vo": "dummy", "target-peak": "100"}),
                         ("partial", ("vo", "target-peak")))

    def test_case_sensitive_file_uri_and_downloaded_media(self):
        prefs = self.profile(self.data)
        database = LivePlayer(prefs).detector.database
        movie = self.data / "Episode 1.mp4"
        locator = media_locator(str(movie))
        self.assertEqual(locator, media_locator(movie.as_uri()))
        self.assertEqual(locator, media_locator(movie.as_uri().replace("file://", "file://LOCALHOST")))
        with patch("shows.ntpath.isabs", return_value=False):
            self.assertEqual(locator, media_locator(str(movie)))
        with closing(sqlite3.connect(database)) as db:
            db.execute("CREATE TABLE api_cache(cache_key TEXT, data TEXT)")
            db.execute("CREATE TABLE downloaded_media(server_id, grandparent_rating_key, type, video_file_path)")
            db.execute("INSERT INTO downloaded_media VALUES ('fixture','1','episode',?)", (str(movie),))
            db.commit()
        self.assertIsNotNone(resolve_show(database, locator))
        self.assertIsNone(resolve_show(database, media_locator(str(movie).lower())))

    def test_relative_and_multipart_downloads_are_bound_to_the_profile(self):
        database = LivePlayer(self.profile(self.data)).detector.database
        first = "downloads/Série/Part 1.mkv"
        second = "downloads/Série/Part 2.mkv"
        external = str(self.base / "Video" / "Part 3.mkv")
        with closing(sqlite3.connect(database)) as db:
            db.execute("CREATE TABLE api_cache(cache_key TEXT, data TEXT)")
            db.execute("CREATE TABLE downloaded_media(server_id, grandparent_rating_key, type, "
                       "video_file_path, additional_part_paths)")
            db.executemany("INSERT INTO downloaded_media VALUES (?, ?, 'episode', ?, ?)", [
                ("fixture", "1", first, json.dumps([None, second, external])),
                ("fixture", "2", "other.mkv", "{"),
                ("fixture", "3", "another.mkv", json.dumps(second)),
            ])
            db.commit()
        before = database.read_bytes()
        expected = ('["fixture","1"]', "Downloaded series")
        for path in (first, second, external):
            self.assertEqual(resolve_show(database, media_locator((database.parent / path).as_uri())), expected)
        for path in (self.base / second, database.parent / second.lower(), self.base / first):
            self.assertIsNone(resolve_show(database, media_locator(str(path))))
        self.assertEqual(database.read_bytes(), before)
        with closing(sqlite3.connect(database)) as db:
            db.execute("INSERT INTO downloaded_media VALUES ('other', '4', 'episode', ?, NULL)",
                       (str(database.parent / second),))
            db.commit()
        self.assertIsNone(resolve_show(database, media_locator(str(database.parent / second))))
