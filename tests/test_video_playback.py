# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise subtitle scope changes against a synthetic MPV playlist."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from live import CORE_STATE, LivePlayer, MpvError
from shows import video_key


FIRST = "https://example.invalid/videos/first/stream"
SECOND = "https://example.invalid/videos/second/stream"
TOP = {"position": "top", "size": 140}
MIDDLE = {"position": "center", "size": 120}
ORIGINAL = {"sub-pos": 91, "sub-scale": 1.05, "sub-ass-override": "no"}


class Playlist:
    """MPV rolls back locally marked options on unload, even after ordinary writes."""

    def __init__(self):
        self.pid = SimpleNamespace(value=42)
        self.options = ORIGINAL.copy()
        self.backup = {}
        self.core = None
        self.writes = []
        self.reject = None
        self.codec = "subrip"
        self.title = "Sample film"
        self.entry = 0
        self.load(FIRST)

    def load(self, path):
        self.options.update(self.backup)
        self.backup.clear()
        self.path = path
        self.entry += 1

    def available(self):
        return 0

    def close(self):
        pass  # Closing an IPC connection does not unload the file.

    def command(self, op, key, *args):
        if op == "get_property":
            if key.startswith("options/"):
                return self.options[key.split("/")[1]]
            if key.endswith("/set-locally"):
                return key.split("/")[1] in self.backup
            return {"idle-active": self.path is None, "eof-reached": False, "video-params/w": 1920,
                    "current-tracks/sub/codec": self.codec,
                    "pause": False, "media-title": self.title, "path": self.path, "playlist-playing-pos": 0,
                    "playlist/0/id": self.entry, CORE_STATE: deepcopy(self.core)}[key]
        if op not in ("set", "set_property"):
            raise AssertionError(op)
        self.writes.append((op, key))
        if key == self.reject:
            raise MpvError("Rejected fixture setting")
        if key == CORE_STATE:
            self.core = deepcopy(args[0])
            return
        if key.startswith("file-local-options/"):
            key = key.split("/")[1]
            self.backup.setdefault(key, self.options[key])
        self.options[key] = float(args[0]) if key == "sub-scale" else args[0]


