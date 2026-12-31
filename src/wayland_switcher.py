# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""A compositor-managed switcher and shortcut settings for GTK on Wayland."""
from types import SimpleNamespace

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk, Pango

from linux_desktop import KeyboardShortcut, MOD_SUPER, RESERVED_HOTKEYS, recorded_key
from linux_shortcuts import desktop_shortcut
from playback import COMPARISON_HOTKEY, LAUNCH_OPTIONS
from presets import option_lines


def key_from_event(event):
    # Keep the Linux journal format interchangeable with X11. GDK can
    # advertise Super as a virtual modifier instead of the Mod4 bit.
    state = int(event.state)
    if state & Gdk.ModifierType.SUPER_MASK:
        state |= MOD_SUPER
    name = Gdk.keyval_name(event.keyval)
    if name:
        key, modifiers = recorded_key(SimpleNamespace(keysym=name, state=state))
        if key and key not in RESERVED_HOTKEYS:
            return KeyboardShortcut(key, modifiers)
    return None


def button(label, action):
    widget = Gtk.Button(label=label)
    widget.connect("clicked", lambda _button: action())
    return widget


def text(value=""):
    label = Gtk.Label(label=value, xalign=0, wrap=True, max_width_chars=40)
    label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return label


def prompt(parent, message, *, confirm=False):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, text=message,
                               message_type=Gtk.MessageType.QUESTION if confirm else Gtk.MessageType.ERROR,
                               buttons=Gtk.ButtonsType.YES_NO if confirm else Gtk.ButtonsType.CLOSE)
    try:
        return dialog.run() == Gtk.ResponseType.YES
    finally:
        dialog.destroy()


def preference(parent, label, value, save):
    control = Gtk.CheckButton(label=label)
    control.set_active(value)

    def change(widget):
        try:
            save(widget.get_active())
        except (OSError, ValueError) as error:
            with widget.handler_block(handler):
                widget.set_active(not widget.get_active())
            prompt(parent, str(error))

    handler = control.connect("toggled", change)
    return control


def record_key(editor, parent):
    dialog = Gtk.Dialog(title="In-app A/B key", transient_for=parent, modal=True)
    turn_off = dialog.add_button("Turn off", Gtk.ResponseType.REJECT)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    save = dialog.add_button("Save key", Gtk.ResponseType.OK)
    save.set_sensitive(False)
    area = dialog.get_content_area()
    area.set_border_width(12)
    area.set_spacing(8)
    current = editor.comparison_shortcut
    turn_off.set_sensitive(bool(current))
    area.add(text("Current key · " + (current.label if current else "Off")))
    hint = text("Press the key or combination to record.")
    navigation = Gtk.CheckButton(label="Allow Tab and Escape as shortcuts")
    candidate = None

    def restart():
        nonlocal candidate
        candidate = None
        save.set_sensitive(False)
        hint.set_text("Press the key or combination to record.")
        field.set_label("Listening…")
        field.grab_focus()

    def press(_dialog, event):
        nonlocal candidate
        if candidate or dialog.get_focus() is not field:
            return False
        if (event.keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_Escape)
                and not navigation.get_active() and not event.state & (
                    Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SUPER_MASK)):
            return False
        key = key_from_event(event)
        if key:
            candidate = key
            field.set_label(key.label)
            hint.set_text("Select the key to record again or choose Save key.")
            save.set_sensitive(True)
        else:
            hint.set_text("Press a key other than a modifier or lock key.")
        return True

    field = button("Listening…", restart)
    navigation.connect("toggled", lambda _: restart())
    area.add(field)
    area.add(hint)
    area.add(navigation)
    dialog.connect("key-press-event", press)
    dialog.show_all()
    field.grab_focus()
    try:
        response = dialog.run()
        if response == Gtk.ResponseType.REJECT:
            editor.store.configure_switcher(comparison_key=None)
        elif response == Gtk.ResponseType.OK and candidate:
            editor.store.configure_switcher(comparison_key=candidate.saved())
    except (OSError, ValueError) as error:
        prompt(dialog, str(error))
    finally:
        dialog.destroy()
        editor.refresh()


def desktop_button(editor, parent):
    shortcut = None if editor.fixture else desktop_shortcut()
    if not shortcut:
        return None

    def refresh():
        control.set_label("Remove desktop Ctrl+Alt+B…" if shortcut.enabled() else "Set Ctrl+Alt+B for Plezy…")

    def toggle():
        enable = not shortcut.enabled()
        if enable and not editor.comparison_shortcut:
            prompt(parent, "Choose an in-app A/B key first.")
            return
        message = ("Add Ctrl+Alt+B to Keyboard Settings? This reserves the shortcut across all apps, "
                   "even when Companion is closed. Keep Companion open with an in-app A/B key set."
                   if enable else "Remove Ctrl+Alt+B from Keyboard Settings? Your in-app key will stay the same.")
        if prompt(parent, message, confirm=True):
            try:
                shortcut.set_enabled(enable)
            except (OSError, ValueError) as error:
                prompt(parent, str(error))
        refresh()

    control = button("", toggle)
    refresh()
    return control


