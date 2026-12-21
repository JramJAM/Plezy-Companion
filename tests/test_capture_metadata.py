# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Synthetic player and cache tests for Screenshot Organizer."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from live import LivePlayer, playback_source
from shows import media_locator, resolve_capture, resolve_show


STREAM = "https://example.invalid/videos/abc/stream"
EPISODE = {"Id": "abc", "Type": "Episode", "SeriesId": "42", "SeriesName": "Example"}


class CaptureMetadataTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.player = LivePlayer(Path(folder.name) / "fixture.json")
        self.database = self.player.detector.database
        self.pipe = Mock()
        self.pipe.pid.value = 42
        self.properties = {"idle-active": False, "eof-reached": False, "video-params/w": 1920,
                           "path": STREAM, "playlist-playing-pos": 0, "playlist/0/id": 12}

        def read(op, key):
            self.assertEqual(op, "get_property")
            return self.properties[key]

        self.pipe.command.side_effect = read
        connection = patch("live.Pipe", return_value=self.pipe)
        self.connect = connection.start()
        self.addCleanup(connection.stop)

    def cache(self, *items, server="fixture"):
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS api_cache(cache_key TEXT, data TEXT)")
            db.executemany("INSERT INTO api_cache VALUES (?, ?)",
                           [(server + ":/items", json.dumps(item)) for item in items])
            db.commit()

    def test_plex_stream_and_part(self):
        part = "/library/parts/11/file.mkv"
        item = {"ratingKey": "13", "type": "episode", "grandparentRatingKey": "42",
                "grandparentTitle": "Example", "Media": [{"Part": [{"key": part}]}]}
        self.cache({"MediaContainer": {"Metadata": [item]}})
        for path in [part, "/transcode/universal/start?path=/library/metadata/13"]:
            locator = media_locator("https://example.invalid" + path)
            self.assertEqual(resolve_show(self.database, locator), ('["fixture","42"]', "Example"))
            self.assertEqual(resolve_capture(self.database, locator), ('["fixture","42"]', "Example"))

    def test_fresh_lookup_and_verified_session(self):
        self.cache({"Items": [EPISODE]}, EPISODE)
        self.player.session = 9
        self.player.detector.show = ("old", "Stale")
        playback = playback_source(self.pipe, 9)[1]
        self.assertEqual(self.player.capture_context({42}), (playback, '["fixture","42"]', "Example"))
        self.connect.assert_called_once_with(self.player.name, {42})
        self.pipe.close.assert_called_once()
        self.cache(EPISODE, server="second")
        self.assertIsNone(self.player.capture_context({42}))
        self.assertEqual(self.player.detector.show, ("old", "Stale"))

    def test_missing_title_and_conflicting_titles(self):
        self.cache(dict(EPISODE, SeriesName=None), dict(EPISODE, SeriesName="  "))
        self.assertIsNone(self.player.capture_context({42}))
        self.cache(EPISODE, dict(EPISODE, SeriesName="Other"))
        self.assertIsNone(self.player.capture_context({42}))

    def test_same_title_with_different_series_is_ambiguous(self):
        self.cache(EPISODE, dict(EPISODE, SeriesId="43"))
        self.assertIsNone(self.player.capture_context({42}))

    def test_video_change_during_lookup(self):
        self.cache(EPISODE)

        def transition(database, locator):
            self.properties["playlist/0/id"] += 1
            return resolve_capture(database, locator)

        with patch("live.resolve_capture", side_effect=transition):
            self.assertIsNone(self.player.capture_context({42}))
        self.pipe.close.assert_called_once()

    def test_missing_cache_idle_and_disconnected(self):
        self.assertIsNone(self.player.capture_context(set()))
        self.connect.assert_not_called()
        self.assertIsNone(self.player.capture_context({42}))
        self.assertFalse(self.database.exists())
        self.cache(EPISODE)
        for key, value in (("idle-active", True), ("eof-reached", True), ("video-params/w", 0),
                           ("path", "https://example.invalid/videos/abc/random.mkv")):
            with patch.dict(self.properties, {key: value}):
                self.assertIsNone(self.player.capture_context({42}))
        self.connect.side_effect = OSError()
        self.assertIsNone(self.player.capture_context({42}))
