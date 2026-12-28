# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise move safety with disposable images and folders."""

from base64 import b64decode
import errno
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import capture_files
from capture_files import RecoveryRequired, file_capture


PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8"
                "YQUAAAAJcEhZcwAADsMAAA7DAcdvqGQAAAALSURBVBhXY2AAAgAABQABqtXIUQAAAABJRU5ErkJggg==")
SHOW = ("playing", "key", "Café: Spring")


class CaptureFileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Match Watcher.start's canonical path even when Windows TEMP uses an alias.
        self.root = Path(temp.name).resolve(strict=True)
        self.source = self.root / "mpv-shot0001.png"
        self.source.write_bytes(PNG)
        self.destination = self.root / "Organized"
        self.destination.mkdir()

    def save(self, context=SHOW, **options):
        return file_capture(self.source, self.destination, context, self.source.lstat(), **options)

    def test_move_without_overwriting_any_names(self):
        folder = self.destination / "Café_ Spring"
        folder.mkdir(parents=True)
        existing = folder / self.source.name
        existing.write_bytes(b"unrelated")
        self.assertEqual(self.save(), folder / "mpv-shot0001 (2).png")
        self.assertFalse(self.source.exists())
        self.source.write_bytes(PNG)
        self.assertEqual(self.save(), folder / "mpv-shot0001 (3).png")
        self.assertEqual(existing.read_bytes(), b"unrelated")
        self.assertFalse(self.source.exists())
        self.assertEqual(list(self.root.iterdir()), [self.destination])
        self.assertEqual((folder / "mpv-shot0001 (2).png").read_bytes(), PNG)
        self.assertEqual(list(folder.glob("*.tmp")), [])

    def test_fallback_paths_and_portable_names(self):
        self.assertEqual(self.save(None).parent, self.destination / "Unsorted")
        for title, expected in [("..", "Unsorted"), ("Unsorted", "_Unsorted"), ("NUL.txt", "_NUL.txt"),
                                ("../Top\\Name. ", "_Top_Name"), ("界" * 200, "界" * 40)]:
            with self.subTest(title=title):
                self.source.write_bytes(PNG)
                filed = self.save(("playing", "key", title))
                self.assertEqual(filed.parent, self.destination / expected)

    def test_require_matching_container_boundaries(self):
        jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00\x60\x00\x60\x00\x00\xff\xd9"
        webp = b"RIFF\x10\x00\x00\x00WEBPVP8L\x04\x00\x00\x00test"
        for extension, data in [(".png", PNG), (".jpg", jpeg), (".JPEG", jpeg), (".webp", webp)]:
            with self.subTest(extension=extension):
                self.source = self.source.with_suffix(extension)
                for partial in [b"", b"wrong image", data[:-1], data + b"trailing data"]:
                    self.source.write_bytes(partial)
                    with self.assertRaises(ValueError):
                        self.save(None)
                self.source.write_bytes(data)
                self.assertEqual(self.save(None).read_bytes(), data)

    def test_source_replaced_after_observation(self):
        observed = self.source.lstat()
        replacement = self.root / "replacement.png"
        replacement.write_bytes(PNG)
        os.utime(replacement, ns=(observed.st_atime_ns, observed.st_mtime_ns))
        replacement.replace(self.source)
        with self.assertRaises(ValueError):
            file_capture(self.source, self.destination, None, observed)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_collision_during_publication_never_overwrites(self):
        rename = capture_files._rename
        existing = self.destination / "Unsorted" / self.source.name

        def race(source, target):
            if target == existing:
                target.write_bytes(b"another file")
            rename(source, target)

        with patch("capture_files._rename", side_effect=race):
            moved = self.save(None)
        self.assertEqual(existing.read_bytes(), b"another file")
        self.assertEqual(moved.read_bytes(), PNG)
        self.assertFalse(self.source.exists())

    def test_capture_still_changing_after_claim(self):
        def append():
            if not self.source.exists():
                held, = self.root.glob(".plezy-recovery-*")
                (held / self.source.name).write_bytes(PNG + b"more")
            return False

        with self.assertRaises(ValueError):
            self.save(None, cancelled=append)
        self.assertEqual(self.source.read_bytes(), PNG + b"more")
        self.assertEqual(list((self.destination / "Unsorted").iterdir()), [])

    def force_cross_volume(self):
        # Keep actual filesystem operations for claim, publication and recovery.
        rename = capture_files._rename

        def move(source, target):
            if source.name == self.source.name and target.parent.parent == self.destination:
                raise OSError(errno.EXDEV, "Different volumes")
            rename(source, target)

        override = patch("capture_files._rename", side_effect=move)
        override.start()
        self.addCleanup(override.stop)

    def test_cross_volume_move_and_preexisting_target(self):
        self.force_cross_volume()
        folder = self.destination / "Unsorted"
        folder.mkdir()
        existing = folder / self.source.name
        existing.write_bytes(b"untouched")
        target = self.save(None)
        self.assertEqual(target.read_bytes(), PNG)
        self.assertEqual(existing.read_bytes(), b"untouched")
        self.assertEqual(set(folder.iterdir()), {existing, target})
        self.assertEqual(list(self.root.iterdir()), [self.destination])

    def test_failed_cross_volume_write_restores_original(self):
        self.force_cross_volume()
        with patch("capture_files.os.fsync", side_effect=OSError("full")), self.assertRaises(OSError):
            self.save(None)
        self.assertEqual(self.source.read_bytes(), PNG)
        self.assertEqual(list((self.destination / "Unsorted").iterdir()), [])
        self.assertEqual(set(self.root.iterdir()), {self.source, self.destination})

    def test_restore_does_not_overwrite_new_file(self):
        self.force_cross_volume()

        def conflict(_):
            self.source.write_bytes(b"new capture")
            raise OSError("full")

        with patch("capture_files.os.fsync", side_effect=conflict), self.assertRaises(RecoveryRequired) as caught:
            self.save(None)
        self.assertEqual(self.source.read_bytes(), b"new capture")
        held, = self.root.glob(".plezy-recovery-*")
        self.assertIn(held.name, str(caught.exception))
        self.assertEqual((held / self.source.name).read_bytes(), PNG)

    def test_failed_verification_preserves_both_files(self):
        self.force_cross_volume()
        verify = capture_files._verify_copy

        def change_target(held, target, expected, identity):
            target.write_bytes(b"changed")
            verify(held, target, expected, identity)

        with patch("capture_files._verify_copy", side_effect=change_target), self.assertRaises(RecoveryRequired):
            self.save(None)
        self.assertEqual(self.source.read_bytes(), PNG)
        self.assertEqual((self.destination / "Unsorted" / self.source.name).read_bytes(), b"changed")

    def test_replacement_during_claim_is_restored(self):
        rename = capture_files._rename
        old = self.root / "old.png"

        def replace(source, target):
            if source == self.source:
                source.rename(old)
                source.write_bytes(b"new file")
            rename(source, target)

        with patch("capture_files._rename", side_effect=replace), self.assertRaises(ValueError):
            self.save(None)
        self.assertEqual(self.source.read_bytes(), b"new file")
        self.assertEqual(old.read_bytes(), PNG)
        self.assertEqual(list((self.destination / "Unsorted").iterdir()), [])

    def test_cancel_after_claim_or_during_copy(self):
        with self.assertRaises(InterruptedError):
            self.save(None, cancelled=lambda: not self.source.exists())
        self.assertEqual(self.source.read_bytes(), PNG)
        self.force_cross_volume()
        folder = self.destination / "Unsorted"
        with self.assertRaises(InterruptedError):
            self.save(None, cancelled=lambda: any(folder.glob("*.tmp")))
        self.assertEqual(self.source.read_bytes(), PNG)
        self.assertEqual(list(folder.iterdir()), [])
        self.assertEqual(set(self.root.iterdir()), {self.source, self.destination})

    def test_do_not_follow_redirected_paths(self):
        outside = self.root / "Outside"
        outside.mkdir()
        try:
            (self.destination / "Café_ Spring").symlink_to(outside, target_is_directory=True)
        except OSError as error:
            if os.name == "nt" and error.winerror == 1314:
                self.skipTest("Windows symlink privilege unavailable")
            raise
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(list(outside.iterdir()), [])
        original = self.source.rename(outside / self.source.name)
        self.source.symlink_to(original)
        with self.assertRaises(ValueError):
            self.save(None)
        self.assertEqual(original.read_bytes(), PNG)

    def test_hard_link_is_not_a_new_capture(self):
        os.link(self.source, self.root / "original.png")
        with self.assertRaises(ValueError):
            self.save(None)

    @unittest.skipIf(os.name == "nt", "Windows locks open staging files")
    def test_do_not_publish_or_remove_a_replaced_staging_file(self):
        self.force_cross_volume()
        folder = self.destination / "Unsorted"

        def replace_folder(_):
            staged = next(folder.glob("*.tmp"))
            folder.rename(self.root / "moved")
            folder.mkdir()
            staged.write_bytes(b"unrelated")

        with patch("capture_files.os.fsync", side_effect=replace_folder), self.assertRaises(ValueError):
            self.save(None)
        self.assertEqual([p.read_bytes() for p in folder.iterdir()], [b"unrelated"])
        self.assertEqual(self.source.read_bytes(), PNG)


if __name__ == "__main__":
    unittest.main()
