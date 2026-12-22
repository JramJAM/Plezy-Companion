# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Storage, recovery and show detection tests using only disposable files."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from presets import ACTIVE, LEGACY, PRESETS, Conflict, Store, atomic_write, json_bytes, read_mpv
from shows import ShowDetector, cached_show_titles, media_locator, resolve_show
from editor import Editor


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="Companion résumé ")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.prefs = self.directory / "prefs.json"
        self.journal = self.directory / "changes.json"
        self.prefs.write_bytes(b"{}")
        self.running = False

    def load(self):
        return Store(self.prefs, self.journal, lambda: self.running)

    def queue(self):
        store = self.load()
        store.stage(store.current, dict(store.current, active="fixture=1"), "")
        return store

    def test_saved_four_band_settings_keep_previous_cutoff(self):
        original = dict(enabled=True, low="Off", middle="NVScaler", high="ArtCNN C4F16",
                        gigas="Anime4K HQ B", lower=10, upper=20, gigas_cutoff=40)
        raw = json_bytes({"auto_shaders": original})
        self.journal.write_bytes(raw)
        store = self.load()
        self.assertEqual(store.auto_shaders, original)
        self.assertEqual(self.journal.read_bytes(), raw)
        store.save_auto_shaders({"enabled": False})
        self.assertEqual(self.load().auto_shaders, dict(original, enabled=False))

    def test_gigas_inherits_high_until_independently_saved(self):
        for upper, cutoff in ((20, 30), (30, 60), (40, 80), (65.5, 131)):
            original = dict(enabled=True, low="Off", middle="NVScaler", high="ArtCNN C4F16", lower=8, upper=upper)
            raw = json_bytes({"auto_shaders": original})
            self.journal.write_bytes(raw)
            store = self.load()
            self.assertEqual(store.auto_shaders, dict(original, gigas=original["high"], gigas_cutoff=cutoff))
            self.assertEqual(self.journal.read_bytes(), raw)
            store.save_auto_shaders({"high": "Off"})
            self.assertEqual(self.load().auto_shaders["gigas"], original["high"])
            store.save_auto_shaders({"gigas": "Anime4K HQ B"})
            self.assertEqual(self.load().auto_shaders, dict(original, high="Off", gigas="Anime4K HQ B",
                                                          gigas_cutoff=cutoff))

    def test_explicit_shader_scope_change_preserves_other_preferences_and_queue(self):
        store = self.queue()
        queue = self.journal.read_bytes()
        for scope in (None, "library", "global", "title", "off"):
            data = {"plezy_legacy_prefs_migrated_v1": True, "global_shader_preset": "nvscaler",
                    "playback_speed_scope": "title", "other": [True, 1, {"nested": "fixture"}]}
            if scope:
                data["shader_preset_scope"] = scope
            self.prefs.write_bytes(json_bytes(data))
            self.assertEqual(store.stop_remembering_shaders(), scope != "off")
            self.assertEqual(json.loads(self.prefs.read_bytes()), {**data, "shader_preset_scope": "off"})
            self.assertEqual(self.journal.read_bytes(), queue)
            self.assertFalse(store.backup.exists())

    def test_shader_scope_refuses_unsupported_races_and_failed_writes(self):
        store = self.load()
        for raw in (b'{}', b'{', b'{"shader_preset_scope":1}', b'{"flutter.shader_preset_scope":"title"}'):
            self.prefs.write_bytes(raw)
            with self.assertRaises(ValueError):
                store.stop_remembering_shaders()
            self.assertEqual(self.prefs.read_bytes(), raw)
        raw = b'{"shader_preset_scope":"global"}'
        self.prefs.write_bytes(raw)
        with patch.object(store, "is_running", side_effect=[False, True]), self.assertRaises(Conflict):
            store.stop_remembering_shaders()
        with patch("presets.os.replace", side_effect=PermissionError), self.assertRaises(OSError):
            store.stop_remembering_shaders()
        self.assertEqual(self.prefs.read_bytes(), raw)

        def intervene(*args, **kwargs):
            self.prefs.write_bytes(b'{"new":true}')
            atomic_write(*args, **kwargs)

        with patch("presets.atomic_write", side_effect=intervene), self.assertRaises(Conflict):
            store.stop_remembering_shaders()
        self.assertEqual(self.prefs.read_bytes(), b'{"new":true}')
        self.assertFalse(list(self.directory.glob("*.tmp")))

    def test_scope_width_is_optional_and_independent_of_queued_edits(self):
        self.journal.write_bytes(b'{"window":[0,0,960,640],"extra":7}')
        store = self.queue()
        original = store.local.copy()
        self.assertIsNone(store.scope_width)
        for width in (1, 320, 32767):
            store.save_scope_width(width)
            store = self.load()
            self.assertEqual(store.scope_width, width)
            self.assertEqual(store.local, {**original, "scope_width": width})
        store.save_scope_width(None)
        self.assertEqual(self.load().local, original)
        self.assertEqual(self.prefs.read_bytes(), b"{}")

    def test_scope_width_validation_preserves_last_valid_settings(self):
        store = self.load()
        store.save_scope_width(1)
        original = self.journal.read_bytes()
        for width in (0, -1, 32768, True, False, 1.0, "320"):
            with self.subTest(width=width), self.assertRaises(OSError):
                store.save_scope_width(width)
        self.assertEqual(store.scope_width, 1)
        self.assertEqual(self.journal.read_bytes(), original)
        for width in (None, True, 0, 32768):
            raw = json_bytes({"scope_width": width})
            self.journal.write_bytes(raw)
            with self.subTest(width=width), self.assertRaisesRegex(ValueError, "Scope panel width"):
                store.reload()
            self.assertEqual(store.scope_width, 1)
            self.assertEqual(self.journal.read_bytes(), raw)

    def test_old_formats_round_trip_and_keep_other_preferences_private(self):
        entries = [{"key": "fixture", "value": "2", "isEnabled": False}]
        values = [{"name": "Example 37", "entries": entries, "extension": 1}]
        for library in (json.dumps(values), values):
            with self.subTest(library=type(library)):
                original = {LEGACY: json.dumps(entries), PRESETS: library, "other": [4, 5]}
                self.prefs.write_bytes(b"\xef\xbb\xbf" + json_bytes(original))
                store = self.load()
                self.assertEqual(store.current["active"], "#fixture=2")
                after = store.current
                after["presets"][0]["text"] = "fixture=3"
                store.stage(store.current, after, "")
                self.assertTrue(store.flush())
                self.assertEqual(self.load().current, after)
                result = json.loads(self.prefs.read_bytes())
                self.assertEqual(result["other"], original["other"])
                self.assertIsInstance(result[PRESETS], type(library))
                self.assertEqual(json.loads(store.backup.read_bytes()), {LEGACY: original[LEGACY], PRESETS: library})

    def test_retired_settings_stay_inert_across_queued_edits(self):
        options = {"auto_launch": False, "start_tailshots": True}
        legacy = {"host": "demo.invalid", "folder": "example", "delete_after_sending": True}
        self.journal.write_bytes(json_bytes({"launch_options": options, "screenshots": legacy}))
        native = "screenshot-directory=~~/captures\nscreenshot-template=Frame-%n"
        self.prefs.write_bytes(json_bytes({ACTIVE: native}))
        self.running = True
        store = self.load()
        self.assertEqual(store.launch_options, {"auto_launch": False})
        after = dict(store.current, active=native + "\ncontrast=3")
        store.stage(store.current, after, "")
        store.configure_launch("open_switcher", True)
        self.assertFalse(store.flush())
        self.running = False
        reopened = self.load()
        self.assertEqual(reopened.current, after)
        self.assertTrue(reopened.flush())
        self.assertEqual(self.load().current, after)
        self.assertEqual(reopened.launch_options, {"auto_launch": False, "open_switcher": True})
        saved = json.loads(self.journal.read_bytes())
        self.assertEqual(saved["launch_options"], {**options, "open_switcher": True})
        self.assertEqual(saved["screenshots"], legacy)

    def test_corrupt_input_is_preserved_and_reload_is_all_or_nothing(self):
        store = self.load()
        store.save_window([20, 15, 780, 600])
        self.prefs.write_bytes(json_bytes({ACTIVE: "fixture=2"}))
        invalid = [
            b"{", b"\xff", b"null", b'{"a":1,"a":2}', b'{"bad":NaN}', b'{"switcher":1}',
            b'{"pending":{"before":{}}}', b'{"launch_options":{"auto_launch":"false"}}',
            b'{"subtitles":{"show":{"position":"top","size":0}}}',
            b'{"global_subtitles":{"enabled":true}}', b'{"switcher":{"shows":{"show":{}}}}',
        ]
        for raw in invalid:
            with self.subTest(raw=raw):
                self.journal.write_bytes(raw)
                with self.assertRaisesRegex(ValueError, "changes.json"):
                    store.reload()
                self.assertEqual(store.local["window"][0], 20)
                self.assertEqual(store.current["active"], "")
                self.assertEqual(self.journal.read_bytes(), raw)
        for raw in (b"[", b"[]", json_bytes({LEGACY: 1}), json_bytes({PRESETS: [{"name": 9}]}),
                    json_bytes({PRESETS: '[{"name":"Example 37","text":"\\ud800"}]'})):
            with self.assertRaisesRegex(ValueError, "shared_preferences.json"):
                read_mpv(raw)

    def test_failed_writes_leave_last_good_file_and_no_temporary_files(self):
        store = self.load()
        store.set_theme("fixture-theme")
        original = self.journal.read_bytes()
        with patch("presets.os.replace", side_effect=PermissionError), self.assertRaises(OSError):
            store.set_theme("other-choice")
        with self.assertRaises(OSError):
            store.configure_launch("open_switcher", "false")
        self.assertEqual(store.local["appearance_theme"], "fixture-theme")
        self.assertEqual(self.journal.read_bytes(), original)
        self.assertFalse(list(self.directory.glob("*.tmp")))

    def test_external_journal_edit_prevents_overwrites_and_flush(self):
        store = self.queue()
        self.journal.write_bytes(b'{"external":true}')
        with self.assertRaises(OSError):
            store.set_theme("fixture-theme")
        with self.assertRaises(OSError):
            store.flush()
        self.assertTrue(store.pending)
        self.assertEqual(self.journal.read_bytes(), b'{"external":true}')
        self.assertEqual(self.prefs.read_bytes(), b"{}")
        self.assertFalse(list(self.directory.glob("*.tmp")))

    def test_corrupt_backup_or_reopening_player_retains_queue(self):
        store = self.queue()

        def damaged_backup(path, raw, **kwargs):
            atomic_write(path, b"{} " if path == store.backup else raw, **kwargs)

        with patch("presets.atomic_write", side_effect=damaged_backup), self.assertRaises(Conflict):
            store.flush()
        self.assertEqual(self.prefs.read_bytes(), b"{}")
        store.is_running = Mock(side_effect=[False, False, True])
        with self.assertRaises(Conflict):
            store.flush()
        self.assertEqual(self.prefs.read_bytes(), b"{}")
        self.assertTrue(self.load().pending)
        self.assertFalse(list(self.directory.glob("*.tmp")))
        self.assertTrue(self.load().flush())
        self.assertFalse(self.load().pending)

    def test_queue_defers_and_merges_only_non_conflicting_edits(self):
        self.running = True
        store = self.queue()
        self.assertFalse(store.flush())
        self.assertEqual(self.prefs.read_bytes(), b"{}")
        self.running = False
        self.prefs.write_bytes(json_bytes({ACTIVE: "fixture=4"}))
        with self.assertRaises(Conflict):
            store.flush()
        self.assertEqual(self.load().current["active"], "fixture=1")
        self.assertEqual(read_mpv(self.prefs.read_bytes())["active"], "fixture=4")
        self.prefs.write_bytes(json_bytes({"other": 7}))
        self.assertTrue(store.flush())
        self.assertEqual(json.loads(self.prefs.read_bytes()), {"other": 7, ACTIVE: "fixture=1"})

    def test_restarting_after_partial_flush_completes_without_rewriting_plezy(self):
        store = self.queue()
        with patch.object(store, "_save_local", side_effect=OSError), self.assertRaises(OSError):
            store.flush()
        self.assertEqual(read_mpv(self.prefs.read_bytes())["active"], "fixture=1")
        reloaded = self.load()
        self.assertTrue(reloaded.pending)
        with patch.object(reloaded, "_write_preferences", side_effect=AssertionError):
            self.assertTrue(reloaded.flush())
        self.assertFalse(self.load().pending)
        self.assertEqual(json.loads(store.backup.read_bytes()), {})

    def test_first_link_after_rename_follows_original_on_discard(self):
        preset = {"name": "Example 37", "text": "", "createdAt": "example-time"}
        self.prefs.write_bytes(json_bytes({PRESETS: [preset]}))
        store = self.load()
        after = store.current
        after["presets"][0]["name"] = "Example 38"
        store.stage(store.current, after, "", renamed_row=0)
        store.set_favorite(1, after["presets"][0])
        store.discard()
        self.assertEqual(store.favorite_rows([preset]), {1: 0})

    def test_discard_checks_replacement_and_keeps_unknown_fields_and_links(self):
        preset = {"name": "Example 37", "text": "fixture=7"}
        self.prefs.write_bytes(json_bytes({PRESETS: json.dumps([preset])}))
        self.journal.write_bytes(b'{"additional":{"choice":12}}')
        store = self.load()
        store.save_window([15, 30, 1280, 720])
        store.set_default_preset(preset)
        store.set_show_preset("show", preset)
        store.set_favorite(3, preset)
        store.set_comparison_preset("A", preset)
        after = store.current
        after["presets"][0]["name"] = "Example 38"
        store.stage(store.current, after, "", renamed_row=0)
        self.assertEqual(store.show_row("show", after["presets"]), 0)
        original = self.prefs.read_bytes()
        self.prefs.write_bytes(b"{")
        with self.assertRaises(ValueError):
            store.discard()
        self.assertTrue(json.loads(self.journal.read_bytes())["pending"])
        self.prefs.write_bytes(original)
        store.discard()
        reloaded = self.load()
        self.assertEqual(reloaded.local["window"], [15, 30, 1280, 720])
        self.assertEqual(reloaded.local["additional"]["choice"], 12)
        self.assertEqual(reloaded.show_row("show", [preset]), 0)
        self.assertEqual(reloaded.default_row([preset]), 0)
        self.assertEqual(reloaded.favorite_rows([preset]), {3: 0})
        self.assertEqual(reloaded.comparison_rows([preset]), {"A": 0})

    def test_overrides_are_independent_from_saved_show_settings(self):
        store = self.load()
        preset = {"name": "Example 37", "text": "fixture=7"}
        saved = {"position": "bottom", "size": 85}
        override = {"position": "center", "size": 130}
        store.set_show_preset("show", preset)
        store.save_subtitles("show", saved)
        for first, second in ((True, False), (True, True), (False, True), (False, False)):
            store.configure_switcher(preset_override=first)
            store.configure_global_subtitles(second, override)
            store = self.load()
            self.assertEqual(store.preset_override, first)
            self.assertEqual(store.global_subtitles, {"enabled": second, "settings": override})
            self.assertEqual(store.show_row("show", [preset]), 0)
            self.assertEqual(store.subtitles["show"], saved)

    def test_video_subtitles_round_trip_independently_of_older_settings_and_queue(self):
        first, second = "ab" * 32, "57" * 32
        saved = {"position": "top", "size": 90}
        self.journal.write_bytes(json_bytes({
            "subtitles": {"show": saved}, "global_subtitles": {"enabled": True, "settings": saved},
            "additional": {"choice": 12},
        }))
        self.running = True
        store = self.queue()
        pending = store.pending
        self.assertEqual(store.video_subtitles, {})
        store.save_video_subtitles(first, saved)
        store.save_video_subtitles(second, {"position": "bottom", "size": 50})
        store.save_video_subtitles(first, {"size": 250})
        store = self.load()
        self.assertEqual(store.video_subtitles[first], {"position": "top", "size": 250})
        store.save_video_subtitles(first, None)
        store = self.load()
        self.assertEqual(store.video_subtitles, {second: {"position": "bottom", "size": 50}})
        self.assertNotIn(first, self.journal.read_text(encoding="utf-8"))
        self.assertEqual(store.pending, pending)
        self.assertEqual(self.prefs.read_bytes(), b"{}")
        self.running = False
        self.assertTrue(store.flush())
        self.assertEqual(json.loads(self.prefs.read_bytes()), {ACTIVE: "fixture=1"})
        store = self.load()
        self.assertIn(second, store.video_subtitles)
        store.save_video_subtitles(second, None)
        store = self.load()
        self.assertEqual(store.video_subtitles, {})
        self.assertEqual(store.subtitles, {"show": saved})
        self.assertEqual(store.global_subtitles, {"enabled": True, "settings": saved})
        self.assertEqual(store.local["additional"], {"choice": 12})

    def test_video_subtitles_reject_raw_identifiers_and_invalid_settings(self):
        key = "a" * 64
        locator = "https://demo.invalid/videos/example/stream"
        settings = {"position": "center", "size": 120}
        store = self.queue()
        original = self.journal.read_bytes()
        for invalid in (locator, "movie.mp4", key.upper(), key[:-1], key + "\n", "g" * 64, None):
            with self.subTest(key=invalid):
                with self.assertRaises(OSError) as error:
                    store.save_video_subtitles(invalid, settings)
                self.assertNotIn(locator, str(error.exception))
        for invalid in ({"position": "center"}, dict(settings, size=251), dict(settings, size=False),
                        dict(settings, position="left"), dict(settings, path=locator)):
            with self.subTest(settings=invalid), self.assertRaises(OSError):
                store.save_video_subtitles(key, invalid)
        self.assertEqual(store.video_subtitles, {})
        self.assertEqual(self.journal.read_bytes(), original)

        for entries in ({locator: settings}, {key: dict(settings, title=locator)}, {key: []}, []):
            raw = json_bytes({"video_subtitles": entries})
            self.journal.write_bytes(raw)
            with self.assertRaises(ValueError) as error:
                self.load()
            self.assertNotIn(locator, str(error.exception))
            self.assertEqual(self.journal.read_bytes(), raw)

    def test_configuration_files_cannot_alias_each_other(self):
        for journal in (self.prefs, self.directory / "previous-mpv-settings.json"):
            with self.assertRaises(ValueError):
                Store(self.prefs, journal, set)
        self.assertEqual(self.prefs.read_bytes(), b"{}")


