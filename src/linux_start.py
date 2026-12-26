# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Linux launcher, optional per-user Tk dependencies and applications menu entry."""
import ctypes
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tempfile

APP = Path(__file__).resolve().parent
NAME = "JAM Plezy Companion"
ID = "jam-plezy-companion"
LAUNCHER = APP.parent / (NAME + ".sh")
DATA = Path(os.environ.get("XDG_DATA_HOME") or "")
if not DATA.is_absolute():
    DATA = Path.home() / ".local/share"
MENU = DATA / "applications" / (ID + ".desktop")
PYTHON = f"python{sys.version_info.major}.{sys.version_info.minor}"
ARCH = sysconfig.get_config_var("MULTIARCH")
RUNTIME = DATA / ID / (PYTHON + "-" + ARCH)
MARKER = "X-JAM-Plezy-Companion=true"


def _quoted_argument(value):
    # Desktop Entry Exec has two levels of backslash escaping and % field codes.
    if any(c in value for c in "\n\r\t"):
        raise ValueError("Use paths without tabs or line breaks for Companion and Python.")
    escaped = "".join(("\\" if c in '\\"$' + chr(96) else "") + c for c in value)
    return '"' + escaped.replace("\\", "\\\\").replace("%", "%%") + '"'


def menu_entry():
    # GNOME checks the executable before expanding %% in desktop arguments.
    # Pass the absolute script path as one argument to its interpreter.
    command = "/bin/sh " + _quoted_argument(str(LAUNCHER))
    python = os.getenv("JAM_PLEZY_PYTHON")
    if python:
        command = "/usr/bin/env " + _quoted_argument("JAM_PLEZY_PYTHON=" + python) + " " + command
    icon = str(APP / (ID + ".svg")).replace("\\", "\\\\")
    return f"""[Desktop Entry]
Type=Application
Name={NAME}
Comment=Manage Plezy presets and subtitles
Exec={command}
Icon={icon}
Terminal=false
Categories=AudioVideo;Video;
StartupWMClass=Jamplezycompanion
{MARKER}
"""


def menu(remove=False):
    if MENU.is_symlink() or (MENU.exists() and MARKER not in MENU.read_text().splitlines()):
        raise ValueError("Another application uses this menu filename. It has been left alone.")
    if remove:
        MENU.unlink(missing_ok=True)
        print("Menu entry removed. Settings and application files were kept.")
        return
    if not os.access(LAUNCHER, os.X_OK):
        raise ValueError("Allow the .sh launcher to run as a program first.")
    from presets import atomic_write
    atomic_write(MENU, menu_entry().encode())
    print(f"Search for {NAME} in Applications.")


def load_tk(runtime=RUNTIME):
    # System Python first. The private fallback never alters Python or library
    # search paths for Plezy or any other process.
    if not importlib.util.find_spec("tkinter"):
        if os.getenv("JAM_PLEZY_PYTHON"):
            raise ValueError("Choose a Python installation with Tk support for JAM_PLEZY_PYTHON.")
        base = runtime / "usr"
        python = base / "lib" / PYTHON
        for library in (base / "lib" / ARCH / "libtk8.6.so", base / "lib/libBLT.2.5.so.8.6"):
            ctypes.CDLL(str(library), mode=ctypes.RTLD_GLOBAL)
        sys.path[:0] = [str(python), str(python / "lib-dynload")]
        os.environ["TK_LIBRARY"] = str(base / "share/tcltk/tk8.6")
    import tkinter
    return tkinter


def install_tk():
    """Optional Ubuntu 24.04 fallback for machines without system python3-tk."""
    if RUNTIME.exists() or RUNTIME.is_symlink():
        raise ValueError("The private Tk folder already exists. Install python3-tk from Software instead.")
    RUNTIME.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=RUNTIME.parent) as directory:
        staging = Path(directory) / "runtime"
        subprocess.run(["apt-get", "download", "python3-tk", "libtk8.6", "tk8.6-blt2.5", "blt"],
                       cwd=directory, check=True, timeout=150)
        for package in Path(directory).glob("*.deb"):
            subprocess.run(["dpkg-deb", "--extract", package, staging], check=True, timeout=30)
        # Only activate packages after testing this exact interpreter and Tk.
        subprocess.run([sys.executable, "-I", "-B", "-c",
                        "import runpy, sys; from pathlib import Path; "
                        "load = runpy.run_path(sys.argv[1])['load_tk']; "
                        "root = load(Path(sys.argv[2])).Tk(); root.withdraw(); root.destroy()",
                        __file__, str(staging)], check=True, timeout=15)
        staging.rename(RUNTIME)


def main(args):
    if sys.version_info < (3, 10):
        raise ValueError("Install Python 3.10 or newer with python3-tk.")
    sys.path.insert(0, str(APP))
    if args == ["--remove-menu"]:
        return menu(remove=True)
    # Desktop shortcuts may run outside the editor's Python environment.
    # Sending a local command needs neither Tk nor a display connection.
    if args == ["--compare"] or (len(args) == 2 and args[0] == "--favorite"):
        from linux_desktop import send_shortcut
        from presets import FAVORITE_COUNT
        if len(args) == 2 and args[1] not in map(str, range(1, FAVORITE_COUNT + 1)):
            raise ValueError("Choose a favorite from 1 to 6.")
        send_shortcut(FAVORITE_COUNT + 1 if len(args) == 1 else int(args[1]))
        return
    try:
        tk = load_tk()
    except (ImportError, OSError):
        if os.getenv("JAM_PLEZY_PYTHON"):
            raise ValueError("Choose a Python installation with Tk support for JAM_PLEZY_PYTHON.") from None
        if args != ["--setup"]:
            raise ValueError("Install python3-tk or run the launcher with --setup. See the manual.") from None
        install_tk()
        tk = load_tk()
    if args == ["--setup"]:
        return menu()
    import editor
    try:
        editor.main()
    except tk.TclError as error:
        raise ValueError("Check the display and your Python installation. Standard Linux Tk needs X11 "
                         "or XWayland. For native Wayland, use Python built with Wayland Tk.") from error


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ImportError, ValueError, subprocess.SubprocessError) as error:
        detail = str(error) if isinstance(error, ValueError) else (
            "Check the app folder, file permissions and Python installation. See the manual.")
        print(detail, file=sys.stderr)
        if (sys.argv[1:2] not in (["--compare"], ["--favorite"]) and shutil.which("zenity")
                and (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))):
            subprocess.run(["zenity", "--error", "--title", NAME, "--no-markup", "--text", detail])
        sys.exit(1)
