# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Linux Plezy installations, process discovery and local mpv JSON IPC."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import time
from types import SimpleNamespace


APP_ID = "com.edde746.plezy"
PREFERENCES = "shared_preferences.json"


def _xdg(variable, default):
    path = Path(os.environ.get(variable, ""))
    return path if path.is_absolute() else Path.home() / default


def _flatpak_data():
    return Path.home() / ".var" / "app" / APP_ID / "data"


def _active_profile(data):
    # Flutter path_provider prefers the GTK application ID. It reuses an
    # older executable-name folder only if the ID folder does not exist.
    directory = data / APP_ID
    if not directory.exists():
        directory = data / "plezy"
    return directory / PREFERENCES


def _flatpak_installed():
    try:
        return subprocess.run(["flatpak", "info", "--show-ref", APP_ID], timeout=2,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def candidates():
    native = _active_profile(_xdg("XDG_DATA_HOME", ".local/share"))
    flatpak = _active_profile(_flatpak_data())
    profiles = [native] if native.is_file() and native != flatpak else []
    # Uninstalling a Flatpak normally leaves the old data directory behind.
    if flatpak.is_file() and _flatpak_installed():
        profiles.append(flatpak)
    return profiles


def _choose(root, profiles):
    from tkinter import filedialog, messagebox

    if profiles:
        native = messagebox.askyesnocancel(
            "Choose a Plezy profile",
            "Two Plezy installations have settings. Use the regular Linux installation?\n\n"
            "Choose Yes for native Plezy or AppImage, No for Flatpak, or Cancel to quit.",
            parent=root)
        return None if native is None else profiles[0 if native else 1]
    if not messagebox.askyesno("Find Plezy settings",
                               "Open Plezy once and close it before using Companion. "
                               "If you already did this, would you like to locate shared_preferences.json?",
                               parent=root):
        return None
    chosen = filedialog.askopenfilename(parent=root, title="Select Plezy’s shared_preferences.json",
                                        filetypes=[("Plezy settings", "*.json")])
    return Path(chosen) if chosen else None


def _identifier(preferences):
    return hashlib.sha256(os.fsencode(preferences.resolve())).hexdigest()[:24]


@dataclass(frozen=True)
class Player:
    command: tuple[str, ...]
    data: Path

    def is_file(self):
        return (bool(self.command) and Path(self.command[0]).is_absolute()
                and Path(self.command[0]).is_file() and os.access(self.command[0], os.X_OK))


def discover(root=None, *, choose=None):
    """Return one explicit profile, its own queue and a matching launcher."""
    override = os.environ.get("JAM_PLEZY_PREFERENCES")
    profiles = [Path(override)] if override else candidates()
    if len(profiles) == 1:
        profile = profiles[0]
    elif root is not None:
        profile = (choose or _choose)(root, profiles)
        if profile is None:
            return None
    elif profiles:
        raise ValueError("Multiple Plezy profiles found. Select one with JAM_PLEZY_PREFERENCES.")
    else:
        raise FileNotFoundError("Open Plezy once, then close it before opening Companion.")
    if (not profile.is_absolute() or profile.name != PREFERENCES or profile.parent.name not in (APP_ID, "plezy")
            or not profile.is_file() or profile.is_symlink() or profile.stat().st_uid != os.getuid()):
        raise ValueError("Select an existing Plezy shared_preferences.json in your own plezy or "
                         "com.edde746.plezy folder with JAM_PLEZY_PREFERENCES.")
    data = profile.parent.parent
    if profile != _active_profile(data):
        raise ValueError("The legacy profile is inactive. Choose the com.edde746.plezy folder instead.")
    flatpak = data == _flatpak_data()
    executable = os.environ.get("JAM_PLEZY_EXECUTABLE")
    if executable and flatpak != (executable == "flatpak"):
        raise ValueError("Choose the Plezy launcher that matches the selected profile.")
    if flatpak:
        if (override or not profiles) and not _flatpak_installed():
            raise ValueError("The selected Flatpak is no longer installed. Choose an active Plezy profile.")
        command = (shutil.which("flatpak") or "", "run", APP_ID)
    else:
        command = (executable or shutil.which("plezy") or "",)
    # One queue per profile, including when the user changes XDG_DATA_HOME.
    folder = _xdg("XDG_CONFIG_HOME", ".config") / "Plezy MPV Preset Editor" / _identifier(profile)
    return profile, folder / "changes.json", Player(command, data)


_child = None


def launch(executable):
    global _child
    if not executable.is_file():
        raise OSError("Cannot find Plezy. Set JAM_PLEZY_EXECUTABLE to its full executable path.")
    if plezy_pids():
        raise OSError("Plezy is already starting or open.")
    env = os.environ.copy()
    if executable.data != _flatpak_data():
        env["XDG_DATA_HOME"] = str(executable.data)
    _child = subprocess.Popen(executable.command, env=env, cwd=Path.home(), start_new_session=True)
    return _child.pid


def plezy_pids():
    # Conservatively defer writes for any Plezy under this UID, including
    # wrappers entering a sandbox. The per-profile socket identifies playback.
    global _child
    pids = set()
    if _child is not None:
        if _child.poll() is None:
            pids.add(_child.pid)
        else:
            status = _child.returncode
            _child = None
            if status:
                raise OSError("Plezy closed unexpectedly. Open it directly to check the installation.")
    uid = os.getuid()
    with os.scandir("/proc") as processes:
        for proc in processes:
            if not proc.name.isdecimal():
                continue
            try:
                if proc.stat().st_uid != uid:
                    continue
                with open(proc.path + "/comm", "rb") as command:
                    if command.read().rstrip() == b"plezy":
                        pids.add(int(proc.name))
            except (FileNotFoundError, ProcessLookupError):
                continue
    return pids


def request_close(pids):
    # Wayland does not offer another client a general window-close request.
    # The confirmation asks the user to close Plezy. The editor waits for
    # process exit before flushing and relaunching. Never signal the process.
    if pids != plezy_pids():
        raise OSError("The player changed. Check playback and try again.")


def socket_name(preferences):
    # mpv stores the literal name in Plezy's config. Use the persistent
    # per-user runtime *path*, not a temporary subfolder lost at logout.
    if preferences.parent.parent == _flatpak_data():
        directory = _flatpak_data() / ".jam-ipc"
    else:
        directory = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
        if not directory.is_absolute():
            directory = _xdg("XDG_CACHE_HOME", ".cache") / ".jam-ipc"
    return str(directory / ("jam-" + _identifier(preferences)))


def check_socket_directory(name):
    directory = Path(name).parent
    if len(os.fsencode(name)) > 107 or "\n" in name or "\r" in name:
        raise ValueError("Live playback needs a shorter, single-line Linux socket path.")
    if directory.name == ".jam-ipc":
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    details = directory.stat()
    if (not directory.is_dir() or directory.is_symlink()
            or details.st_uid != os.getuid() or details.st_mode & 0o077):
        raise ValueError("Live playback needs a private Linux runtime directory owned by your account.")


class MpvError(ValueError):
    pass


class Pipe:
    """Bounded mpv requests to a Unix socket owned by a detected player."""

    on_event = None

    def __init__(self, name, allowed_pids):
        self.connection = socket.socket(socket.AF_UNIX)
        try:
            self.connection.settimeout(1.25)
            self.connection.connect(name)
            credentials = self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("iII"))
            pid, uid, _gid = struct.unpack("iII", credentials)
            if uid != os.getuid() or pid not in allowed_pids:
                raise OSError("The MPV connection is owned by a different process.")
            self.pid = SimpleNamespace(value=pid)
        except Exception:
            self.close()
            raise
        self.buffer = bytearray()
        self.request = 0

    def close(self):
        self.connection.close()

    def available(self):
        if self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
            raise OSError("The MPV connection closed.")
        return 0

    def command(self, *command):
        self.request += 1
        payload = json.dumps({"command": command, "request_id": self.request}, ensure_ascii=False)
        deadline = time.monotonic() + 1.25
        self.connection.settimeout(1.25)
        self.connection.sendall(payload.encode("utf-8") + b"\n")
        while (remaining := deadline - time.monotonic()) > 0:
            if b"\n" not in self.buffer:
                self.connection.settimeout(remaining)
                chunk = self.connection.recv(65536)
                if not chunk or len(self.buffer) + len(chunk) > 8 * 1024 * 1024:
                    raise OSError("Incomplete or oversized MPV response.")
                self.buffer.extend(chunk)
                continue
            line, _, self.buffer = self.buffer.partition(b"\n")
            reply = json.loads(line)
            if not isinstance(reply, dict):
                raise OSError("Invalid MPV response.")
            if self.on_event and "event" in reply:
                self.on_event(reply)
                continue
            if reply.get("request_id") == self.request:
                if reply.get("error") != "success":
                    raise MpvError(reply.get("error", "MPV rejected the setting"))
                return reply.get("data")
        raise TimeoutError("MPV stopped responding.")
