# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Persistent video identities using only synthetic MPV paths and URLs."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from shows import video_key


class VideoKeyTests(unittest.TestCase):
    def key(self, raw):
        key = video_key(raw)
        self.assertRegex(key, r"^[0-9a-f]{64}$")
        return key

    def test_file_uri_and_platform_case_rules(self):
        with patch.object(sys, "platform", "linux"):
            key = self.key("/media/Exemple/Épisode 1.mkv")
            self.assertEqual(key, self.key("file://localhost/media/Exemple/%C3%89pisode%201.mkv"))
            self.assertNotEqual(key, self.key("/media/exemple/Épisode 1.mkv"))
            self.assertNotEqual(key, self.key("/media/Other/Épisode 1.mkv"))
        with patch.object(sys, "platform", "win32"):
            key = self.key(r"X:\Movies\Example 1.mkv")
            self.assertEqual(key, self.key("file:///x:/movies/Example%201.mkv"))
            self.assertEqual(key, self.key("file://localhost/X:/Movies/Example%201.mkv"))
            self.assertNotEqual(key, self.key("Y:/Movies/Example 1.mkv"))
            self.assertEqual(self.key(r"\\example.invalid\media\Film.mkv"),
                             self.key("file://example.invalid/media/film.mkv"))

    def test_plex_parts_and_transcodes_are_distinct_and_ignore_delivery_details(self):
        base = "https://example.invalid:32400/plex"
        part = base + "/library/parts/42/123/file.mkv"
        transcode = base + "/video/:/transcode/universal/start.m3u8"
        direct = self.key(part + "?X-Plex-Token=old")
        self.assertEqual(direct, self.key(part + "?X-Plex-Token=new"))
        self.assertNotEqual(direct, self.key(part.replace("/42/", "/43/")))
        converted = self.key(transcode + "?path=%2Flibrary%2Fmetadata%2F42&session=one")
        self.assertEqual(converted, self.key(transcode + "?session=two&path=/library/metadata/42"))
        self.assertNotEqual(converted, self.key(transcode + "?path=/library/metadata/43"))
        self.assertNotEqual(converted, direct)

    def test_item_ids_ignore_transport_credentials_and_keep_server_scope(self):
        url = "https://example.invalid/media/Videos/Abc-1/stream.mkv"
        key = self.key(url + "?api_key=old")
        changed = urlunsplit(("https", "viewer:example@EXAMPLE.invalid:443",
                              "/media/videos/abc-1/master.m3u8", "api_key=new", "fragment"))
        self.assertEqual(key, self.key(changed))
        for before, after in (("Abc-1", "Abc-2"), ("example.invalid", "other.invalid"),
                              ("example.invalid", "example.invalid:8443"), ("/media/", "/other/")):
            with self.subTest(change=before):
                self.assertNotEqual(key, self.key(url.replace(before, after)))

    def test_unknown_and_ambiguous_sources_stay_session_only(self):
        transcode = "https://example.invalid/transcode/universal/start.m3u8"
        for value in (None, 12, "", "relative.mkv", "file:relative.mkv", "X:film.mkv", "/",
                      "https://[", "https:///videos/1/stream", "https://example.invalid:notaport/videos/1/stream",
                      "https://example.invalid/download.mkv?token=unknown", "rtsp://example.invalid/videos/1/stream",
                      "https://example.invalid/videos/1/videos/2/stream", "https://example.invalid/videos/1/%ff",
                      "https://example.invalid/videos/folder/movie.mkv",
                      transcode, transcode + "?path=/library/metadata/1&path=/library/metadata/2"):
            with self.subTest(source=value):
                self.assertIsNone(video_key(value))
