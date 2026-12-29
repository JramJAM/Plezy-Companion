# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read the Linux desktop's GTK theme and fonts, with a Tk-only fallback."""
import os
import tkinter as tk

from linux_desktop import native_wayland

SYMBOL_FAMILY = "DejaVu Sans"
SYSTEM_NAME = "your desktop"


class AppearanceNotifications:
    """Check for desktop changes on return as well as on the editor's regular tick."""

    def __init__(self, root, refresh):
        self.root = root
        self.binding = root.bind("<FocusIn>", lambda e: refresh() if e.widget is root else None, add="+")

    def close(self):
        self.root.unbind("<FocusIn>", self.binding)


def frame(app, window):
    # Let the window manager provide decorations, using the proper dialog role.
    if (isinstance(window, tk.Toplevel) and not native_wayland(window)
            and window.transient() and not window.overrideredirect()):
        window.attributes("-type", "dialog")


def _settings(Gio, schema_name):
    provider = Gio.SettingsSchemaSource.get_default()
    schema = provider.lookup(schema_name, True) if provider else None
    return Gio.Settings.new_full(schema, None, None) if schema else None


def _get(settings, key, default):
    if settings and settings.props.settings_schema.has_key(key):
        return settings.get_value(key).unpack()
    return default


def ease_out(time):
    """GTK CSS ease-out is cubic-bezier(0, 0, .58, 1). Invert its time axis."""
    if time <= 0 or time >= 1:
        return time
    low, high = 0.0, 1.0
    for _ in range(20):
        t = (low + high) / 2
        if t * t * (1.74 - .74 * t) < time:
            low = t
        else:
            high = t
    return t * t * (3 - 2 * t)


def animations_enabled(source):
    if not source.gtk:
        # A Tk-only session cannot tell us whether motion was disabled.
        return False
    source.dispatch()
    return (source.gtk.get_property("gtk-enable-animations")
            and _get(source.interface, "enable-animations", True)
            and not source.high_contrast())


class AppearanceSource:
    def __init__(self, root):
        from appearance import rgb

        field = tk.Entry(root)
        try:
            self.fallback = tuple(rgb(channel // 257 for channel in root.winfo_rgb(field[option]))
                                  for option in ("bg", "fg", "selectbackground", "selectforeground"))
        finally:
            field.destroy()
        self.dpi = root.winfo_fpixels("1i")
        self.gtk = None
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gio, GLib, Gtk, Pango
        except (ImportError, ValueError):
            return
        self.gtk = Gtk.Settings.get_default()
        if self.gtk is None:
            return
        self.loop = GLib.MainContext.default()
        self.pango = Pango
        self.interface = _settings(Gio, "org.gnome.desktop.interface")
        self.accessibility = _settings(Gio, "org.gnome.desktop.a11y.interface")
        self.style = Gtk.StyleContext()
        path = Gtk.WidgetPath.new()
        path.append_type(Gtk.Window)
        self.style.set_path(path)

    def dispatch(self):
        # Dispatch a bounded batch without entering a second event loop.
        for _ in range(16):
            if not self.loop.iteration(False):
                break

    def high_contrast(self):
        theme = os.environ.get("GTK_THEME") or self.gtk.get_property("gtk-theme-name") or ""
        return (_get(self.accessibility, "high-contrast", False)
                or "highcontrast" in theme.lower().replace("-", ""))

    def color(self, role, fallback):
        from appearance import rgb

        found, value = self.style.lookup_color(role)
        if found:
            # Gdk.RGBA iterates in channel order. Tk uses only the three color channels.
            return rgb(round(c * 255) for c in tuple(value)[:3])
        return fallback

    def font(self, name, default_size):
        desc = self.pango.FontDescription.from_string(name)
        size = desc.get_size() / self.pango.SCALE
        return desc.get_family() or "", size or default_size

    def font_size(self, size, scale):
        if self.gtk is None:
            return max(1, round(size * scale / 100))
        # Pixel sizes prevent Xft from reapplying the desktop text scale
        # when Tk's display DPI and the font system's DPI differ.
        return -max(1, round(size * scale / 100 * self.dpi / 72))

    def close(self):
        self.style = self.gtk = None


def read_resources(source):
    from appearance import Resources, blend, contrast, luminance

    bg, fg, accent, selected = source.fallback
    high = False
    transparent = True
    scale, family, fixed, ratio = 100, "", "", 1
    if source.gtk:
        source.dispatch()
        gtk = source.gtk.get_property
        bg = source.color("theme_base_color", source.color("theme_bg_color", bg))
        fg = source.color("theme_text_color", source.color("theme_fg_color", fg))
        accent = source.color("accent_bg_color", source.color("theme_selected_bg_color", accent))
        selected = source.color("accent_fg_color", source.color("theme_selected_fg_color", selected))
        override = os.environ.get("GTK_THEME")
        high = source.high_contrast()
        if not high and not override:
            scheme = _get(source.interface, "color-scheme", "default")
            dark = luminance(bg) < luminance(fg)
            if scheme in ("prefer-dark", "prefer-light") and (scheme == "prefer-dark") != dark:
                bg, fg = fg, bg
        screen = source.style.get_screen()
        transparent = screen.is_composited() and not _get(source.accessibility, "reduce-transparency", False)
        family, size = source.font(gtk("gtk-font-name"), 10)
        fixed, mono = source.font(_get(source.interface, "monospace-font-name", ""), size)
        ratio = mono / size
        # Xft's effective DPI already includes GNOME text scaling. Do not
        # apply it twice on a display where Tk inherited the same DPI.
        dpi = gtk("gtk-xft-dpi") / 1024
        if dpi <= 0:
            dpi = source.dpi * _get(source.interface, "text-scaling-factor", 1)
        dpi *= screen.get_root_window().get_scale_factor()
        scale = max(75, min(400, round(size * 10 * dpi / source.dpi)))

    dark = luminance(bg) < luminance(fg)
    # Keep native selection and button text readable with light accents.
    if contrast(selected, accent) < 4.5:
        selected = max((fg, bg, *source.fallback), key=lambda color: contrast(color, accent))
    if high and (contrast(selected, accent) < 4.5 or contrast(accent, bg) < 3):
        accent, selected = fg, bg
    system = (bg, fg, bg, fg, accent, selected, fg, fg)
    accents = tuple(blend(accent, fg, step / 6) for step in range(7))
    return Resources(dark, high, transparent, scale, bg, fg, accents, system, family, fixed, ratio)
