# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Platform boundary for window geometry, player startup and shortcuts."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

WINDOWS = sys.platform == "win32"

if WINDOWS:
    from windows import (
        MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MODIFIER_KEYS, RESERVED_HOTKEYS,
        KeyboardShortcut, PresetHotkeys, VK_F1, close_handle, get_key_state, launch,
        plezy_pids, request_close, single_instance, work_area,
    )
    SHORTCUT_SCOPE = "Global"
    ALT_OR_SUPER = 0x20000

    def native_wayland(window):
        return False

    def favorite_key(slot):
        return VK_F1 + slot - 1

    def recorded_key(event):
        if not 0 < event.keycode < 0xFF or event.keycode in (0xE5, 0xE7):
            return None, 0
        modifiers = (MOD_SHIFT if event.state & 1 else 0) | (MOD_CONTROL if event.state & 4 else 0)
        if event.state & 0x20000:
            modifiers |= MOD_ALT
        if get_key_state(0x5B) < 0 or get_key_state(0x5C) < 0:
            modifiers |= MOD_WIN
        return event.keycode, modifiers

else:
    from linux_desktop import (
        MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_SUPER, MODIFIER_KEYS, RESERVED_HOTKEYS, KeyboardShortcut,
        PresetHotkeys, close_handle, current_grab, favorite_key, native_wayland, recorded_key, single_instance,
        work_area,
    )
    from linux_player import launch, plezy_pids, request_close
    SHORTCUT_SCOPE = "In-app"
    ALT_OR_SUPER = MOD_ALT | MOD_SUPER


def shift_only(state):
    # Ignore lock states and the primary button during release.
    if WINDOWS and (get_key_state(0x5B) < 0 or get_key_state(0x5C) < 0):
        return False
    locks = 0x02 | (0x08 | 0x20 if WINDOWS else 0x10)
    return state & ~(locks | 0x100) == 1


def open_folder(value):
    """Open only an existing absolute directory in the desktop file manager."""
    folder = Path(value)
    if not folder.is_absolute():
        raise ValueError("Choose a destination folder with Browse first.")
    if not folder.is_dir():
        raise ValueError("The destination folder is unavailable. Check the drive or choose another folder.")
    if WINDOWS:
        os.startfile(str(folder), "explore")
        return
    command = ["xdg-open"] if shutil.which("xdg-open") else ["gio", "open"]
    try:
        subprocess.run([*command, str(folder)], check=True, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.SubprocessError as error:
        raise OSError("The file manager could not open the folder.") from error


def active_dialog(window):
    """Return the visible Linux dialog that must finish before its owner can hide."""
    if not WINDOWS:
        grab = current_grab(window)
        if grab and window.tk.call("winfo", "viewable", grab):
            top = window.tk.call("winfo", "toplevel", grab)
            if not window.tk.call("wm", "overrideredirect", top):
                return str(top)
    return None


def bind_close(window, close):
    """Honor the modal grab even when a window manager sends a close request."""
    def request():
        dialog = active_dialog(window)
        if dialog and dialog != str(window):
            window.tk.call("raise", dialog)
        else:
            close()

    window.protocol("WM_DELETE_WINDOW", close if WINDOWS else request)


def _valid_bounds(saved):
    return (isinstance(saved, list) and len(saved) == 4
            and all(type(n) is int and abs(n) < 100000 for n in saved)
            and saved[2] > 0 and saved[3] > 0)


def window_bounds(root, saved=None):
    if root.state() != "normal" or not root.winfo_ismapped():
        return None
    if not WINDOWS:
        if root.attributes("-zoomed") or root.attributes("-fullscreen"):
            return None
        # The compositor owns placement. Preserve the last X11 position
        # if this profile is also used in an X11 or XWayland session.
        if native_wayland(root):
            position = saved[:2] if _valid_bounds(saved) else [0, 0]
            return [*position, root.winfo_width(), root.winfo_height()]
    x, y = root.winfo_x(), root.winfo_y()
    if not WINDOWS:
        # On X11 Tk's geometry uses frame coordinates, while winfo_y
        # includes the title bar.
        position = re.fullmatch(r"\d+x\d+\+(-?\d+)\+(-?\d+)", root.geometry())
        if position:
            x, y = map(int, position.groups())
    return [x, y, root.winfo_width(), root.winfo_height()]


def restore_window(root, saved, scale=100):
    valid = _valid_bounds(saved)
    x, y, width, height = saved if valid else (0, 0, 1200, 710)
    if not WINDOWS and not valid:
        # Keep the sidebar and editor visible at larger desktop text sizes.
        factor = max(1, scale / 100)
        width, height = round(width * factor), round(height * factor)
    left, top, right, bottom = work_area(root, (x, y, x + width, y + height))
    # Tk geometry specifies the client size but includes the frame in its position.
    max_width = max(1, right - left - 32)
    max_height = max(1, bottom - top - 64)
    root.minsize(min(550, max_width), min(320, max_height))
    width = min(max(550, width), max_width)
    height = min(max(320, height), max_height)
    if native_wayland(root):
        root.geometry(f"{width}x{height}")
        return
    if not valid:
        x = left + (right - left - width) // 2
        y = top + (bottom - top - height) // 2
    x = max(left, min(x, right - width - 24))
    y = max(top, min(y, bottom - height - 48))
    root.geometry(f"{width}x{height}+{x}+{y}")
