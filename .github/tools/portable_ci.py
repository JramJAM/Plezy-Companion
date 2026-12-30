# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check the native distribution without a player or a real profile."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import package


def fingerprint(files):
    manifest = {path: hashlib.sha256(data).hexdigest() for path, data in files.items()}
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


PROBE = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path('app').resolve()))
import editor
original = editor.Editor
def start(root, *args, **kwargs):
    window = original(root, *args, **kwargs)
    library = window.store.palette
    from theme_library import BUNDLE, decode, partner
    asset = Path("app/assets/JAM Themes.json").resolve()
    expected = decode(asset.read_bytes())["themes"]
    if BUNDLE != asset or list(library.themes) != [item["id"] for item in expected] or library.warning:
        raise ValueError("Expected the installed catalog")
    if library.path.exists():
        raise ValueError("Opening Companion should not create a personal collection")
    root.deiconify()
    root.update_idletasks()
    window.open_themes()
    picker = window.theme_picker
    paired = sum(bool(partner(library.themes, theme)) for theme in library.themes.values()) // 2
    if len(picker.toggles) != paired or len(picker.cards) != len(expected) - paired + 1:
        raise ValueError("Expected the installed themes and System Default")
    if expected:
        catalog_bytes = asset.read_bytes()
        window.remove_theme(expected[0]["id"])
        if len(decode(asset.read_bytes())["themes"]) != len(expected) - 1 or library.path.exists():
            raise ValueError("Removal should edit only the extracted installation")
        asset.write_bytes(catalog_bytes)
        picker.close()
        window.open_themes()
        picker = window.theme_picker
        if len(library.themes) != len(expected):
            raise ValueError("Replacing the installed catalog did not restore its themes")
    picker.close()
    root.after(500, window.close)
    return window
editor.Editor = start
editor.main()
"""


def verify(revision):
    linux = sys.platform.startswith("linux")
    platform = "linux" if linux else "windows"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = package.build(revision, root, linux)
        if linux:
            with tarfile.open(archive) as source:
                source.extractall(root, filter="data")
        else:
            with zipfile.ZipFile(archive) as source:
                source.extractall(root)
        folder = root / package.NAME
        files = {p.relative_to(root).as_posix(): p.read_bytes()
                 for p in folder.rglob("*") if p.is_file()}
        if files != package.collect(revision, linux):
            raise ValueError("Extracted payload differs from Git")
        if linux and not os.access(folder / (package.NAME + ".sh"), os.X_OK):
            raise ValueError("Missing launcher permission")
        prefs, journal = root / "prefs.json", root / "changes.json"
        prefs.write_bytes(b'{"unrelated":42}')
        for name in ("Clean install", "Moved copy é"):
            if name == "Moved copy é":
                legacy = json.loads(journal.read_bytes())
                legacy.update(custom_themes=[{"id": "legacy"}], appearance_theme="legacy")
                journal.write_text(json.dumps(legacy))
            folder = folder.rename(root / name)
            subprocess.run([sys.executable, "-I", "-B", "-c", PROBE, "--fixture", prefs, journal],
                           cwd=folder, timeout=40, check=True)
            if json.loads(prefs.read_bytes()) != {"unrelated": 42} or not json.loads(journal.read_bytes()):
                raise ValueError("Fixture settings did not survive launch")
        if json.loads(journal.read_bytes())["custom_themes"] != [{"id": "legacy"}]:
            raise ValueError("Legacy data changed")
        if "GITHUB_OUTPUT" in os.environ:
            with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                print(f"{platform}={fingerprint(files)}", file=out)
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
                print(f"{revision} · {archive.name} · SHA256 {hashlib.sha256(archive.read_bytes()).hexdigest()}",
                      file=summary)


if __name__ == "__main__":
    verify(os.getenv("GITHUB_SHA", "HEAD"))
