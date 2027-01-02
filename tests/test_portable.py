# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Portable layouts must work with no source checkout beside them."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("portable", ROOT / "tools/package.py")
portable = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portable)


class PortableTests(unittest.TestCase):
    def test_stage_each_platform(self):
        def read_tree(command, *args):
            if command == "ls-tree":
                if "--name-only" in args:
                    return "\n".join(p.relative_to(ROOT).as_posix() for p in (ROOT / args[-1]).iterdir()).encode()
                return args[-1].encode() if (ROOT / args[-1]).is_file() else b""
            return (ROOT / args[-1].split(":", 1)[1]).read_bytes()

        for linux in (False, True):
            with self.subTest(linux=linux), tempfile.TemporaryDirectory() as tmp:
                with patch.object(portable, "git", read_tree):
                    files = portable.collect("tree", linux)
                folder = portable.stage(files, Path(tmp))
                launcher = portable.NAME + (".sh" if linux else ".cmd")
                self.assertEqual({f.name for f in folder.iterdir()}, {"app", launcher})
                content = (folder / launcher).read_text()
                self.assertIn(")/app" if linux else "%~dp0app", content)
                self.assertNotIn("src", content)
                app = folder / "app"
                self.assertEqual((app / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
                self.assertIn("GPL-3.0-or-later", content)
                self.assertIn("GPL-3.0-or-later", (app / "README.md").read_text(encoding="utf-8"))
                for module in app.glob("*.py"):
                    self.assertEqual(module.read_bytes(), (ROOT / "src" / module.name).read_bytes())
                self.assertEqual((app / "linux_start.py").exists(), linux)
                self.assertEqual((app / "windows.py").exists(), not linux)
                for module in (ROOT / "src").glob("wayland_*.py"):
                    self.assertEqual((app / module.name).exists(), linux)
                for module in ("editor_core.py", "playback.py", "module_settings.py"):
                    self.assertTrue((app / module).is_file())
                for name in ("editor.py", "auto_shaders.py", "shader_view.py", "organizer.py", "organizer_view.py", "capture_files.py",
                             "theme_library.py", "theme_picker.py", "theme_dialogs.py", "README.md"):
                    self.assertTrue((app / name).is_file())
                self.assertEqual(list(folder.rglob("modern-color-schemes.json")), [])
                self.assertEqual((app / portable.THEMES_PATH).read_bytes(), (ROOT / portable.THEMES_PATH).read_bytes())
                self.assertIn("`app/README.md`", (app / "README.md").read_text(encoding="utf-8"))
                self.assertEqual((app / "README.md").read_bytes(), (ROOT / "README.md").read_bytes())
                images = app / "docs/screenshots"
                self.assertEqual({p.name for p in images.iterdir()},
                                 {p.name for p in (ROOT / "docs/screenshots").iterdir()})
                self.assertTrue((images / "workspace-shaders.png").is_file())
                for image in images.iterdir():
                    relative = image.relative_to(app).as_posix()
                    self.assertEqual(hashlib.sha256(image.read_bytes()).hexdigest(), portable.SCREENSHOTS[relative])
                with self.assertRaises(FileExistsError):
                    portable.stage(files, Path(tmp))
