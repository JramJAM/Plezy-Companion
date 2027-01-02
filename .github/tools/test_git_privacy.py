# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise main synchronization and privacy hooks with synthetic settings and local remotes."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_linux_profiles
import sync_main
import git_privacy


GUARD = Path(__file__).resolve().with_name("git_privacy.py")


class CatalogMoveTests(unittest.TestCase):
    def test_historical_collision_is_specific_to_commit_path_blob_line_and_category(self):
        guard = git_privacy
        key = next(iter(guard.PUBLIC_LINES))
        commit, path, oid = key
        for other in ((None, path, oid), ("0" * 40, path, oid), (commit, "copy", oid), (commit, path, "1" * 40)):
            self.assertNotIn(other, guard.PUBLIC_LINES)
        term = re.compile("fixture-label")
        hosts = (re.compile("(?!)"), set(), [term])
        labels = (term, set(), [])
        for kind, values, other in (("host", hosts, labels), ("label", labels, hosts)):
            guard.check_text("fixture-label", values, public_line=(1, kind))
            for source, checks in (("fixture-label", other), ("fixture-label\nfixture-label", values),
                                   ("fixture-label", (term, {"fixture-label"}, []))):
                with self.assertRaises(SystemExit):
                    guard.check_text(source, checks, public_line=(1, kind))

    def test_new_tag_scans_every_commit_since_original_review(self):
        replies = [b"base", b"commit", b"tip", b"recent\nold", b"message", b"message"]
        with patch.object(sys, "stdin", ["local tip refs/tags/test " + "0" * 40]), \
                patch.object(git_privacy, "git", side_effect=replies) as read, \
                patch.object(git_privacy, "check_text"), \
                patch.object(git_privacy, "check_changes") as scan:
            git_privacy.check_push(None)
            self.assertEqual(read.call_args_list[3].args, ("rev-list", "tip", "^base"))
            self.assertEqual([call.args[1] for call in scan.call_args_list], ["recent", "old"])

    def test_only_original_catalog_move_passes_ignore_check_and_still_scans_content(self):
        path = git_privacy.CATALOG_PATH.encode()
        move = git_privacy.CATALOG_MOVE_COMMIT
        oid = b"58e2f24991ef2fe04b4378e2145b2fc97f6d1c53"
        header = b":000000 100644 " + b"0" * 40 + b" " + oid + b" A"
        for commit, entry, name, extra, expected in (
                (move, header, path, b"", "content check"),
                (None, header, path, b"", "ignore rules"),
                ("1" * 40, header, path, b"", "ignore rules"),
                (move, header.replace(oid, b"1" * 40), path, b"", "ignore rules"),
                (move, header, b"other.json", b"", "ignore rules"),
                (move, header, path, b"other.json\0", "ignore rules")):
            raw = entry + b"\0" + name + b"\0"
            result = subprocess.CompletedProcess([], 0, name + b"\0" + extra)
            with self.subTest(commit=commit, entry=entry, name=name, extra=extra), \
                    patch.object(git_privacy, "git", side_effect=[raw, b"same", b"same"]), \
                    patch.object(subprocess, "run", return_value=result), \
                    patch.object(git_privacy, "blob", side_effect=SystemExit("content check")):
                with self.assertRaisesRegex(SystemExit, expected):
                    git_privacy.check_changes(None, commit)

    def test_only_exact_reviewed_catalog_can_retain_existing_labels(self):
        path = "assets/modern-color-schemes.json"
        oid = "58e2f24991ef2fe04b4378e2145b2fc97f6d1c53"
        source = b'{"name":"fixture-label"}'
        values = (re.compile("fixture-label"), set(), [])
        with patch.object(git_privacy, "git", side_effect=[source, source]) as read:
            moved = git_privacy.reviewed_catalog_move(path, oid)
            self.assertTrue(moved)
            self.assertEqual(read.call_args.args, ("cat-file", "blob",
                                                  git_privacy.REVIEWED + ":App/modern-color-schemes.json"))
        git_privacy.check_text(source.decode(), values, reviewed_catalog=moved)
        with self.assertRaises(SystemExit):
            git_privacy.check_text(source.decode(), (values[0], {"fixture-label"}, []), reviewed_catalog=moved)
        with patch.object(git_privacy, "git", side_effect=[source + b" ", source]):
            changed = git_privacy.reviewed_catalog_move(path, oid)
        for exception in (changed, git_privacy.reviewed_catalog_move("other.txt", oid),
                          git_privacy.reviewed_catalog_move(path, "0" * 40)):
            with self.assertRaises(SystemExit):
                git_privacy.check_text(source.decode() + " ", values, reviewed_catalog=exception)


    def test_reviewed_update_only_allows_exact_catalog_label_collision(self):
        raw = b'{"name":"sample-catalog"}\n'
        label = re.compile("sample-catalog")
        digest = hashlib.sha256(raw).hexdigest()
        with patch.object(git_privacy, "REVIEWED_CATALOG_UPDATES", {digest}), \
                patch.object(git_privacy, "git", return_value=raw) as read:
            approved = git_privacy.reviewed_catalog_update(git_privacy.CATALOG_PATH, "new")
            self.assertTrue(approved)
            read.assert_called_once_with("cat-file", "blob", "new")
            self.assertFalse(git_privacy.reviewed_catalog_update("other.json", "new"))
            read.return_value = raw.replace(b"\n", b"\r\n")
            self.assertFalse(git_privacy.reviewed_catalog_update(git_privacy.CATALOG_PATH, "new"))
        values = label, set(), []
        git_privacy.check_text(raw.decode(), values, reviewed_catalog=approved)
        with self.assertRaises(SystemExit):
            git_privacy.check_text(raw.decode(), values)
        for protected in ((label, {"sample-catalog"}, []), (label, set(), [label])):
            with self.assertRaises(SystemExit):
                git_privacy.check_text(raw.decode(), protected, reviewed_catalog=approved)
        with self.assertRaises(SystemExit):
            git_privacy.check_text("/" + "home/fixture/file", values, reviewed_catalog=approved)