class ScopedPlaybackTests(unittest.TestCase):
    def setUp(self):
        self.player = LivePlayer(Path("fixture.json"))
        self.player.pipe = self.mpv = Playlist()
        self.player.detector = Mock(locator=None, show=None)
        self.player.detector.detect.return_value = None
        self.videos = {video_key(FIRST): TOP}

    def poll(self, preset="", expected=("live", ()), **kwargs):
        status, _, _, active, playback = self.player.poll(
            {42}, self.player.line, self.player.line + "\n" + preset, videos=self.videos, **kwargs)
        self.assertEqual(status, expected)
        self.assertEqual(active, playback is not None)
        return playback

    def test_media_title_is_file_specific_and_skips_paths(self):
        self.poll()
        self.assertEqual(self.player.media_title, "Sample film")
        for title in (FIRST, "/media/clip", None):
            self.mpv.title = title
            self.mpv.load(SECOND)
            self.poll()
            self.assertFalse(self.player.media_title)

    def test_return_to_video_then_reset_without_changing_core(self):
        first = self.poll()
        self.assertEqual(first.key, video_key(FIRST))
        self.assertEqual(self.mpv.options, {"sub-pos": 4, "sub-scale": 1.4, "sub-ass-override": "scale"})
        self.assertCountEqual(self.mpv.writes, [("set_property", "file-local-options/" + k) for k in ORIGINAL])
        self.mpv.writes.clear()
        self.poll()
        self.mpv.load(SECOND)
        self.poll()
        self.assertEqual(self.mpv.options, ORIGINAL)
        self.assertEqual(self.mpv.writes, [])
        self.mpv.load(FIRST)
        self.assertEqual(self.poll().key, first.key)
        self.assertEqual(self.mpv.options["sub-scale"], 1.4)
        self.videos.clear()
        self.poll()
        self.assertEqual(self.mpv.options, ORIGINAL)
        self.assertIsNone(self.mpv.core)

    def test_identical_settings_on_another_file_capture_its_own_defaults(self):
        self.videos[video_key(SECOND)] = TOP
        self.poll()
        self.mpv.load(SECOND)
        self.mpv.options["sub-pos"] = 78
        self.poll()
        self.assertEqual(self.mpv.options["sub-pos"], 4)
        self.player.disconnect()
        self.assertEqual(self.mpv.options, {**ORIGINAL, "sub-pos": 78})

    def test_top_leaves_room_for_enlarged_pgs_and_tracks_codec_changes(self):
        self.mpv.codec = None
        self.poll()
        self.assertEqual(self.mpv.options["sub-pos"], 4)
        self.mpv.writes.clear()
        self.mpv.codec = "hdmv_pgs_subtitle"
        self.poll()
        self.assertEqual(self.mpv.writes, [("set_property", "file-local-options/sub-pos")])
        self.assertEqual(self.mpv.options["sub-pos"], 32)
        self.assertEqual(self.mpv.options["sub-scale"], 1.4)
        self.mpv.codec = "ass"
        self.poll()
        self.assertEqual(self.mpv.options["sub-pos"], 4)
        self.player.disconnect()
        self.assertEqual(self.mpv.options, ORIGINAL)

    def test_show_and_global_precedence_when_cache_resolves_late(self):
        self.poll()
        self.player.detector.detect.return_value = ("series", "Example")
        self.poll()
        self.assertEqual(self.mpv.options, ORIGINAL)
        shows = {"series": MIDDLE}
        self.poll(subtitles=shows)
        self.assertEqual(self.mpv.options["sub-pos"], 55)
        self.poll(subtitles=shows, global_settings={"position": "bottom", "size": 100})
        self.assertEqual(self.mpv.options["sub-pos"], 100)
        self.poll(subtitles=shows)
        self.assertEqual(self.mpv.options["sub-pos"], 55)

    def test_temporary_settings_only_follow_one_playlist_entry(self):
        stream = "https://example.invalid/unknown.mkv"
        self.mpv.load(stream)
        entry = self.poll()
        self.assertIsNone(entry.key)
        self.poll(temporary=(entry, MIDDLE))
        self.assertEqual(self.mpv.options["sub-scale"], 1.2)
        self.mpv.load(stream)
        self.assertNotEqual(self.poll(temporary=(entry, MIDDLE)), entry)
        self.assertEqual(self.mpv.options, ORIGINAL)

    def test_anonymous_replay_with_reused_entry_drops_temporary_settings(self):
        self.mpv.load("")
        self.mpv.entry = None
        entry = self.poll()
        self.poll(temporary=(entry, MIDDLE))
        self.mpv.options.update(self.mpv.backup)
        self.mpv.backup.clear()
        self.assertNotEqual(self.poll(temporary=(entry, MIDDLE)), entry)
        self.assertEqual(self.mpv.options, ORIGINAL)

    def test_rejected_file_option_reports_partial_and_restores_other_options(self):
        self.mpv.reject = "file-local-options/sub-scale"
        self.poll(expected=("partial", ("sub-scale",)))
        self.assertEqual(self.mpv.options["sub-scale"], ORIGINAL["sub-scale"])
        self.assertEqual(self.mpv.options["sub-pos"], 4)
        # An unsupported option was never changed and must not block reset.
        self.videos.clear()
        self.poll()
        self.assertEqual(self.mpv.options, ORIGINAL)
        self.poll("sub-scale=1.25")
        self.assertEqual(self.mpv.options["sub-scale"], 1.25)

    def test_rejected_reset_retries_on_the_next_poll(self):
        self.poll()
        self.videos.clear()
        self.mpv.reject = "file-local-options/sub-scale"
        self.poll(expected=("partial", ("sub-scale",)))
        self.assertEqual(self.mpv.options, {**ORIGINAL, "sub-scale": 1.4})
        self.mpv.reject = None
        self.poll()
        self.assertEqual(self.mpv.options, ORIGINAL)

    def test_preset_changed_under_override_survives_unload_and_can_be_removed(self):
        self.poll()
        self.poll("sub-scale=1.15")
        self.assertEqual(self.mpv.options["sub-scale"], 1.4)
        self.assertEqual(self.mpv.core["applied"], {"sub-scale": "1.15"})
        self.videos.clear()
        self.poll("sub-scale=1.15")
        self.assertEqual(self.mpv.options["sub-scale"], 1.15)
        self.mpv.load(SECOND)
        self.poll("sub-scale=1.15")
        self.assertEqual(self.mpv.options["sub-scale"], 1.15)
        self.poll()
        self.assertEqual(self.mpv.options, ORIGINAL)

    def test_file_change_during_lookup_blocks_stale_write(self):
        self.player.detector.detect.side_effect = lambda _: self.mpv.load(SECOND)
        self.assertIsNone(self.poll(expected=("waiting", ())))
        self.assertEqual(self.mpv.writes, [])

    def test_preset_change_during_lookup_cannot_restore_first_file_onto_second(self):
        def advance(_):
            self.mpv.load(SECOND)
            self.mpv.options["sub-pos"] = 74

        self.poll()
        self.mpv.writes.clear()
        self.player.detector.detect.side_effect = advance
        self.assertIsNone(self.poll("sub-scale=1.2", expected=("waiting", ())))
        self.assertEqual(self.mpv.options, {**ORIGINAL, "sub-pos": 74})
        self.assertEqual(self.mpv.writes, [])
        self.player.detector.detect.side_effect = None
        self.poll("sub-scale=1.2")
        self.assertEqual(self.mpv.options, {**ORIGINAL, "sub-pos": 74, "sub-scale": 1.2})
