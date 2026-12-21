# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Opt-in GNOME custom shortcut for the existing A/B command."""
import os
import shlex

from linux_start import LAUNCHER, NAME

MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = MEDIA + ".custom-keybinding"
LIST = "custom-keybindings"
PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/jam-plezy-companion-compare/"
BINDING = "<Control><Alt>b"
TITLE = NAME + " A/B"
MANUAL = "Use Keyboard Settings → Custom Shortcuts to manage the A/B command."


def desktop_shortcut(backend=None):
    if "GNOME" not in os.getenv("XDG_CURRENT_DESKTOP", "").upper().split(":"):
        return None
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gio, Gtk
    except (ImportError, ValueError):
        return None
    source = Gio.SettingsSchemaSource.get_default()
    media = source and source.lookup(MEDIA, True)
    custom = source and source.lookup(CUSTOM, True)
    if not media or not media.has_key(LIST) or not custom or not all(
            custom.has_key(key) for key in ("name", "binding", "command")):
        return None
    return ComparisonShortcut(Gio, Gtk, source, backend)


class ComparisonShortcut:
    def __init__(self, gio, gtk, source, backend):
        self.gio, self.gtk = gio, gtk
        self.source, self.backend = source, backend
        self.media = self.settings(MEDIA)
        self.entry = self.settings(CUSTOM, PATH)
        self.entry.delay()
        self.values = {"name": TITLE, "binding": BINDING,
                       "command": shlex.join([str(LAUNCHER), "--compare"])}

    def settings(self, name, path=None):
        return self.gio.Settings.new_full(self.source.lookup(name, True), self.backend, path)

    def enabled(self):
        return PATH in self.media.get_strv(LIST) and all(
            self.entry.get_string(key) == value for key, value in self.values.items())

    def bindings(self, paths):
        for path in paths:
            if not path.startswith("/") or not path.endswith("/") or "//" in path:
                raise ValueError(MANUAL)
            yield self.settings(CUSTOM, path).get_string("binding")
        for name in (MEDIA, "org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings",
                     "org.gnome.mutter.keybindings", "org.gnome.mutter.wayland.keybindings"):
            schema = self.source.lookup(name, True)
            if schema:
                settings = self.settings(name)
                for key in schema.list_keys():
                    value = settings.get_value(key)
                    if key != LIST and value.get_type_string() == "as":
                        yield from value.unpack()

    def set_enabled(self, enable):
        paths = self.media.get_strv(LIST)
        if self.enabled() == enable:
            return
        if not self.media.is_writable(LIST) or not all(self.entry.is_writable(k) for k in self.values):
            raise ValueError("Desktop shortcuts are locked. " + MANUAL)
        if enable:
            if PATH in paths or any(self.entry.get_user_value(k) is not None for k in self.values):
                raise ValueError("An existing desktop entry was left unchanged. " + MANUAL)
            if not os.access(LAUNCHER, os.X_OK):
                raise ValueError("Allow the .sh launcher to run as a program first.")
            wanted = self.gtk.accelerator_parse(BINDING)
            if any(self.gtk.accelerator_parse(key) == wanted for key in self.bindings(paths)):
                raise ValueError("Ctrl+Alt+B is already assigned. " + MANUAL)
            for key, value in self.values.items():
                if not self.entry.set_string(key, value):
                    self.entry.revert()
                    raise ValueError(MANUAL)
            self.entry.apply()
            paths.append(PATH)
        else:
            paths.remove(PATH)
        saved = self.media.set_strv(LIST, paths)
        self.gio.Settings.sync()
        if PATH not in self.media.get_strv(LIST):
            # Remove the definition only after unlinking it, or undo a failed add.
            for key in self.values:
                self.entry.reset(key)
            self.entry.apply()
            self.gio.Settings.sync()
        if not saved or self.enabled() != enable:
            raise ValueError("Could not save the desktop shortcut. " + MANUAL)