class LinuxProfiles(unittest.TestCase):
    def test_only_reviewed_gtk_attributes_are_excluded_from_label_matches(self):
        source = "return rgb(round(c * 255) for c in (value.first, value.second, value.third))"
        with patch.object(git_privacy, "git", return_value=source.encode()):
            labels = check_linux_profiles.ReviewedGtkLabels(re.compile(r"first|second|third"))
            other = check_linux_profiles.ReviewedGtkLabels(re.compile(r"first|second|third|value"))
        git_privacy.check_text(source, (labels, set(), []))
        for content in (source + " # second", repr(source), "# " + source, source + "\n" + source,
                        "preset second", "refs/tags/second", "notes/second.txt", "value.second"):
            with self.subTest(content=content), self.assertRaises(SystemExit):
                git_privacy.check_text(content, (labels, set(), []))
        for values in ((other, set(), []), (labels, {"value.second"}, [])):
            with self.assertRaises(SystemExit):
                git_privacy.check_text(source, values)
        with patch.object(git_privacy, "git", return_value=b"value.first"):
            with self.assertRaises(ValueError):
                check_linux_profiles.ReviewedGtkLabels(re.compile("first"))

    def test_gtk_exception_is_confined_to_the_original_commit(self):
        original = check_linux_profiles.GTK_INTRODUCTION
        later = "e" * 40
        private = re.compile("second"), set(), []
        source = "return rgb(round(c * 255) for c in (value.first, value.second, value.third))"

        def read_git(*args):
            if args[0] == "rev-list":
                return f"{original}\n{later}\n".encode()
            if args[1] == "commit":
                return b"Ordinary message"
            self.assertEqual(args, ("cat-file", "blob", original + ":App/linux_appearance.py"))
            return source.encode()

        with patch.object(check_linux_profiles, "values", return_value=private), \
                patch.object(git_privacy, "git", side_effect=read_git), \
                patch.object(git_privacy, "check_changes") as changes:
            check_linux_profiles.main(["a" * 40, later])
            check_linux_profiles.main(["--staged"])
            reviewed, subsequent, staged = changes.call_args_list
            git_privacy.check_text(source, reviewed.args[0])
            for call in (subsequent, staged):
                with self.assertRaises(SystemExit):
                    git_privacy.check_text(source, call.args[0])
            with patch.object(git_privacy, "git", side_effect=[original.encode(), b"preset second"]):
                with self.assertRaises(SystemExit):
                    check_linux_profiles.main(["a" * 40, original])

    def test_xdg_without_windows_variables(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
                "XDG_CONFIG_HOME": temp, "XDG_DATA_HOME": temp}, clear=True), \
                patch.object(sys, "platform", "linux"):
            with patch.object(git_privacy.Path, "home", return_value=Path(temp)):
                git_privacy.check_text("clean", git_privacy.private_values())
                editor = Path(temp) / "Plezy MPV Preset Editor"
                editor.mkdir()
                journal = editor / "changes.json"
                journal.write_text(json.dumps({"active_name": "Fixture preset",
                                               "screenshots": {"folder": "/tmp/fixture-images"}}))
                for value in ("Fixture preset", "/tmp/fixture-images", "/" + "home/fixture/file"):
                    with self.assertRaises(SystemExit):
                        git_privacy.check_text(value, git_privacy.private_values())
                journal.write_text("{")
                with self.assertRaises(ValueError):
                    git_privacy.private_values()


class GitFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.repo = root / "working copy"
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(APPDATA=str(root), LOCALAPPDATA=str(root), XDG_CONFIG_HOME=str(root),
                        XDG_DATA_HOME=str(root), GIT_ALLOW_PROTOCOL="file",
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(root / "empty-config"))

        self.device = "fixture-receiver.invalid"
        self.folder = r"X:\Fixture captures\Private stills"
        self.preset = {"name": "Fixture playback choice", "text": "contrast=17\r\nsaturation=-19\nhue=7"}
        self.queued = {"name": "Fixture queued choice", "text": "hue=-11\nbrightness=16"}
        self.previous = {"name": "Fixture previous choice", "text": "gamma=-21\nhue=18"}
        self.preferences = root / "com.edde746" / "Plezy" / "shared_preferences.json"
        self.preferences.parent.mkdir(parents=True)
        self.preferences.write_text(json.dumps({"mpv_config_presets": json.dumps([self.preset])}))
        journal = root / "Plezy MPV Preset Editor" / "changes.json"
        journal.parent.mkdir()
        journal.write_text(json.dumps({"screenshots": {"host": self.device, "folder": self.folder},
                                       "pending": {"after": {"presets": [self.queued]}}}))
        journal.with_name("previous-mpv-settings.json").write_text(
            json.dumps({"mpv_config_presets": json.dumps([self.previous])}))

        self.git("init", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("init", "--bare", "-b", "main", str(root / "remote.git"))
        self.git("remote", "add", "origin", str(root / "remote.git"))
        (self.repo / ".gitignore").write_bytes((GUARD.parents[2] / ".gitignore").read_bytes())
        self.git("add", ".gitignore")
        self.git("commit", "-m", "Initial snapshot")
        subprocess.run([sys.executable, "-I", "-B", GUARD, "--install"],
                       cwd=self.repo, env=self.env, check=True)

    def git(self, *args, blocked=False):
        result = subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        output = result.stdout + result.stderr
        if blocked:
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn("Git blocked", output)
            for secret in (self.device, self.folder, self.preset["name"], self.queued["name"], self.previous["name"],
                           *self.preset["text"].splitlines()):
                self.assertNotIn(secret.casefold(), output.casefold())
        else:
            self.assertEqual(result.returncode, 0, output)
        return result.stdout.strip()


class GitPrivacyTests(GitFixture):
    def test_ignored_exports_and_renamed_settings(self):
        ignored = ["shared_preferences.json", "App/changes.json.bak", "previous-mpv-settings.json",
                   "copy/renamed.json", "mpv.conf", "App/modern-color-schemes.json",
                   "assets/modern-color-schemes.json.old", "assets/settings.json", git_privacy.CATALOG_PATH]
        result = self.git("check-ignore", "--no-index", *ignored)
        self.assertEqual(result.splitlines(), ignored)
        self.env.update(APPDATA=str(self.repo), LOCALAPPDATA=str(self.repo))
        (self.repo / "notes.txt").write_text(self.preferences.read_text())
        self.git("add", "notes.txt")
        self.git("commit", "-m", "Add notes", blocked=True)

    def test_only_exact_reviewed_jam_collection_is_allowed(self):
        # A word in the verified public asset can also occur in a private profile.
        profile = Path(self.env["LOCALAPPDATA"]) / "Plezy MPV Preset Editor" / "changes.json"
        profile.write_text(json.dumps({"screenshots": {"host": "Strawberry"}}))
        asset = self.repo / git_privacy.THEMES_PATH
        asset.parent.mkdir()
        asset.write_bytes((GUARD.parents[2] / git_privacy.THEMES_PATH).read_bytes())
        self.git("add", git_privacy.THEMES_PATH)
        self.git("commit", "-m", "Add public theme library")
        (self.repo / "copy.txt").write_bytes(asset.read_bytes())
        self.git("add", "copy.txt")
        self.git("commit", "-m", "Copy under another name", blocked=True)
        self.git("restore", "--staged", "copy.txt")
        asset.write_text('{"themes":[]}')
        self.git("add", git_privacy.THEMES_PATH)
        self.git("commit", "-m", "Replace with local library", blocked=True)

    def legacy_catalog(self):
        # Reproduce the rules of older revisions in this disposable repository only.
        with (self.repo / ".gitignore").open("a") as rules:
            rules.write("\n!/" + git_privacy.CATALOG_PATH + "\n")
        self.git("add", ".gitignore")
        catalog = self.repo / git_privacy.CATALOG_PATH
        catalog.parent.mkdir()
        return catalog

    def test_catalog_exception_still_blocks_settings(self):
        catalog = self.legacy_catalog()
        catalog.write_text('{"schemaVersion": 2, "themes": []}')
        self.git("add", str(catalog))
        self.git("commit", "-m", "Add sample catalog")
        catalog.write_text('{"mpv_config_presets": []}')
        self.git("add", str(catalog))
        self.git("commit", "-m", "Replace catalog with settings", blocked=True)

    def test_changed_test_digest_cannot_authorize_a_catalog_collision(self):
        catalog = self.legacy_catalog()
        catalog.write_text('{"themes":[]}')
        self.git("add", str(catalog))
        self.git("commit", "-m", "Initial catalog")
        catalog.write_bytes(json.dumps({"themes": [{"name": self.preset["name"]}]}).encode())
        approval = self.repo / "tests/catalog.sha256"
        approval.parent.mkdir()
        approval.write_bytes(hashlib.sha256(catalog.read_bytes()).hexdigest().encode() + b"\n")
        self.git("add", str(catalog), str(approval))
        self.git("commit", "-m", "Change catalog and digest", blocked=True)

    def test_unreviewed_images_and_native_preset_lists(self):
        image = self.repo / "docs/screenshots/sample.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(b"\x89PNG\r\n\x1a\n\0")
        self.git("add", "docs/screenshots/sample.png")
        self.git("commit", "-m", "Add unreviewed screenshot", blocked=True)
        self.git("restore", "--staged", "--", "docs/screenshots/sample.png")
        self.preferences.write_text(json.dumps({"mpv_config_presets": [self.preset]}))
        self.git("commit", "--allow-empty", "-m", self.preset["name"], blocked=True)

    def test_legacy_settings_and_partial_journals(self):
        legacy = [{"key": "fixture-setting", "value": "synthetic-value"}]
        self.preferences.write_text(json.dumps({"mpv_config_entries": json.dumps(legacy)}))
        self.git("commit", "--allow-empty", "-m", "fixture-setting=synthetic-value", blocked=True)
        for field in ("launch_options", "active_name", "subtitles", "global_subtitles", "appearance_theme"):
            (self.repo / "copy.txt").write_text(json.dumps({field: {}}))
            self.git("add", "copy.txt")
            self.git("commit", "-m", "Add local data", blocked=True)
            self.git("restore", "--staged", "--", "copy.txt")

    def test_staged_copies_and_commit_message(self):
        for path, text in (("changes.json", "{}"), ("copy.txt", self.preferences.read_text()),
                           ("notes.md", self.device.upper()), ("notes.md", self.preset["text"]),
                           ("notes.md", json.dumps(json.dumps(self.preset["text"]))),
                           ("notes.md", self.queued["name"]), ("notes.md", self.previous["name"])):
            with self.subTest(path=path):
                (self.repo / path).write_bytes(text.encode())
                self.git("add", "-f", path)
                self.git("commit", "-m", "Add notes", blocked=True)
                self.git("restore", "--staged", "--", path)
        self.git("commit", "--allow-empty", "-m", self.preset["name"], blocked=True)

    def test_forced_adds_and_private_text(self):
        cases = [(".env", "fixture"), ("capture.log", "fixture"), ("notes.md", self.folder),
                 ("notes.md", self.folder.replace("\\", "/")), ("notes.md", json.dumps(self.folder)),
                 ("notes.md", "ghp_" + "x" * 36), ("notes.md", "https://" + "fixture:example@example.invalid/"),
                 ("notes.md", "X:" + r"\Users\Fixture\example"), ("notes.md", "-----BEGIN " + "PRIVATE KEY-----")]
        for path, content in cases:
            with self.subTest(path=path):
                (self.repo / path).write_text(content)
                self.git("add", "-f", path)
                output = self.git("commit", "-m", "Synthetic input", blocked=True)
                self.assertNotIn(content, output)
                self.git("restore", "--staged", "--", path)

    def test_ignored_file_removed_before_push(self):
        self.git("push", "origin", "main")
        baseline = self.git("ls-remote", "origin")
        (self.repo / ".env").write_text("fixture")
        self.git("add", "-f", ".env")
        self.git("commit", "--no-verify", "-m", "Add a local file")
        self.git("rm", ".env")
        self.git("commit", "-m", "Remove the local file")
        self.git("push", "origin", "main", blocked=True)
        self.assertEqual(self.git("ls-remote", "origin"), baseline)

    def test_push_checks_tags_and_intermediate_commits(self):
        notes = self.repo / "notes.md"
        notes.write_text("Ordinary project notes")
        self.git("add", "notes.md")
        self.git("commit", "-m", "Add notes")
        self.git("push", "origin", "main")
        baseline = self.git("ls-remote", "origin")
        self.git("tag", "-a", "sample", "-m", self.device)
        self.git("push", "origin", "refs/tags/sample", blocked=True)
        notes.write_text(self.device)
        self.git("commit", "--no-verify", "-am", "Add detail")
        notes.write_text("Ordinary project notes")
        self.git("commit", "--no-verify", "-am", "Remove detail")
        self.git("push", "origin", "main", blocked=True)
        self.assertEqual(self.git("ls-remote", "origin"), baseline)


class MainSyncTests(GitFixture):
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.repo)
        self.root = self.git("rev-parse", "HEAD")
        self.git("config", "user.email", "fixture@users.noreply.github.com")
        Path(".github/tools").mkdir(parents=True)
        Path(".github/tools/git_privacy.py").write_bytes(GUARD.read_bytes())
        self.git("add", ".github/tools/git_privacy.py")
        self.git("commit", "-m", "Include reviewed guard")
        self.git("push", "-u", "origin", "main")
        self.start = self.git("rev-parse", "HEAD")
        self.remote = self.git("remote", "get-url", "origin")
        self.account = sync_main.REPO.split("/")[0]
        self.metadata = dict(node_id=sync_main.REPO_ID, full_name=sync_main.REPO, visibility="public", private=False,
                             permissions={"push": True},
                             default_branch="main", archived=False)
        run = sync_main.run

        def local_only(*args):
            if args[0] == "gh":
                if args == ("gh", "api", "user"):
                    return json.dumps({"login": self.account})
                self.assertEqual(args, ("gh", "api", f"repos/{sync_main.REPO}"))
                return json.dumps(self.metadata)
            return run(*args)

        for context in (patch.dict(os.environ, self.env, clear=True),
                        patch.multiple(sync_main, PUBLIC_ROOT=self.root, URLS={self.remote}, run=local_only)):
            context.start()
            self.addCleanup(context.stop)

    def advance_remote(self):
        other = self.git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "Remote change")
        self.git("push", "origin", f"{other}:refs/heads/main")
        return other

    def test_visibility_changes_preserve_sync(self):
        for visibility in ("private", "public"):
            self.metadata.update(visibility=visibility, private=visibility == "private")
            remote = self.advance_remote()
            sync_main.sync()
            self.assertEqual(self.git("rev-parse", "HEAD"), remote)
            self.git("commit", "--allow-empty", "-m", "Reviewed update")
            current = self.git("rev-parse", "HEAD")
            sync_main.sync(current)
            self.assertEqual(self.git("rev-parse", "origin/main"), current)

    def test_only_reviewed_main_is_published(self):
        self.git("commit", "--allow-empty", "-m", "Reviewed update")
        self.git("tag", "-a", "local-only", "-m", "Local tag")
        self.git("config", "push.followTags", "true")
        current = self.git("rev-parse", "HEAD")
        sync_main.sync()
        with self.assertRaisesRegex(SystemExit, "reviewed commit"):
            sync_main.sync(self.start)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.start)
        sync_main.sync(current)
        self.assertEqual(self.git("ls-remote", "--refs", "origin"), f"{current}\trefs/heads/main")

    def test_intermediate_private_email_is_held_locally(self):
        self.git("commit", "--allow-empty", "--author=Fixture <private@example.invalid>", "-m", "Local update")
        self.git("commit", "--allow-empty", "-m", "Later update")
        with self.assertRaisesRegex(SystemExit, "email privacy"):
            sync_main.sync(self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("ls-remote", "--refs", "origin"), f"{self.start}\trefs/heads/main")

    def test_fast_forward_preserves_edits_and_stops_on_divergence(self):
        other = self.advance_remote()
        notes = Path("notes.md")
        notes.write_text("Work in progress")
        with self.assertRaisesRegex(SystemExit, "Local changes"):
            sync_main.sync()
        self.assertEqual(notes.read_text(), "Work in progress")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.start)
        notes.unlink()
        sync_main.sync()
        self.assertEqual(self.git("rev-parse", "HEAD"), other)
        remote = self.advance_remote()
        self.git("commit", "--allow-empty", "-m", "Local change")
        local = self.git("rev-parse", "HEAD")
        with self.assertRaisesRegex(SystemExit, "diverged"):
            sync_main.sync(local)
        self.assertEqual(self.git("rev-parse", "HEAD"), local)
        self.assertEqual(self.git("rev-parse", "origin/main"), remote)

    def test_wrong_destination_branch_and_unrelated_history(self):
        self.account = "another-account"
        with self.assertRaisesRegex(SystemExit, "account"):
            sync_main.sync()
        self.account = sync_main.REPO.split("/")[0]
        for change in (dict(visibility="private"), dict(private=True), dict(visibility="internal"),
                       dict(node_id="other"), dict(permissions={"push": False})):
            with self.subTest(change=change), patch.dict(self.metadata, change):
                with self.assertRaisesRegex(SystemExit, "active JAM"):
                    sync_main.sync()
        self.git("remote", "set-url", "--push", "origin", "other")
        with self.assertRaisesRegex(SystemExit, "origin URL"):
            sync_main.sync()
        self.git("remote", "set-url", "--push", "origin", self.remote)
        self.git("switch", "-c", "local-only")
        with self.assertRaisesRegex(SystemExit, "requires main"):
            sync_main.sync()
        self.git("switch", "main")
        unrelated = self.git("commit-tree", "HEAD^{tree}", "-m", "Unrelated root")
        self.git("merge", "--allow-unrelated-histories", "-m", "Local merge", unrelated)
        with self.assertRaisesRegex(SystemExit, "public history"):
            sync_main.sync(self.git("rev-parse", "HEAD"))

    def test_unsafe_intermediate_commit_and_missing_hook(self):
        notes = Path("notes.md")
        notes.write_text(self.device)
        self.git("add", "notes.md")
        self.git("commit", "--no-verify", "-m", "Add notes")
        self.git("rm", "notes.md")
        self.git("commit", "-m", "Remove notes")
        current = self.git("rev-parse", "HEAD")
        with self.assertRaisesRegex(SystemExit, "during push"):
            sync_main.sync(current)
        self.git("config", "hook.jam-privacy-pre-push.enabled", "false")
        with self.assertRaisesRegex(SystemExit, "Missing privacy hook for pre-push"):
            sync_main.sync(current)
        self.git("config", "--unset", "hook.jam-privacy-pre-push.event")
        with self.assertRaisesRegex(SystemExit, "Missing privacy hook"):
            sync_main.sync(current)
        self.assertEqual(self.git("ls-remote", "--refs", "origin"), f"{self.start}\trefs/heads/main")


if __name__ == "__main__":
    unittest.main()
