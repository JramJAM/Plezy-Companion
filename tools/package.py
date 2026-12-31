# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Assemble the Windows ZIP or Linux tar.gz from a reviewed Git revision. Never publish or change refs."""
import argparse
from datetime import date
import gzip
import hashlib
from io import BytesIO
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".github/tools"))
from git_privacy import SCREENSHOTS, PRIVATE_TEXT, THEMES_PATH, THEMES_SHA256

NAME = "JAM Plezy Companion"
GPL3_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
LAUNCHER = NAME + ".cmd"
COMMON = (
    "desktop.py", "capture_files.py", "organizer.py", "organizer_view.py",
    "auto_shaders.py", "shader_view.py", "appearance.py", "config_view.py", "workbench.py", "subtitles.py",
    "editor.py", "live.py", "presets.py",
    "settings_validation.py", "show_library.py", "shows.py", "switcher.py",
    "theme_dialogs.py", "theme_library.py", "theme_picker.py", "viewport.py",
)
CONTROLLERS = ("editor_core.py", "playback.py", "module_settings.py")
RUNTIME = COMMON + (
    "windows.py", "windows_appearance.py",
)
LINUX = COMMON + (
    "linux_appearance.py", "linux_desktop.py", "linux_player.py", "linux_start.py",
    "linux_shortcuts.py", "jam-plezy-companion.svg",
)
WAYLAND = (
    "wayland_editor.py", "wayland_playback.py", "wayland_switcher.py",
    "wayland_themes.py", "wayland_modules.py", "wayland_organizer.py",
)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, timeout=30)


def collect(tree, linux=False):
    def read(path):
        data = git("cat-file", "blob", f"{tree}:{path}")
        if path in SCREENSHOTS:
            if hashlib.sha256(data).hexdigest() != SCREENSHOTS[path]:
                raise ValueError("An image differs from the approved screenshot.")
        else:
            text = data.decode("utf-8-sig")
            if PRIVATE_TEXT.search(text) or "\0" in text:
                raise ValueError("Unexpected private or binary content in the distribution.")
            if path.endswith(".py"):
                compile(text, path, "exec")
            if path.endswith(".cmd"):
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        return data

    manual = read("README.md")
    images = re.findall(r"!\[[^]]*\]\(([^)]+)\)", manual.decode("utf-8"))
    # The guard also retains exact fingerprints for images from earlier releases.
    present = set(git("ls-tree", "-r", "--name-only", tree, "docs/screenshots").decode().splitlines())
    if not images or set(images) != present or not present.issubset(SCREENSHOTS):
        raise ValueError("The manual and reviewed screenshot list differ.")
    launcher = NAME + ".sh" if linux else LAUNCHER
    # Older reviewed trees use App for both source and distribution.
    source = "src/" if git("ls-tree", tree, "src/editor.py") else "App/"
    entry = read(launcher)
    # Map both the checkout launcher and legacy portable launchers.
    old = source.rstrip("/").encode()
    prefix = b")/" if linux else b"%~dp0"
    entry = entry.replace(prefix + old, prefix + b"app")
    entry = entry.replace(b"the " + old + b" folder", b"the app folder").replace(
        b"Restore the checkout and keep src", b"Extract the entire ZIP and keep app")
    if prefix + b"app" not in entry or prefix + old in entry:
        raise ValueError("Check the portable launcher paths.")
    files = {launcher: entry, "app/README.md": manual}
    # Keep historical builds faithful to their own revision. Never substitute
    # the working copy's license for a missing or damaged release file.
    if b"GPL-3.0-or-later" in entry or git("ls-tree", tree, "LICENSE"):
        license_text = read("LICENSE")
        if hashlib.sha256(license_text).hexdigest() != GPL3_SHA256:
            raise ValueError("Expected the complete, unmodified GNU GPL version 3.")
        files["app/LICENSE"] = license_text
    for name in (LINUX if linux else RUNTIME):
        files["app/" + name] = read(source + name)
    # Keep older reviewed revisions buildable. Once a launcher imports
    # the new interface all its modules are required, even if one is missing.
    if b"from editor_core import" in files["app/editor.py"]:
        for name in CONTROLLERS:
            files["app/" + name] = read(source + name)
    if linux and b"import wayland_editor" in files["app/linux_start.py"]:
        for name in WAYLAND:
            files["app/" + name] = read(source + name)
    if git("ls-tree", tree, THEMES_PATH):
        asset = read(THEMES_PATH)
        if hashlib.sha256(asset).hexdigest() != THEMES_SHA256:
            raise ValueError("Unexpected JAM Themes collection.")
        files["app/" + THEMES_PATH] = asset
    elif b"PaletteLibrary" in files["app/theme_library.py"]:
        raise ValueError("Missing JAM Themes collection.")
    # Preserve the bundled catalog only when rebuilding revisions that shipped it.
    catalog = "modern-color-schemes.json"
    legacy_path = ("assets/" if source == "src/" else "App/") + catalog
    if git("ls-tree", tree, legacy_path):
        files["app/" + catalog] = read(legacy_path)
    for path in sorted(set(images)):
        files["app/" + path] = read(path)
    return {NAME + "/" + key: value for key, value in files.items()}


