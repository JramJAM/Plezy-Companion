# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Focused shortcuts and explicit desktop commands without system-wide key monitoring."""
from dataclasses import dataclass
import errno
import hashlib
import os
import socket
import struct


def configure_editing(root):
    # X11 Tk normally maps Ctrl+A to the beginning of the line. Home still
    # serves that purpose, and Ctrl+/ remains available for Select All.
    keys = ("<Control-a>", "<Control-Lock-A>")
    root.event_delete("<<LineStart>>", *keys)
    root.event_add("<<SelectAll>>", *keys)

    def bind_paste(widget):
        # ttk.Entry already replaces the selection. Keep middle-click paste
        # and the X11 primary selection separate from the clipboard.
        if widget.winfo_class() in ("Text", "Entry"):
            widget.bind("<<Paste>>", paste_selection)
        for child in widget.winfo_children():
            bind_paste(child)

    bind_paste(root)


def paste_selection(event):
    import tkinter as tk

    widget = event.widget
    multiline = isinstance(widget, tk.Text)
    selected = widget.tag_ranges("sel") if multiline else widget.selection_present()
    if not selected or widget["state"] != "normal":
        return
    try:
        value = widget.clipboard_get()
    except tk.TclError:
        return "break"
    if not value or "\0" in value:
        return "break"
    if multiline:
        widget.edit_separator()
        widget.mark_set("insert", "sel.first")
        widget.replace("sel.first", "sel.last", value.replace("\r\n", "\n"))
        widget.edit_separator()
        widget.see("insert")
    else:
        widget.icursor("sel.first")
        widget.delete("sel.first", "sel.last")
        widget.insert("insert", value)
    return "break"


def native_wayland(window):
    # WAYLAND_DISPLAY can be present even when Tk is using XWayland.
    return window.tk.call("tk", "windowingsystem") == "wayland"


def _wslg_display():
    # WSL can also use a separate X server or a disposable test display.
    if os.getenv("DISPLAY") not in (":0", ":0.0"):
        return False
    try:
        return os.path.samefile("/tmp/.X11-unix/X0", "/mnt/wslg/.X11-unix/X0")
    except OSError:
        return False


def manage_switcher(root, window):
    """Let editor dialogs take precedence over the always-on-top switcher."""
    import tkinter as tk

    # Native Wayland has no global stacking order or always-on-top request.
    if native_wayland(window):
        return
    window.attributes("-topmost", True)
    if _wslg_display():
        # WSLg can map utility windows at the Windows minimized position
        # (-32000, -32000). Give the first normal window a visible origin.
        left, top, _, _ = work_area(root)
        window.geometry(f"+{left + 32}+{top + 32}")
    else:
        window.attributes("-type", "utility")
    pinned = True
    pending = None

    def update():
        nonlocal pinned, pending
        pending = None
        if not window.winfo_exists():
            return
        # Tk's directory browser is a Tcl window without a Python widget.
        # Check all mapped windows, keeping the switcher's own children above it.
        above = True
        for name in root.tk.call("wm", "stackorder", root):
            if str(name) in (str(root), str(window)) or str(name).startswith(f"{window}."):
                continue
            if not root.tk.call("wm", "overrideredirect", name):
                above = False
                break
        if above != pinned:
            pinned = above
            window.attributes("-topmost", pinned)
            if window.winfo_viewable():
                # Changing the hint alone can leave the old XWayland stacking order.
                if pinned:
                    window.lift()
                else:
                    window.lower()

    def schedule(event):
        nonlocal pending
        if event.widget is window and event.type == tk.EventType.Destroy:
            if pending is not None:
                root.after_cancel(pending)
                pending = None
        elif isinstance(event.widget, (tk.Toplevel, str)) and pending is None and window.winfo_exists():
            pending = root.after_idle(update)

    for sequence in ("<Map>", "<Unmap>", "<Destroy>"):
        root.bind_all(sequence, schedule, add="+")


def current_grab(window):
    # grab_current() raises KeyError for Tcl-only dialogs and dropdowns.
    return str(window.tk.call("grab", "current", window))


def nearest_area(areas, rect):
    x, y, right, bottom = rect

    def distance(area):
        left, top, r, b = area
        dx = min(r, right) - max(left, x)
        dy = min(b, bottom) - max(top, y)
        return -max(0, dx) * max(0, dy), min(0, dx)**2 + min(0, dy)**2

    return min(areas, key=distance)


