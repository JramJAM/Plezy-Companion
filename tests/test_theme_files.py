# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Use only disposable installed and personal catalogs."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from theme_library import PaletteLibrary, SOURCE, partner, read_import
from theme_samples import samples


class ThemeFiles(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.journal = self.root / "profile" / "changes.json"
        self.personal = self.journal.with_name("User Themes.json")
        self.defaults = self.root / "app" / "assets" / "JAM Themes.json"
        self.defaults.parent.mkdir(parents=True)
        bundle = patch("theme_library.BUNDLE", self.defaults)
        bundle.start()
        self.addCleanup(bundle.stop)
        self.input = self.root / "incoming.json"

    def write(self, path, items, **extras):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"themes": items, **extras}), encoding="utf-8")
        return path.read_bytes()

    def saved(self, path, count):
        data = path.read_bytes()
        doc = json.loads(data)
        self.assertEqual([pair for pair in json.loads(data, object_pairs_hook=list) if pair[0] == "Source"],
                         [("Source", SOURCE)])
        self.assertEqual(len(doc["themes"]), count)
        self.assertNotIn("jamDefaultThemes", doc)
        return doc

    def test_replace_installed_catalog_without_reconciling_or_copying(self):
        items = samples(17)
        obsolete = self.journal.with_name("color-themes-v1.json")
        original = self.write(obsolete, items, jamDefaultThemes=["sample-0"])
        installed = self.write(self.defaults, items[:10], extra={"preserve": 42})
        library = PaletteLibrary(self.journal)
        self.assertEqual(len(library.themes), 10)
        self.assertFalse(self.personal.exists())
        self.assertIn("Skipped 10", library.add([self.defaults]))
        self.assertFalse(self.personal.exists())
        self.write(self.input, items[10:13])
        self.assertIn("Added 3", library.add([self.input]))
        self.assertEqual(len(library.themes), 13)
        self.assertEqual(self.defaults.read_bytes(), installed)
        self.assertEqual([t["id"] for t in self.saved(self.personal, 3)["themes"]],
                         [t["id"] for t in items[10:13]])
        personal = self.personal.read_bytes()
        for item in items[:2]:
            library.remove(item["id"])
        self.assertEqual(len(library.themes), 11)
        self.assertEqual(self.saved(self.defaults, 8)["extra"], {"preserve": 42})
        self.assertEqual(self.personal.read_bytes(), personal)
        self.write(self.defaults, items[13:])
        library.reload()
        self.assertEqual(set(library.themes), {t["id"] for t in items[10:]})
        self.defaults.write_bytes(installed)
        self.assertEqual(len(PaletteLibrary(self.journal).themes), 13)
        self.assertEqual(self.personal.read_bytes(), personal)
        self.personal.unlink()
        self.assertEqual(len(PaletteLibrary(self.journal).themes), 10)
        self.assertFalse(self.personal.exists())
        self.assertEqual(obsolete.read_bytes(), original)

    def test_case_insensitive_override_and_cross_file_pair(self):
        dark, light, same_name = samples(3)
        dark.update(name="Stone", pairedThemeId=light["id"])
        light.update(name="Stone", pairedThemeId=dark["id"])
        same_name.update(name="Stone")
        installed = self.write(self.defaults, [dark, light], catalogNote="Installed")
        override = dict(dark, id=dark["id"].upper(), description="Personal", extra=27)
        self.write(self.input, [override, same_name])
        library = PaletteLibrary(self.journal)
        library.add([self.input])
        self.assertEqual(self.defaults.read_bytes(), installed)
        self.assertEqual(len(library.themes), 3)
        self.assertNotIn(dark["id"], library.themes)
        self.assertEqual(partner(library.themes, library.themes[light["id"]]).description, "Personal")
        self.assertEqual(self.saved(self.personal, 2)["themes"][0]["extra"], 27)
        for kind, count in (("single", 1), ("pair", 2), ("collection", 3), ("split", 2)):
            dest = self.root if kind == "split" else self.root / (kind + ".json")
            paths = library.export(dest, override["id"], kind)
            self.assertEqual(len(read_import(paths)), count)
            for path in paths:
                self.saved(path, 1 if kind == "split" else count)
        library.remove(override["id"])
        self.assertIn(dark["id"], library.themes)
        self.assertNotIn(override["id"], library.themes)
        library.remove(same_name["id"])
        self.saved(self.personal, 0)
        self.assertEqual(self.defaults.read_bytes(), installed)
        library.remove(light["id"])
        library.remove(dark["id"])
        self.saved(self.defaults, 0)
        self.assertFalse(PaletteLibrary(self.journal).themes)

    def test_independent_failures_and_stale_edits(self):
        first, second = samples(2)
        library = PaletteLibrary(self.journal)
        self.assertTrue(library.missing)
        self.assertFalse(library.warning)
        self.write(self.input, [second])
        with self.assertRaisesRegex(ValueError, "Restore JAM"):
            library.add([self.input])
        self.assertFalse(self.defaults.exists())
        self.assertFalse(self.personal.exists())
        self.defaults.write_bytes(b"{")
        library.reload()
        self.assertIn("Cannot read JAM", library.warning)
        library.add([self.input])
        self.assertEqual(list(library.themes), [second["id"]])
        library.remove(second["id"])
        self.assertEqual(self.defaults.read_bytes(), b"{")
        original = self.write(self.defaults, [first])
        self.personal.write_bytes(b"bad")
        library.reload()
        self.assertEqual(list(library.themes), [first["id"]])
        with self.assertRaisesRegex(OSError, "User Themes"):
            library.add([self.input])
        library.remove(first["id"])
        self.assertEqual(self.personal.read_bytes(), b"bad")
        self.personal.unlink()
        self.defaults.write_bytes(original)
        library.reload()
        stale = PaletteLibrary(self.journal)
        library.add([self.input])
        with self.assertRaisesRegex(OSError, "changed"):
            stale.remove(first["id"])
        with self.assertRaisesRegex(OSError, "changed"):
            stale.add([self.input])
        self.assertEqual(self.defaults.read_bytes(), original)
        personal = self.personal.read_bytes()
        self.defaults.unlink()
        with self.assertRaisesRegex(OSError, "changed"):
            library.remove(second["id"])
        self.assertEqual(self.personal.read_bytes(), personal)
        replacement = self.write(self.defaults, [dict(first, name="Replacement")])
        with self.assertRaisesRegex(OSError, "changed"):
            library.remove(first["id"])
        library.reload()
        self.defaults.chmod(0o444)
        try:
            with self.assertRaisesRegex(OSError, "JAM Themes.json.*read-only"):
                library.remove(first["id"])
        finally:
            self.defaults.chmod(0o644)
        self.assertEqual(self.defaults.read_bytes(), replacement)
        self.assertEqual(self.personal.read_bytes(), personal)
        with patch("theme_library.os.replace", side_effect=OSError("Write failed")):
            with self.assertRaisesRegex(OSError, "Write failed"):
                library.remove(second["id"])
        self.assertEqual(self.personal.read_bytes(), personal)
        self.assertIn(second["id"], library.themes)
        self.assertEqual(list(self.personal.parent.iterdir()), [self.personal])