def stage(files, destination):
    """Write exactly the verified portable file list without merging with an installation."""
    (destination / NAME).mkdir(parents=True, exist_ok=False)
    for relative, data in files.items():
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(data)
        if path.suffix == ".sh":
            path.chmod(0o755)
    return destination / NAME


def build(revision, destination, linux=False, unpacked=False):
    tree = git("rev-parse", "--verify", "--end-of-options", revision + "^{tree}").decode().strip()
    files = collect(tree, linux)
    if unpacked:
        return stage(files, destination)
    buffer = linux_archive(files) if linux else windows_archive(files)
    destination.mkdir(parents=True, exist_ok=True)
    platform, suffix = ("Linux", ".tar.gz") if linux else ("Windows", ".zip")
    path = destination / f"{NAME}-{platform}-{date.today():%Y%m%d}{suffix}"
    with path.open("xb") as out:
        out.write(buffer.getvalue())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != hashlib.sha256(buffer.getvalue()).hexdigest():
        raise OSError("The written archive failed the checksum check.")
    print(f"{path.name}  {len(files)} files  tree {tree}  SHA256 {digest}")
    return path


def linux_archive(files):
    buffer = BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as compressed:
        with tarfile.open(mode="w", fileobj=compressed) as archive:
            for path, data in sorted(files.items()):
                entry = tarfile.TarInfo(path)
                entry.mode = 0o755 if path.endswith(".sh") else 0o644
                entry.size = len(data)
                archive.addfile(entry, BytesIO(data))
    buffer.seek(0)
    with tarfile.open(mode="r:gz", fileobj=buffer) as archive:
        if (archive.getnames() != sorted(files)
                or any(not item.isfile() or archive.extractfile(item).read() != files[item.name]
                       or item.mode != (0o755 if item.name.endswith(".sh") else 0o644)
                       for item in archive)):
            raise ValueError("Linux archive validation failed.")
    return buffer


def windows_archive(files):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, data in sorted(files.items()):
            # Fixed attributes make repeat builds of the same revision comparable.
            entry = zipfile.ZipInfo(path)
            entry.create_system = 0
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(buffer) as archive:
        if (archive.testzip() or sorted(archive.namelist()) != sorted(files)
                or any(archive.read(name) != data for name, data in files.items())):
            raise ValueError("Archive validation failed.")
    return buffer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linux", action="store_true", help="Build the native Linux tar.gz")
    parser.add_argument("--revision", default="HEAD", help="Reviewed commit or a staged tree for pre-commit checks")
    parser.add_argument("--stage", action="store_true", help="Create a runnable folder instead of an archive")
    parser.add_argument("--output", type=Path, help="Use a fresh parent directory")
    args = parser.parse_args()
    platform = "linux" if args.linux else "windows"
    output = args.output or ROOT / "dist" / (platform if args.stage else "packages")
    print(build(args.revision, output, args.linux, args.stage))
