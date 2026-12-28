# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

from datetime import date, timedelta
import json
from types import SimpleNamespace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tag = date.today().strftime("%Y%m%d")
        self.repo = dict(id=1490074163, visibility="public", private=False, default_branch="main")
        self.draft = True
        self.assets = []
        self.downloads = {}
        self.existing = []
        self.corrupt = False
        self.calls = []
        mock = patch.object(publish, "gh", side_effect=self.github)
        mock.start()
        self.addCleanup(mock.stop)

    def github(self, command, path, *args):
        self.calls.append((command, path))
        if command == "release":
            if path == "view":
                return b"releases/123"
            self.assertEqual(path, "create")
            self.assertIn("--draft", args)
            self.assertIn("--verify-tag", args)
            for index, file in enumerate(args[-2:]):
                self.assets.append(dict(id=index, name=Path(file).name.replace(" ", ".")))
                self.downloads[str(index)] = Path(file).read_bytes()
            return b""
        self.assertEqual(command, "api")
        if path == "--paginate":
            return json.dumps([self.existing])
        route = path.removeprefix("repos/" + publish.REPO)
        if route.startswith("/releases/assets/"):
            return b"bad" if self.corrupt else self.downloads[route.split("/")[-1]]
        if route == "/releases/123" and "PATCH" in args:
            self.assertEqual(len(self.assets), 2)
            self.draft = False
        previous = (date.today() - timedelta(days=1)).strftime("%Y%m%d")
        return json.dumps({
            "": self.repo,
            "/commits/heads/main": {"sha": "HEAD"},
            "/commits/tags/" + self.tag: {"sha": "HEAD"},
            "/releases/latest": {"tag_name": previous},
            f"/compare/{previous}...HEAD": {"status": "ahead"},
            "/releases/generate-notes": {"body": "Changes"},
            "/releases/123": dict(draft=self.draft, name=self.tag, tag_name=self.tag, assets=self.assets),
            "/releases/tags/" + self.tag: dict(draft=self.draft, name=self.tag, tag_name=self.tag, assets=self.assets),
        }[route])

    def exercise(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(publish, "os", SimpleNamespace(environ={
            key: publish.fingerprint(publish.package.collect("HEAD", key == "LINUX"))
            for key in ("WINDOWS", "LINUX")
        })):
            publish.publish(self.tag, "HEAD", Path(folder))

    def test_publish_verified_pair(self):
        self.exercise()
        self.assertFalse(self.draft)
        self.assertEqual(sum("/assets/" in path for _, path in self.calls), 4)

    def test_corrupt_download_stays_draft(self):
        self.corrupt = True
        with self.assertRaisesRegex(ValueError, "Download mismatch"):
            self.exercise()
        self.assertTrue(self.draft)

    def test_refuse_existing_release(self):
        self.existing = [{"tag_name": self.tag}]
        with self.assertRaisesRegex(ValueError, "Existing release"):
            publish.publish(self.tag, "HEAD", None)
        self.assertNotIn(("release", "create"), self.calls)

    def test_fail_closed(self):
        for visibility in ("private", "internal", None):
            self.repo["visibility"] = visibility
            with self.assertRaises(ValueError):
                publish.check_refs(self.tag, "HEAD")
        self.repo["visibility"] = "public"
        with self.assertRaises(ValueError):
            publish.check_refs(self.tag, "different")
        with self.assertRaises(ValueError):
            publish.check_refs("20260231", "HEAD")


if __name__ == "__main__":
    unittest.main()
