# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read Windows Personalization and update Windows frames and notifications."""
import ctypes as c
from ctypes import wintypes as w
import uuid
import winreg

SYMBOL_FAMILY = "Segoe UI Symbol"
SYSTEM_NAME = "Windows"


def setting(path, name, default):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\" + path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return default


class AppearanceSource:
    """Windows.UI.ViewManagement.UISettings.GetColorValue via its public COM ABI."""
    def __init__(self, root):
        self.api = c.windll.combase
        self.instance = c.c_void_p()
        self.initialized = self.api.RoInitialize(0) >= 0
        name = "Windows.UI.ViewManagement.UISettings"
        string, obj = c.c_void_p(), c.c_void_p()
        try:
            if self.api.WindowsCreateString(name, len(name), c.byref(string)) < 0:
                return
            if self.api.RoActivateInstance(string, c.byref(obj)) < 0:
                return
            iid = c.create_string_buffer(uuid.UUID("03021be4-5254-4781-8194-5168f7d06d7b").bytes_le)
            self.call(obj, 0, (c.c_void_p, c.POINTER(c.c_void_p)), iid, c.byref(self.instance))
        finally:
            if obj: self.call(obj, 2, ())
            if string: self.api.WindowsDeleteString(string)

    @staticmethod
    def call(obj, index, types, *args):
        table = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(c.c_long, c.c_void_p, *types)(table[index])(obj, *args)

    def get(self, role, fallback):
        from appearance import rgb
        rgba = (c.c_ubyte * 4)()
        if self.instance and self.call(self.instance, 6, (c.c_int, c.c_void_p), role, rgba) >= 0:
            return rgb(rgba[1:])  # Windows.UI.Color is A,R,G,B.
        return fallback

    @staticmethod
    def font_size(size, scale):
        return max(1, round(size * scale / 100))

    def close(self):
        if self.instance:
            self.call(self.instance, 2, ())
            self.instance = None
        if self.initialized:
            self.api.RoUninitialize()
            self.initialized = False


class HighContrast(c.Structure):
    _fields_ = [("size", w.UINT), ("flags", w.DWORD), ("scheme", w.LPWSTR)]


class AppearanceNotifications:
    """Coalesce Windows personalization broadcasts on Tk's own UI thread."""
    callback_type = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, c.c_size_t, c.c_ssize_t,
                                  c.c_size_t, c.c_size_t)

    def __init__(self, root, refresh):
        self.root = root
        self.refresh = refresh
        self.hwnd = None
        self.pending = None
        self.proc = self.callback_type(self.dispatch)
        self.controls = c.windll.comctl32
        self.controls.DefSubclassProc.restype = c.c_ssize_t
        self.controls.DefSubclassProc.argtypes = (w.HWND, w.UINT, c.c_size_t, c.c_ssize_t)
        root.bind("<Map>", self.attach, add="+")

    def attach(self, event):
        if event.widget is self.root and not self.hwnd:
            c.windll.user32.GetAncestor.restype = w.HWND
            hwnd = w.HWND(c.windll.user32.GetAncestor(w.HWND(self.root.winfo_id()), 2))
            if hwnd and self.controls.SetWindowSubclass(hwnd, self.proc, 1, 0):
                self.hwnd = hwnd

    def dispatch(self, hwnd, message, wp, lp, subclass, data):
        # WM_SYSCOLORCHANGE, WM_SETTINGCHANGE, WM_THEMECHANGED, WM_DWMCOLORIZATIONCOLORCHANGED.
        if message in (0x15, 0x1a, 0x031a, 0x0320) and self.pending is None:
            self.pending = self.root.after_idle(self.deliver)
        if message == 0x82:  # WM_NCDESTROY
            self.controls.RemoveWindowSubclass(w.HWND(hwnd), self.proc, 1)
            self.hwnd = None
        return self.controls.DefSubclassProc(hwnd, message, wp, lp)

    def deliver(self):
        self.pending = None
        self.refresh()

    def close(self):
        if self.hwnd:
            self.controls.RemoveWindowSubclass(self.hwnd, self.proc, 1)
            self.hwnd = None
        if self.pending is not None:
            self.root.after_cancel(self.pending)
            self.pending = None


def read_resources(winrt):
    from appearance import Resources, luminance, rgb

    indices = (5, 8, 15, 18, 13, 14, 17, 16)  # window, text, face, button text, selection, selected text, gray, shadow
    def system_color(index):
        value = c.windll.user32.GetSysColor(index)
        return rgb((value & 255, (value >> 8) & 255, (value >> 16) & 255))
    system = tuple(map(system_color, indices))
    hc = HighContrast()
    hc.size = c.sizeof(hc)
    c.windll.user32.SystemParametersInfoW(0x42, hc.size, c.byref(hc), 0)
    personalize = r"Windows\CurrentVersion\Themes\Personalize"
    bg, fg = winrt.get(0, None), winrt.get(1, None)
    if bg and fg:
        dark = luminance(bg) < luminance(fg)
    else:
        dark = not setting(personalize, "AppsUseLightTheme", 1)
        bg, fg = (system[1], system[0]) if dark else system[:2]
    scale = setting("Accessibility", "TextScaleFactor", 100)
    if type(scale) is not int or not 100 <= scale <= 400:
        scale = 100  # Ignore malformed registry values without changing Windows settings.
    return Resources(dark, bool(hc.flags & 1), bool(setting(personalize, "EnableTransparency", 1)),
                     scale, bg, fg,
                     tuple(winrt.get(i, system[4]) for i in (5, 6, 7, 8, 4, 3, 2)), system)


def frame(app, window):
    from appearance import channels

    # Tk places a native wrapper HWND around the client HWND.
    get_ancestor = c.windll.user32.GetAncestor
    get_ancestor.restype = w.HWND
    hwnd = get_ancestor(w.HWND(window.winfo_id()), 2)
    if hwnd:
        dark = w.BOOL(app.resources.dark and not app.resources.high_contrast)
        c.windll.dwmapi.DwmSetWindowAttribute(w.HWND(hwnd), 20, c.byref(dark), c.sizeof(dark))
        # Windows 11 caption and text colors. Release overrides in Windows modes.
        for attribute, color in ((35, app.colors.sidebar), (36, app.colors.sidebar_text)):
            value = w.DWORD(int.from_bytes(bytes(channels(color)), "little") if app.theme else 0xffffffff)
            c.windll.dwmapi.DwmSetWindowAttribute(w.HWND(hwnd), attribute, c.byref(value), c.sizeof(value))
