# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Windows process discovery, global shortcuts, and local MPV IPC."""

import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass
import hashlib
import json
import msvcrt
from pathlib import Path
import subprocess
import time


kernel = ctypes.WinDLL("kernel32", use_last_error=True)
user = ctypes.WinDLL("user32", use_last_error=True)
controls = ctypes.WinDLL("comctl32", use_last_error=True)


def api(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
        ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
        ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
        ("exe", w.WCHAR * 260),
    ]


snapshot_processes = api(kernel, "CreateToolhelp32Snapshot", w.HANDLE, w.DWORD, w.DWORD)
first_process = api(kernel, "Process32FirstW", w.BOOL, w.HANDLE, ctypes.POINTER(ProcessEntry))
next_process = api(kernel, "Process32NextW", w.BOOL, w.HANDLE, ctypes.POINTER(ProcessEntry))
close_handle = api(kernel, "CloseHandle", w.BOOL, w.HANDLE)
create_mutex = api(kernel, "CreateMutexW", w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
pipe_owner = api(kernel, "GetNamedPipeServerProcessId", w.BOOL, w.HANDLE, ctypes.POINTER(w.ULONG))
pipe_state = api(kernel, "SetNamedPipeHandleState", w.BOOL, w.HANDLE, ctypes.POINTER(w.DWORD),
                 w.LPVOID, w.LPVOID)
peek_pipe = api(kernel, "PeekNamedPipe", w.BOOL, w.HANDLE, w.LPVOID, w.DWORD,
               w.LPVOID, ctypes.POINTER(w.DWORD), w.LPVOID)
enum_callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
enum_windows = api(user, "EnumWindows", w.BOOL, enum_callback, w.LPARAM)
window_pid = api(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
visible = api(user, "IsWindowVisible", w.BOOL, w.HWND)
get_title = api(user, "GetWindowTextW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
post_message = api(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
register_hotkey = api(user, "RegisterHotKey", w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT)
unregister_hotkey = api(user, "UnregisterHotKey", w.BOOL, w.HWND, ctypes.c_int)
map_virtual_key = api(user, "MapVirtualKeyW", w.UINT, w.UINT, w.UINT)
get_key_name = api(user, "GetKeyNameTextW", ctypes.c_int, w.LONG, w.LPWSTR, ctypes.c_int)
get_key_state = api(user, "GetKeyState", w.SHORT, ctypes.c_int)
send_message = api(user, "SendMessageW", w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
monitor_from_rect = api(user, "MonitorFromRect", w.HANDLE, ctypes.POINTER(w.RECT), w.DWORD)
monitor_info = api(user, "GetMonitorInfoW", w.BOOL, w.HANDLE, w.LPVOID)
process_session = api(kernel, "ProcessIdToSessionId", w.BOOL, w.DWORD, ctypes.POINTER(w.DWORD))
current_process_id = api(kernel, "GetCurrentProcessId", w.DWORD)
subclass_callback = ctypes.WINFUNCTYPE(w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM,
                                      ctypes.c_size_t, ctypes.c_size_t)
set_subclass = api(controls, "SetWindowSubclass", w.BOOL, w.HWND, subclass_callback,
                   ctypes.c_size_t, ctypes.c_size_t)
remove_subclass = api(controls, "RemoveWindowSubclass", w.BOOL, w.HWND, subclass_callback, ctypes.c_size_t)
default_subclass = api(controls, "DefSubclassProc", w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
VK_F1 = 0x70
MODIFIER_KEYS = {0x10: MOD_SHIFT, 0x11: MOD_CONTROL, 0x12: MOD_ALT, 0x5B: MOD_WIN, 0x5C: MOD_WIN}
MODIFIER_NAMES = {MOD_CONTROL: "Ctrl", MOD_SHIFT: "Shift", MOD_ALT: "Alt", MOD_WIN: "Win"}
RESERVED_HOTKEYS = {0x5B, 0x5C, 0x7B}  # Windows logo keys alone and F12


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


def caption_icon_center(root):
    """Locate the native small icon in client coordinates, including when maximized."""
    hwnd = int(root.wm_frame(), 16)
    size = user.GetSystemMetrics(49)  # SM_CXSMICON
    x, y = root.winfo_rootx(), root.winfo_rooty() - user.GetSystemMetrics(4) // 2
    # The system menu hit region includes the leading caption margin.
    for offset in range(size * 2, size // 2, -1):
        point = ((y & 0xffff) << 16) | ((x + offset) & 0xffff)
        if send_message(hwnd, 0x84, 0, point) == 3:  # WM_NCHITTEST, HTSYSMENU
            return offset + 1 - size // 2
    return None


def work_area(window, rect=None):
    """Find the nearest available work area, even after a display is unplugged."""
    if rect is None:
        x, y = window.winfo_rootx(), window.winfo_rooty()
        rect = x, y, x + window.winfo_width(), y + window.winfo_height()
    monitor = monitor_from_rect(ctypes.byref(w.RECT(*rect)), 2)
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    if monitor and monitor_info(monitor, ctypes.byref(info)):
        return info.work.left, info.work.top, info.work.right, info.work.bottom
    return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()


@dataclass(frozen=True)
class KeyboardShortcut:
    key: int
    modifiers: int = 0

    @classmethod
    def from_saved(cls, value):
        # The original switcher stored the name of an F key or "Off".
        if isinstance(value, str) and value in ("F7", "F8", "F9", "F10", "F11"):
            return cls(VK_F1 + int(value[1:]) - 1)
        if isinstance(value, dict):
            key, modifiers = value.get("key"), value.get("modifiers")
            if type(key) is int and type(modifiers) is int and 0 < key < 0xFF and 0 <= modifiers <= 0xF:
                return cls(key, modifiers)
        return None

    def saved(self):
        return {"key": self.key, "modifiers": self.modifiers}

    @property
    def label(self):
        if self.key in MODIFIER_KEYS:
            return MODIFIER_NAMES[MODIFIER_KEYS[self.key]]
        scan = map_virtual_key(self.key, 4)  # MAPVK_VK_TO_VSC_EX
        navigation_key = 0x21 <= self.key <= 0x28 or self.key in (0x2D, 0x2E)
        extended = 1 << 24 if scan >> 8 or navigation_key else 0
        buffer = ctypes.create_unicode_buffer(64)
        get_key_name(((scan & 0xFF) << 16) | extended, buffer, len(buffer))
        name = buffer.value or (f"F{self.key - VK_F1 + 1}" if VK_F1 <= self.key <= 0x87 else f"Key {self.key:X}")
        return "+".join([label for flag, label in MODIFIER_NAMES.items() if self.modifiers & flag] + [name])


class PresetHotkeys:
    """Receive Windows hotkey notifications on Tk's event loop."""

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.registered = set()
        self.requested = {}
        self.events = []
        self.handler = subclass_callback(self.on_message)
        if not set_subclass(hwnd, self.handler, 1, 0):
            raise OSError("Windows could not start global shortcuts.")

    def on_message(self, hwnd, message, wparam, lparam, _subclass, _data):
        if message == 0x0312 and wparam in self.registered:  # WM_HOTKEY
            modifiers, key = lparam & 0xF, (lparam >> 16) & 0xFFFF
            if self.requested[wparam] == (modifiers, key):
                self.events.append(wparam)
            return 0
        return default_subclass(hwnd, message, wparam, lparam)

    def update(self, requested):
        if requested != self.requested:
            for slot in self.registered.copy():
                if requested.get(slot) == self.requested[slot]:
                    continue
                unregister_hotkey(self.hwnd, slot)
                self.registered.remove(slot)
            for slot in requested.keys() - self.registered:
                modifiers, key = requested[slot]
                if key not in RESERVED_HOTKEYS and register_hotkey(self.hwnd, slot, modifiers | MOD_NOREPEAT, key):
                    self.registered.add(slot)
            self.requested = requested.copy()
            self.events.clear()
        return requested.keys() - self.registered

    def take_events(self):
        events, self.events = self.events, []
        return events

    def close(self):
        self.update({})
        remove_subclass(self.hwnd, self.handler, 1)


def plezy_pids():
    session, other = w.DWORD(), w.DWORD()
    if not process_session(current_process_id(), ctypes.byref(session)):
        raise ctypes.WinError(ctypes.get_last_error())
    handle = snapshot_processes(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        found = first_process(handle, ctypes.byref(entry))
        if not found:
            raise ctypes.WinError(ctypes.get_last_error())
        pids = set()
        while found:
            if entry.exe.lower() == "plezy.exe":
                if not process_session(entry.pid, ctypes.byref(other)):
                    raise ctypes.WinError(ctypes.get_last_error())
                if other.value == session.value:
                    pids.add(entry.pid)
            found = next_process(handle, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
        return pids
    finally:
        close_handle(handle)


def single_instance(fixture=None):
    name = "Local\\PlezyMpvPresetEditor"
    if fixture is not None:
        name += "-fixture-" + hashlib.sha256(str(fixture).casefold().encode()).hexdigest()
    ctypes.set_last_error(0)
    handle = create_mutex(None, False, name)
    last_error = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(last_error)
    if last_error == 183:
        close_handle(handle)
        return None
    return handle


def request_close(pids):
    windows = []

    @enum_callback
    def collect(hwnd, _):
        pid = w.DWORD()
        window_pid(hwnd, ctypes.byref(pid))
        title = ctypes.create_unicode_buffer(256)
        if pid.value in pids and get_title(hwnd, title, len(title)) and "plezy" in title.value.lower():
            windows.append((bool(visible(hwnd)), hwnd))
        return True

    enum_windows(collect, 0)
    if not windows:
        raise OSError("Plezy’s main window could not be found. Exit Plezy to save queued changes.")
    _, hwnd = max(windows)
    if not post_message(hwnd, 0x10, 0, 0):  # WM_CLOSE
        raise ctypes.WinError(ctypes.get_last_error())


def process_image(pid):
    open_process = api(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    image_name = api(kernel, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD,
                     w.LPWSTR, ctypes.POINTER(w.DWORD))
    handle = open_process(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = w.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not image_name(handle, 0, buffer, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return Path(buffer.value)
    finally:
        close_handle(handle)


def launch(executable):
    return subprocess.Popen([str(executable)], cwd=executable.parent).pid


class MpvError(ValueError):
    pass


class Pipe:
    on_event = None

    def __init__(self, name, allowed_pids):
        self.file = open(name, "r+b", buffering=0)
        self.handle = msvcrt.get_osfhandle(self.file.fileno())
        self.pid = w.ULONG()
        if not pipe_owner(self.handle, ctypes.byref(self.pid)) or self.pid.value not in allowed_pids:
            self.close()
            raise OSError("The MPV connection is owned by a different process.")
        # PIPE_NOWAIT also keeps writes bounded if the player stops consuming commands.
        if not pipe_state(self.handle, ctypes.byref(w.DWORD(1)), None, None):
            self.close()
            raise OSError("Could not configure the MPV connection.")
        self.buffer = bytearray()
        self.request = 0

    def close(self):
        self.file.close()

    def available(self):
        count = w.DWORD()
        if not peek_pipe(self.handle, None, 0, None, ctypes.byref(count), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return count.value

    def command(self, *command):
        self.request += 1
        request = json.dumps({"command": list(command), "request_id": self.request}, ensure_ascii=False)
        payload = memoryview(request.encode("utf-8") + b"\n")
        deadline = time.monotonic() + 1.25
        while payload:
            if time.monotonic() >= deadline:
                raise TimeoutError("MPV did not accept the command.")
            written = self.file.write(payload)
            if not written:
                time.sleep(.01)
                continue
            payload = payload[written:]
        while time.monotonic() < deadline:
            while b"\n" in self.buffer:
                line, _, self.buffer = self.buffer.partition(b"\n")
                reply = json.loads(line.decode("utf-8", errors="replace"))
                if not isinstance(reply, dict):
                    raise OSError("Invalid MPV response.")
                if self.on_event and "event" in reply:
                    self.on_event(reply)
                    continue
                if reply.get("request_id") == self.request:
                    if reply.get("error") != "success":
                        raise MpvError(reply.get("error", "MPV rejected the setting"))
                    return reply.get("data")
            count = self.available()
            if count:
                chunk = self.file.read(min(count, 65536))
                if not chunk or len(self.buffer) + len(chunk) > 8 * 1024 * 1024:
                    raise OSError("Incomplete or oversized MPV response.")
                self.buffer.extend(chunk)
            else:
                time.sleep(0.01)
        raise TimeoutError("MPV stopped responding.")
