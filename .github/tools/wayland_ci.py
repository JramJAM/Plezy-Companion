# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Open an extracted Linux package on Wayland, independent of Tk and X11."""
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import package


def probe(archive, root):
    with tarfile.open(archive) as source:
        source.extractall(root, filter="data")
    folder = (root / package.NAME).rename(root / "Moved copy é")
    launcher = folder / (package.NAME + ".sh")
    env = dict(os.environ, HOME=str(root), XDG_CONFIG_HOME=str(root / "config"),
               XDG_CACHE_HOME=str(root / "cache"), XDG_DATA_HOME=str(root / "data"),
               GSETTINGS_BACKEND="memory", XDG_SESSION_TYPE="wayland")
    for key in ("DISPLAY", "GDK_BACKEND", "JAM_PLEZY_UI", "JAM_PLEZY_PYTHON"):
        env.pop(key, None)
    prefs, journal = root / "prefs.json", root / "journal.json"
    prefs.write_bytes(b'{"unrelated":42}')
    subprocess.run([launcher, "--setup"], cwd=root, env=env, check=True, timeout=15)
    entry = root / "data/applications/jam-plezy-companion.desktop"
    if str(launcher) not in entry.read_text():
        raise ValueError("Wrong menu launcher")
    subprocess.run([launcher, "--remove-menu"], cwd=root, env=env, check=True, timeout=15)
    if entry.exists():
        raise ValueError("Menu removal failed")
    # Only the isolated test client emits a trace. Verify an actual buffer
    # attachment, not just the presence of a socket variable or a live PID.
    with tempfile.TemporaryFile() as trace:
        process = subprocess.Popen([launcher, "--fixture", prefs, journal], cwd=root, stderr=trace,
                                   env=dict(env, WAYLAND_DEBUG="client"))
        try:
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline and process.poll() is None:
                time.sleep(.1)
                data = os.pread(trace.fileno(), 2**20, 0)
                if (b'.set_title("JAM Plezy Companion")' in data and
                        b'.set_app_id("jam-plezy-companion")' in data and b".attach(wl_buffer" in data):
                    break
            else:
                raise ValueError("The extracted launcher did not map the Wayland editor")
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=5)
    if prefs.read_bytes() != b'{"unrelated":42}':
        raise ValueError("Opening the fixture changed the preferences")
    print("Extracted launcher mapped the native Wayland editor without DISPLAY.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = Path(sys.argv[1]) if len(sys.argv) == 2 else package.build("HEAD", root, linux=True)
        probe(archive, root)