class CacheTests(unittest.TestCase):
    def test_background_title_lookup_preserves_newer_names_and_show_edits(self):
        with tempfile.TemporaryDirectory() as folder:
            prefs, journal = (Path(folder) / name for name in ("prefs.json", "changes.json"))
            preset = {"name": "Example 42", "text": "fixture=5"}
            prefs.write_bytes(json_bytes({PRESETS: [preset]}))
            store = Store(prefs, journal, set)
            store.set_show_preset("older-id", preset)
            store.set_show_preset("another-id", preset)
            root = tk.Tk()
            root.withdraw()
            errors = []
            root.report_callback_exception = lambda *info: errors.append(info)
            editor = Editor(root, store, None, fixture=True)
            library = editor.show_library
            release = threading.Event()

            def lookup(_database, _missing, _stop):
                self.assertTrue(release.wait(timeout=3))
                return {"older-id": "Older title", "another-id": "Found title"}

            try:
                with patch("show_library.cached_show_titles", side_effect=lookup) as query:
                    editor.open_page("Per-Show Settings")
                    library.open()
                    store.remember_titles({"older-id": "Fresh title"})
                    release.set()
                    end = time.monotonic() + 3
                    while library.lookup is not None and time.monotonic() < end:
                        root.update()
                        time.sleep(.01)
                    self.assertIsNone(library.lookup)
                    query.assert_called_once()
                self.assertEqual(store.local["show_titles"], {"older-id": "Fresh title", "another-id": "Found title"})
                library.search.set("fresh")
                self.assertEqual(library.tree.selection(), ("older-id",))
                self.assertEqual(library.tree.focus(), "older-id")
                library.position.current(2)
                library.size.set(150)
                library.save("subtitles", False)
                library.save("preset", True)
                self.assertIsNone(store.show_row("older-id", [preset]))
                self.assertEqual(store.show_row("another-id", [preset]), 0)
                self.assertEqual(store.subtitles["older-id"], {"position": "top", "size": 150})
                self.assertFalse(errors, errors)
            finally:
                release.set()
                editor.close()
                editor.pool.shutdown(wait=True)
                library.reader.shutdown(wait=True)

    def test_read_only_lookup_skips_malformed_data_and_rejects_ambiguity(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "plezy_downloads.db"
            key = '["fixture","10"]'
            item = {"Id": "abc", "Type": "Episode", "SeriesName": "Example Series", "SeriesId": 10}
            insert = "INSERT INTO api_cache VALUES (?, ?)"
            with closing(sqlite3.connect(database)) as db:
                db.execute("CREATE TABLE api_cache(cache_key TEXT, data TEXT)")
                db.executemany(insert, [("fixture:/0", "abc{"), ("fixture:/1", '{"MediaContainer":"abc"}'),
                                        ("fixture:/2", json.dumps({"Items": [None, item]}))])
                db.commit()
            original = database.read_bytes()
            locator = media_locator("https://example.invalid/videos/abc/stream")
            detector = ShowDetector(database.with_name("prefs.json"))
            self.assertEqual(detector.detect(locator), (key, "Example Series"))
            self.assertEqual(cached_show_titles(database, {key}), {key: "Example Series"})
            stop = threading.Event()
            stop.set()
            self.assertFalse(cached_show_titles(database, {key}, stop))
            self.assertEqual(database.read_bytes(), original)
            with closing(sqlite3.connect(database)) as db:
                db.execute(insert, ("other:/3", json.dumps(item)))
                db.commit()
            self.assertIsNone(resolve_show(database, locator))
            self.assertIsNone(media_locator("https://["))


if __name__ == "__main__":
    unittest.main()