def shortcut_dialog(editor):
    dialog = Gtk.Dialog(title="Shortcuts and startup options", transient_for=editor.window, modal=True)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    area = dialog.get_content_area()
    area.set_border_width(12)
    area.set_spacing(8)

    def launch_option(option, enabled):
        editor.store.configure_launch(option, enabled)
        editor.organizer.update_startup_hint()

    area.add(text("Startup options"))
    for option, label in LAUNCH_OPTIONS.items():
        area.add(preference(dialog, label, editor.store.launch_options.get(option, False),
                            lambda enabled, key=option: launch_option(key, enabled)))
    area.add(Gtk.Separator())
    area.add(text("Ctrl+S saves a preset. Ctrl+Enter applies it. Ctrl+Z undoes a text edit. "
                  "Use Tab to leave the editor and Escape to close a dialog."))
    area.add(text("With a video playing or paused, focus the editor or switcher to use in-app shortcuts."))
    area.add(preference(dialog, "Ctrl+Shift+F1 through F6 for favorites", editor.store.shortcuts_enabled,
                        lambda enabled: editor.store.configure_switcher(shortcuts=enabled)))
    area.add(button("Set in-app A/B key…", lambda: editor.open_comparison_key(dialog)))
    if desktop := desktop_button(editor, dialog):
        area.add(desktop)
    area.add(text("For desktop shortcuts, use the quoted launcher path followed by --compare or --favorite 1 "
                  "through --favorite 6. Enable the corresponding in-app shortcut and keep Companion open."))
    dialog.show_all()
    try:
        dialog.run()
    finally:
        dialog.destroy()
        editor.refresh()