def work_area(window, rect=None):
    screen = (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
    if native_wayland(window):
        # Use Tk's logical screen size. GTK's scaled monitor coordinates
        # cannot locate a surface positioned by the compositor.
        return screen
    if rect is None:
        x, y = window.winfo_rootx(), window.winfo_rooty()
        rect = x, y, x + window.winfo_width(), y + window.winfo_height()
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        areas = []
        for index in range(display.get_n_monitors()):
            monitor = display.get_monitor(index)
            bounds = monitor.get_workarea()
            scale = monitor.get_scale_factor()
            area = tuple(n * scale for n in (bounds.x, bounds.y, bounds.x + bounds.width, bounds.y + bounds.height))
            if 0 <= area[0] < area[2] <= screen[2] and 0 <= area[1] < area[3] <= screen[3]:
                areas.append(area)
        if areas:
            return nearest_area(areas, rect)
    except (ImportError, ValueError, AttributeError, RuntimeError):
        pass
    return screen


MOD_SHIFT, MOD_CONTROL, MOD_ALT, MOD_SUPER = 1, 4, 8, 64
MODIFIERS = {MOD_CONTROL: "Ctrl", MOD_SHIFT: "Shift", MOD_ALT: "Alt", MOD_SUPER: "Super"}
MODIFIER_KEYS = {name + suffix: mask for name, mask in (
    ("Shift", MOD_SHIFT), ("Control", MOD_CONTROL), ("Alt", MOD_ALT), ("Super", MOD_SUPER)
) for suffix in ("_L", "_R")}
RESERVED_HOTKEYS = set(MODIFIER_KEYS) | {"Caps_Lock", "Num_Lock", "ISO_Level3_Shift"}


def favorite_key(slot):
    return f"F{slot}"


def recorded_key(event):
    key = event.keysym
    if key in ("??", "NoSymbol", ""):
        return None, 0
    if key == "ISO_Left_Tab":
        key = "Tab"
    if len(key) == 1:
        key = key.upper()
    return key, event.state & sum(MODIFIERS)


@dataclass(frozen=True)
class KeyboardShortcut:
    key: str
    modifiers: int = 0

    @classmethod
    def from_saved(cls, value):
        if isinstance(value, dict):
            key, modifiers = value.get("keysym"), value.get("modifiers")
            if (isinstance(key, str) and 0 < len(key) <= 64 and key.isprintable()
                    and type(modifiers) is int and not modifiers & ~sum(MODIFIERS)
                    and key not in RESERVED_HOTKEYS):
                return cls(key, modifiers)
        return None

    def saved(self):
        return {"keysym": self.key, "modifiers": self.modifiers}

    @property
    def label(self):
        return "+".join([name for bit, name in MODIFIERS.items() if self.modifiers & bit] + [self.key])


class PresetHotkeys:
    def __init__(self, root):
        self.root = root
        self.requested = {}
        self.events = []
        self.registered = set()
        self.binding = root.bind_class("JamPlayback", "<KeyPress>", self.press)

    def update(self, requested):
        if self.requested != requested:
            self.events.clear()
            self.requested = requested.copy()
            self.registered = set()
            seen = set()
            for slot, key in requested.items():
                if key not in seen:
                    self.registered.add(slot)
                    seen.add(key)
            if requested:
                self.attach(self.root)
        return requested.keys() - self.registered

    @staticmethod
    def add_binding(widget):
        # Handle the shortcut before class bindings can edit a field.
        if "JamPlayback" not in widget.bindtags():
            widget.bindtags(("JamPlayback", *widget.bindtags()))

    def attach(self, widget):
        self.add_binding(widget)
        for child in widget.winfo_children():
            self.attach(child)

    def press(self, event):
        if current_grab(self.root):
            return
        key, modifiers = recorded_key(event)
        for slot in self.registered:
            if self.requested[slot] == (modifiers, key):
                self.events.append(slot)
                return "break"

    def take_events(self):
        events, self.events = self.events, []
        return events

    def close(self):
        self.update({})
        self.root.unbind_class("JamPlayback", "<KeyPress>")
        self.root.deletecommand(self.binding)


def address(fixture=None):
    # Linux abstract namespace releases the name on exit, even after a crash.
    suffix = "" if fixture is None else "-" + hashlib.sha256(os.fsencode(fixture)).hexdigest()
    return f"\0jam-plezy-{os.getuid()}{suffix}"


def single_instance(fixture=None):
    server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
        server.setblocking(False)
        server.bind(address(fixture))
    except OSError as error:
        server.close()
        if error.errno == errno.EADDRINUSE:
            return None
        raise
    return server


def close_handle(server):
    server.close()


def send_shortcut(slot):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.settimeout(.25)
        client.sendto(bytes([slot]), address())


def receive_shortcut(server):
    """Read one command with kernel-supplied credentials from our own user."""
    size = struct.calcsize("3i")
    try:
        data, fields, flags, _ = server.recvmsg(1, socket.CMSG_SPACE(size))
    except BlockingIOError:
        return None
    if flags or len(data) != 1:
        return None
    for level, kind, payload in fields:
        if level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS and len(payload) == size:
            _, uid, _ = struct.unpack("3i", payload)
            if uid == os.getuid():
                return data[0]
    return None


def listen(server, editor):
    """Route custom GNOME shortcuts through the same active-video checks."""
    import tkinter as tk

    def receive(*_):
        slot = receive_shortcut(server)
        if editor.hotkeys and slot in editor.hotkeys.registered and not current_grab(editor.root):
            editor.hotkeys.events.append(slot)

    editor.root.tk.createfilehandler(server, tk.READABLE, receive)
    editor.root.bind("<Destroy>", lambda event: editor.root.tk.deletefilehandler(server)
                     if event.widget is editor.root and server.fileno() >= 0 else None, add="+")