class FloatingSwitcher:
    def __init__(self, editor):
        self.editor = editor
        self.updating = False
        self.names = None
        self.slot_names = None
        self.buttons = {}
        self.window = Gtk.Window(title="Floating switcher · JAM Plezy Companion")
        self.window.connect("delete-event", lambda window, _event: window.hide_on_delete())
        self.window.connect("key-press-event", editor.focused_shortcut)
        scroll = Gtk.ScrolledWindow()
        self.window.add(scroll)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
        scroll.add(box)
        header = Gtk.Box(spacing=8, homogeneous=True)
        self.mode = button("", lambda: self.set_compact(not editor.store.compact_mode))
        header.add(self.mode)
        header.add(button("Open editor", editor.show_editor))
        box.add(header)
        self.selection, self.subtitles, self.status = text(), text(), text()
        for label in (self.selection, self.subtitles, self.status):
            box.add(label)
        box.add(Gtk.Separator())
        self.pair = Gtk.Grid(column_spacing=8, row_spacing=6)
        box.add(self.pair)
        self.comparison_inputs = {}
        for index, side in enumerate(("A", "B")):
            picker = Gtk.ComboBoxText(hexpand=True)
            picker.get_accessible().set_name("Preset " + side)
            picker.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
            picker.connect("changed", self.changed, side)
            self.comparison_inputs[side] = picker
            self.pair.attach(Gtk.Label(label=side), 0, index, 1, 1)
            self.pair.attach(picker, 1, index, 1, 1)
        self.compare_button = button("Switch A/B", editor.toggle_comparison)
        self.compare_button.get_style_context().add_class("suggested-action")
        box.add(self.compare_button)
        self.note = text()
        box.add(self.note)
        self.favorites = Gtk.Grid(column_homogeneous=True, row_spacing=5, column_spacing=5)
        box.add(self.favorites)
        self.empty = text("Add favorites in the editor.")
        box.add(self.empty)
        box.add(Gtk.Separator())
        self.preset = self.check(box, "Preset Global Override", editor.toggle_preset_override)
        self.subtitle = self.check(box, "Subtitle Global Override", editor.toggle_global_subtitles)
        self.shader = self.check(box, "Auto Shaders", editor.toggle_auto_shaders)
        self.options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add(self.options)
        self.options.add(Gtk.Separator())
        self.shortcuts = self.check(self.options, "In-app shortcuts for favorites", self.toggle_shortcuts)
        footer = Gtk.Box(homogeneous=True, spacing=8)
        self.launch_button = button("Launch Plezy", editor.open_plezy)
        self.key_button = button("", self.open_key_recorder)
        footer.add(self.launch_button)
        footer.add(self.key_button)
        self.options.add(footer)
        if desktop := desktop_button(editor, self.window):
            self.options.add(desktop)
        self.options.add(text("Focus Companion to use in-app keys. Wayland controls window placement and stacking. "
                              "Your X11 opacity setting is preserved."))
        scroll.show_all()
        self.show_layout(editor.store.compact_mode)

    def check(self, parent, label, action):
        control = Gtk.CheckButton(label=label)
        control.connect("toggled", lambda _control: None if self.updating else action())
        parent.add(control)
        return control

    def changed(self, control, side):
        if not self.updating:
            self.editor.set_comparison_preset(side, control.get_active() - 1)

    def toggle_shortcuts(self):
        try:
            self.editor.store.configure_switcher(shortcuts=self.shortcuts.get_active())
        except OSError as error:
            prompt(self.window, str(error))
        self.editor.refresh()

    def open_key_recorder(self):
        self.editor.open_comparison_key(self.window)

    def set_compact(self, compact):
        try:
            self.editor.store.configure_switcher(compact_mode=compact)
        except OSError as error:
            prompt(self.window, str(error))
            return
        self.show_layout(compact)
        self.refresh()
        self.mode.grab_focus()

    def show_layout(self, compact):
        self.mode.set_label("Full switcher" if compact else "Compact mode")
        self.pair.set_visible(not compact)
        self.options.set_visible(not compact)
        self.window.resize(340 if compact else 400, 390 if compact else 690)

    def refresh(self):
        self.updating = True
        try:
            self.refresh_controls()
        finally:
            self.updating = False

    def refresh_controls(self):
        editor = self.editor
        store = editor.store
        presets = editor.document["presets"]
        active = editor.active_index()
        choices = editor.comparison_rows
        target = editor.comparison_target(active)
        side = next((key for key, row in choices.items() if active == row), None)
        name = editor.active_name(active)
        if target and side:
            name = f"{side} · {name}"
        if store.preset_override:
            source = "Global"
        elif editor.playing_show and active == store.show_row(editor.playing_show[0], presets):
            source = "This show"
        elif active == store.default_row(presets):
            source = "Default"
        else:
            source = "Current selection"
        self.selection.set_text(f"Preset · {name} ({source})")
        scope, _, settings = editor.subtitle_scope()
        subtitle = "Player settings"
        if settings:
            subtitle = f"{editor.subtitle_summary} ({scope})"
        elif any(key.startswith("sub-") for key in option_lines(editor.document["active"])):
            subtitle += " + preset options"
        self.subtitles.set_text("Subtitles · " + subtitle)
        self.status.set_text(editor.playback_summary())
        self.preset.set_active(store.preset_override)
        self.subtitle.set_active(bool(store.global_subtitles.get("enabled")))
        self.shader.set_active(store.auto_shaders["enabled"])
        self.shortcuts.set_active(store.shortcuts_enabled)
        self.launch_button.set_sensitive(not editor.fixture and editor.restart_deadline is None)
        launch = "Restart Plezy" if editor.pids else "Launch Plezy"
        self.launch_button.set_label("Restarting…" if editor.restart_deadline is not None else launch)
        names = tuple(preset["name"] for preset in presets)
        if names != self.names:
            self.names = names
            labels = ["Choose a preset"]
            used = set(labels)
            for name in names:
                label, suffix = name, 2
                while label in used:
                    label = f"{name} ({suffix})"
                    suffix += 1
                used.add(label)
                labels.append(label)
            for picker in self.comparison_inputs.values():
                picker.remove_all()
                for label in labels:
                    picker.append_text(label)
        for side, picker in self.comparison_inputs.items():
            picker.set_active(choices.get(side, -1) + 1)
        self.compare_button.set_label(f"Switch to {target}" if target else "Switch A/B")
        self.compare_button.set_sensitive(bool(target))
        key = editor.comparison_shortcut
        self.key_button.set_label(f"A/B · {key.label}" if key else "In-app A/B key…")
        note = ""
        if not target:
            note = "Choose two different presets in the full switcher."
        elif COMPARISON_HOTKEY in editor.unavailable_shortcuts:
            note = "A favorite already uses this A/B key. Choose another key."
        self.note.set_text(note)
        self.note.set_visible(bool(note))
        slots = editor.favorite_rows
        slot_names = {slot: names[row] for slot, row in slots.items()}
        if slot_names != self.slot_names:
            self.slot_names = slot_names
            for widget in self.buttons.values():
                widget.destroy()
            self.buttons.clear()
            self.empty.set_visible(not slots)
            for index, slot in enumerate(slots):
                control = button("", lambda slot=slot: editor.use_favorite(slot))
                control.get_child().set_ellipsize(Pango.EllipsizeMode.END)
                self.favorites.attach(control, index % 2, index // 2, 1, 1)
                control.show_all()
                self.buttons[slot] = control
        for slot, row in slots.items():
            hint = f"\nCtrl+Shift+F{slot}" if store.shortcuts_enabled and not store.compact_mode else ""
            self.buttons[slot].set_label(("✓  " if row == active else "") + names[row] + hint)
            self.buttons[slot].set_tooltip_text(names[row])
