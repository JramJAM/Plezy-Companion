# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""GTK 3 desktop for Wayland. Only imported after the launcher verifies GDK."""
from concurrent.futures import ThreadPoolExecutor
import copy
from pathlib import Path
import sys

from gi.repository import Gdk, GLib, Gtk, Pango

from desktop import _valid_bounds, close_handle, plezy_pids, single_instance
from editor_core import DEBAND_FIELDS, DEBAND_HINT, EditorCore, deband_updates
from linux_player import discover
from linux_start import APP, ID, NAME
from presets import FAVORITE_COUNT, Store, option_line, option_lines, text_key, update_options
from wayland_modules import ModulesMixin
from wayland_playback import PlaybackMixin
from wayland_themes import ThemesMixin


def question(parent, message, buttons, kind=Gtk.MessageType.QUESTION):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, destroy_with_parent=True,
                               message_type=kind, text=message)
    dialog.add_buttons(*buttons)
    try:
        return dialog.run()
    finally:
        dialog.destroy()


def choose_profile(parent, profiles):
    if profiles:
        choice = question(parent, "Which Plezy installation do you use?",
                          ("Cancel", Gtk.ResponseType.CANCEL, "Linux or AppImage", 1, "Flatpak", 2))
        return profiles[choice - 1] if choice in (1, 2) else None
    if question(parent, "Open Plezy once and close it first. If you already did, locate its "
                "shared_preferences.json file.", ("Quit", 0, "Browse…", 1)) != 1:
        return None
    chooser = Gtk.FileChooserNative.new("Select Plezy settings", parent, Gtk.FileChooserAction.OPEN,
                                        "Open", "Cancel")
    files = Gtk.FileFilter()
    files.set_name("Plezy settings")
    files.add_pattern("shared_preferences.json")
    chooser.add_filter(files)
    try:
        if chooser.run() == Gtk.ResponseType.ACCEPT and chooser.get_filename():
            return Path(chooser.get_filename())
    finally:
        chooser.destroy()


def button(label, action):
    widget = Gtk.Button(label=label)
    widget.connect("clicked", lambda _: action())
    return widget


def scrolled(content, width=0, height=0):
    panel = Gtk.ScrolledWindow(min_content_width=width, min_content_height=height)
    panel.add(content)
    return panel


def column(*widgets, spacing=8):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for widget in widgets:
        box.add(widget)
    return box


def line(*widgets):
    box = Gtk.Box(spacing=8)
    for widget in widgets:
        box.add(widget)
    return box


def readout():
    return Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, hexpand=True, max_width_chars=60)


def config_pane(view, width):
    """Keep line numbers outside the selection, synchronized with native scrolling."""
    source = scrolled(view, width, 200)
    source.set_hexpand(True)
    numbers = Gtk.TextView(editable=False, cursor_visible=False, can_focus=False, monospace=True,
                           justification=Gtk.Justification.RIGHT, left_margin=6, right_margin=6,
                           top_margin=8, bottom_margin=8)
    numbers.set_sensitive(False)
    numbers.get_accessible().set_name("Line numbers")
    gutter = Gtk.ScrolledWindow(vadjustment=source.get_vadjustment())
    gutter.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
    gutter.add(numbers)
    view.set_bottom_margin(8)
    buffer = view.get_buffer()
    option = buffer.create_tag("option", weight=Pango.Weight.BOLD)
    comment = buffer.create_tag("comment", style=Pango.Style.ITALIC)

    def style(buffer):
        count = buffer.get_line_count()
        if numbers.get_buffer().get_line_count() != count or not numbers.get_buffer().get_char_count():
            numbers.get_buffer().set_text("\n".join(map(str, range(1, count + 1))))
        # Avoid thousands of tag operations during unusually large pastes.
        if count > 2000:
            return
        buffer.remove_all_tags(*buffer.get_bounds())
        for index, value in enumerate(buffer.get_text(*buffer.get_bounds(), True).split("\n")):
            if value.lstrip().startswith("#"):
                tag, length = comment, len(value)
            elif option_line(value):
                tag, length = option, value.index("=")
            else:
                continue
            start = buffer.get_iter_at_line(index)
            buffer.apply_tag(tag, start, buffer.get_iter_at_offset(start.get_offset() + length))

    buffer.connect("changed", style)
    style(buffer)
    return line(gutter, source)


class WaylandEditor(EditorCore, PlaybackMixin, ModulesMixin, ThemesMixin):
    def __init__(self, window, store, executable, server, *, fixture=False):
        self.window, self.store, self.executable = window, store, executable
        self.server, self.fixture = server, fixture
        self.document = store.current
        self.row = self.list_key = self.reference_key = self.names = None
        self.selecting = False
        self.closing = self.refreshing = self.loading = False
        self.error = ""
        self.checks = {}
        self.close_job = None
        self.playback_checks = ThreadPoolExecutor(max_workers=1)
        self.init_playback()
        self.init_themes()
        self.build()
        self.show(self.active_index())
        window.connect("delete-event", self.close)
        window.connect("key-press-event", self.key_press)
        window.show_all()
        self.start_playback()

    def build(self):
        saved = self.store.local.get("window")
        width, height = saved[2:] if _valid_bounds(saved) else (1200, 760)
        display = self.window.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor:
            area = monitor.get_workarea()
            width, height = min(width, area.width - 32), min(height, area.height - 72)
        self.window.set_default_size(max(480, width), max(360, height))
        self.window.set_title(NAME)
        try:
            self.window.set_icon_from_file(str(APP / (ID + ".svg")))
        except GLib.Error:
            # Minimal GTK installations can lack the optional SVG loader.
            # The desktop entry and Wayland app ID still identify the window.
            self.window.set_icon_name("video-x-generic")
        self.stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False, vexpand=True)
        self.pages = {"Conf Control": self.build_config(), **self.build_modules()}
        for title, page in self.pages.items():
            page.set_border_width(8)
            self.stack.add_titled(scrolled(page), title, title)
        self.stack.connect("notify::visible-child-name",
                           lambda stack, _: self.module_opened(stack.get_visible_child_name()))
        self.wide_width = 950
        self.navigation = Gtk.StackSwitcher(stack=self.stack, halign=Gtk.Align.START, homogeneous=False)
        self.navigation.get_style_context().add_class("modules")
        self.compact = Gtk.ComboBoxText()
        for title in self.pages:
            self.compact.append(title, title)
        self.compact.set_active(0)
        self.compact.connect("changed", lambda combo: self.stack.set_visible_child_name(combo.get_active_id()))
        self.stack.connect("notify::visible-child-name",
                           lambda stack, _: self.compact.set_active_id(stack.get_visible_child_name()))
        self.live = Gtk.CheckButton(label="Live switching")
        self.live.connect("clicked", self.toggle_live)
        self.launch_button = button("Launch Plezy", self.open_plezy)
        self.launch_button.set_sensitive(not self.fixture)
        self.switch_button = button("Floating switcher", self.open_switcher)
        self.more = Gtk.MenuButton(image=Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON),
                                   tooltip_text="Tools and help")
        popover = Gtk.Popover.new(self.more)
        menu = column()
        menu.set_border_width(6)
        for title, action in (("Select module", self.select_module), ("Floating switcher", self.open_switcher),
                              ("Launch or restart Plezy", self.open_plezy), ("Reload", self.reload),
                              ("Startup and shortcuts", self.open_shortcuts), ("License", self.license)):
            item = Gtk.Button(label=title)
            item.connect("clicked", lambda _: popover.hide())
            item.connect("clicked", lambda _, run=action: run())
            if title == "Launch or restart Plezy":
                item.set_sensitive(not self.fixture)
            menu.add(item)
        menu.show_all()
        popover.add(menu)
        self.more.set_popover(popover)
        self.title = button(NAME, self.select_module)
        self.title.set_relief(Gtk.ReliefStyle.NONE)
        self.title.get_style_context().add_class("title")
        toolbar = line(self.title, self.compact, Gtk.Box(hexpand=True), self.switch_button,
                       self.launch_button, self.themes_button, self.mode_button, self.more)
        self.live_status_label = readout()
        self.note = readout()
        self.save_state = readout()
        self.keys = Gtk.Label(label="Ctrl+S   Save      Ctrl+Enter   Apply")
        self.keys.get_style_context().add_class("dim-label")
        tabs = line(self.navigation, Gtk.Box(hexpand=True), self.live)
        top = column(toolbar, tabs, Gtk.Separator(), line(self.live_status_label, button("Reload", self.reload)),
                     spacing=3)
        bottom = line(self.save_state, self.note, self.keys, button("Shortcuts", self.open_shortcuts))
        top.set_border_width(6)
        bottom.set_border_width(6)
        for widget in (self.title, self.switch_button, self.launch_button, self.navigation, self.compact, self.keys):
            widget.set_no_show_all(True)
        self.window.add(column(top, Gtk.Separator(), self.stack, Gtk.Separator(), bottom, spacing=0))
        self.window.connect("size-allocate", self.fit)

    def fit(self, window, allocation):
        # Hidden widgets report zero width. Keep the last measured breakpoint
        # to avoid oscillating between tabs and the selector with large text.
        if self.navigation.get_visible():
            self.wide_width = max(950, self.navigation.get_preferred_width().natural_width
                                  + self.live.get_preferred_width().natural_width + 36)
        wide = allocation.width >= self.wide_width
        for widget in (self.title, self.switch_button, self.launch_button, self.navigation, self.keys):
            widget.set_visible(wide)
        self.compact.set_visible(not wide)
        self.side.set_visible(not self.expand.get_active())
        self.inspector.set_visible(not self.expand.get_active())
        self.reference.set_visible(allocation.width >= 1320 and not self.expand.get_active())
        for page in self.pages.values():
            page.set_orientation(Gtk.Orientation.HORIZONTAL if allocation.width >= 900
                                 else Gtk.Orientation.VERTICAL)

    def expand_editor(self, toggle):
        toggle.set_label("Restore panels" if toggle.get_active() else "Expand editor")
        self.fit(self.window, self.window.get_allocation())

    def select_module(self):
        dialog = Gtk.Dialog(title="Select module", transient_for=self.window, modal=True)
        box = dialog.get_content_area()
        box.set_border_width(12)
        box.set_spacing(6)
        for index, title in enumerate(self.pages):
            box.add(button(title, lambda result=index + 1: dialog.response(result)))
        dialog.show_all()
        result = dialog.run()
        dialog.destroy()
        if 1 <= result <= len(self.pages):
            self.stack.set_visible_child_name(list(self.pages)[result - 1])

    def show_editor(self):
        self.stack.set_visible_child_name("Conf Control")
        self.window.present()

    def license(self):
        dialog = Gtk.AboutDialog(transient_for=self.window, modal=True, program_name=NAME,
                                 copyright="© 2026 JramJAM", license_type=Gtk.License.GPL_3_0)
        dialog.run()
        dialog.destroy()

    def build_config(self):
        self.search = Gtk.SearchEntry(placeholder_text="Search presets")
        self.search.connect("search-changed", lambda _: self.draw_list())
        self.search.connect("stop-search", lambda entry: entry.set_text(""))
        self.library = Gtk.ListBox()
        self.library.set_header_func(self.preset_header)
        self.library.connect("row-selected", self.on_select)
        self.library.connect("row-activated", self.on_activate)
        self.library.set_activate_on_single_click(False)
        self.library.set_placeholder(Gtk.Label(label="No matches"))
        self.favorite = button("Add favorite", self.toggle_favorite)
        self.delete_button = button("Delete…", self.delete)
        self.override = Gtk.CheckButton(label="Global Override")
        self.override.connect("clicked", lambda _: None if self.refreshing else self.toggle_preset_override())
        self.inputs = {}
        options = Gtk.Grid(column_spacing=8, row_spacing=6)
        for number, label in enumerate(("Default", "A", "B")):
            picker = Gtk.ComboBoxText(hexpand=True)
            picker.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
            picker.get_accessible().set_name("Default preset" if label == "Default" else "Preset " + label)
            picker.connect("changed", self.change_choice, label)
            self.inputs[label] = picker
            if number:
                options.attach(Gtk.Label(label=label, xalign=0), 0, number - 1, 1, 1)
                options.attach(picker, 1, number - 1, 1, 1)
        self.compare = button("Switch A/B", self.toggle_comparison)
        listing = scrolled(self.library, 205, 160)
        listing.set_vexpand(True)
        self.side = column(line(Gtk.Label(label="Presets", xalign=0, hexpand=True), button("+ New", self.add)),
                           self.search, listing, self.favorite,
                           line(button("Duplicate", self.duplicate), self.delete_button))
        self.side.set_hexpand(False)
        self.side.show_all()
        self.side.set_no_show_all(True)
        self.name = Gtk.Entry(hexpand=True, placeholder_text="Preset name")
        self.name.get_accessible().set_name("Preset name")
        self.name.connect("changed", self.update_save_state)
        self.expand = Gtk.ToggleButton(label="Expand editor")
        self.expand.connect("toggled", self.expand_editor)
        self.config = Gtk.TextView(monospace=True, left_margin=10, right_margin=10, top_margin=8,
                                   bottom_margin=8, accepts_tab=False)
        self.buffer = self.config.get_buffer()
        self.buffer.connect("begin-user-action", self.remember_edit)
        self.buffer.connect("changed", self.on_edit)
        self.config.get_accessible().set_name("mpv.conf")
        self.reference_text = Gtk.TextView(editable=False, monospace=True, cursor_visible=False,
                                           left_margin=10, top_margin=8)
        self.reference_title = readout()
        self.reference = column(self.reference_title, config_pane(self.reference_text, 180))
        self.reference.get_children()[1].set_vexpand(True)
        self.reference.show_all()
        self.reference.set_no_show_all(True)
        self.count = Gtk.Label()
        source = config_pane(self.config, 260)
        source.set_vexpand(True)
        files = line(column(line(Gtk.Label(label="mpv.conf", xalign=0, hexpand=True), self.count,
                                 self.expand), source), self.reference)
        files.set_homogeneous(True)
        files.set_vexpand(True)
        self.deband = Gtk.CheckButton(label="Deband")
        self.deband.connect("clicked", self.toggle_deband)
        self.deband_values = {}
        self.deband_options = {}
        fields = Gtk.Grid(column_spacing=8, row_spacing=6)
        for number, (key, (label, low, high)) in enumerate(DEBAND_FIELDS.items()):
            entry = Gtk.Entry(width_chars=6, tooltip_text=f"{label} ({low}–{high})")
            entry.get_accessible().set_name(label)
            entry.connect("changed", self.update_save_state)
            entry.connect("activate", lambda _: self.commit_fields())
            entry.connect("focus-out-event", self.field_blur)
            self.deband_values[key] = entry
            fields.attach(Gtk.Label(label=label, xalign=0, hexpand=True), 0, number, 1, 1)
            fields.attach(Gtk.Label(label=f"{low}–{high}", xalign=1), 1, number, 1, 1)
            fields.attach(entry, 2, number, 1, 1)
        self.scope = readout()
        self.save_button = button("Save preset", self.save)
        self.apply_button = button("Use preset", lambda: self.save(True))
        self.apply_button.get_style_context().add_class("suggested-action")
        center = column(line(self.name, self.save_button, self.apply_button), files, self.scope)
        center.set_hexpand(True)
        self.inspector = column(Gtk.Label(label="Playback settings", xalign=0),
                                Gtk.Label(label="Default preset", xalign=0), self.inputs["Default"],
                                self.override, Gtk.Separator(), self.deband, fields,
                                Gtk.Label(label=DEBAND_HINT, xalign=0), Gtk.Separator(),
                                line(Gtk.Label(label="A/B Toggle", xalign=0, hexpand=True),
                                     button("A/B key…", self.open_comparison_key)), options, self.compare)
        self.inspector.show_all()
        self.inspector.set_no_show_all(True)
        for panel in (self.inspector, self.side):
            panel.set_border_width(6)
            panel.get_style_context().add_class("companion-panel")
        self.config_body = line(self.side, center, self.inspector)
        return self.config_body

    def key_press(self, window, event):
        if self.stack.get_visible_child_name() != "Conf Control":
            return False
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        key = Gdk.keyval_to_lower(event.keyval)
        if mods == Gdk.ModifierType.CONTROL_MASK:
            if key in (Gdk.KEY_s, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self.save(key != Gdk.KEY_s)
                return True
            if key == Gdk.KEY_z and self.config.has_focus():
                self.undo_edit()
                return True
        return False

    def raw_text(self):
        return self.buffer.get_text(*self.buffer.get_bounds(), True)

    def text(self):
        value = self.raw_text()
        return self.original_text if value == text_key(self.original_text) else value

    def remember_edit(self, buffer):
        if not self.loading:
            current = self.raw_text()
            if not self.history or current != self.history[-1][0]:
                self.history.append((current, buffer.props.cursor_position))
                del self.history[:-min(100, 4000000 // max(1, len(current)) + 1)]

    def undo_edit(self):
        if self.history:
            text, cursor = self.history.pop()
            self.set_text(text, cursor)

    def set_text(self, text, cursor=0):
        self.loading = True
        self.buffer.set_text(text)
        self.buffer.place_cursor(self.buffer.get_iter_at_offset(min(cursor, len(text))))
        self.config.scroll_mark_onscreen(self.buffer.get_insert())
        self.loading = False
        self.on_edit()

    def on_edit(self, *_):
        if self.loading:
            return
        options = option_lines(self.raw_text())
        self.loading = True
        self.deband.set_active(options.get("deband") in ("yes", ""))
        for key, field in self.deband_values.items():
            if self.deband_options is None or self.deband_options.get(key) != options.get(key):
                field.set_text(options.get(key, ""))
        self.deband_options = options
        self.loading = False
        count = self.buffer.get_line_count()
        self.count.set_text(f"·  {count} line" + ("s" if count != 1 else ""))
        self.update_save_state()

    def deband_edits(self):
        return {key: field.get_text() for key, field in self.deband_values.items()
                if field.get_text() != self.deband_options.get(key, "")}

    def edit_options(self, updates):
        edited = update_options(self.raw_text(), updates)
        if edited != self.raw_text():
            self.remember_edit(self.buffer)
            self.set_text(edited, self.buffer.props.cursor_position)

    def toggle_deband(self, check):
        if not self.loading:
            self.edit_options({"deband": "yes" if check.get_active() else "no"})

    def field_blur(self, *_):
        self.commit_fields(prompt=False)
        return False

    def commit_fields(self, prompt=True):
        try:
            updates = deband_updates(self.deband_edits())
        except ValueError as error:
            if prompt:
                self.error_dialog(str(error))
            else:
                self.status(str(error))
            return False
        if updates:
            for key, value in updates.items():
                self.deband_values[key].set_text(value or "")
            self.edit_options(updates)
        return True

    def dirty(self):
        return (self.name.get_text() != self.original_name or self.text() != self.original_text
                or bool(self.deband_edits())
                or (self.row == "new" and bool(self.original_name or self.original_text)))

    def update_save_state(self, *_):
        if self.loading or self.row is None:
            return
        label = ("Unsaved edits" if self.dirty() else "Queued until Plezy closes" if self.store.pending
                 else "All changes saved")
        self.save_state.set_text(label)

    def leave_draft(self):
        if not self.dirty():
            return True
        answer = question(self.window, "Save your changes to this configuration?",
                          ("Cancel", 0, "Discard", 1, "Save", 2))
        return answer == 1 or (answer == 2 and self.save())

    def show(self, row, name="", text=""):
        self.loading = True
        self.row = row
        if isinstance(row, int):
            preset = self.document["presets"][row]
            name, text = preset["name"], preset["text"]
        elif row == "current":
            name, text = "Current configuration", self.player.strip(self.document["active"])
        else:
            self.search.set_text("")
        self.original_name, self.original_text = name, text
        self.name.set_text(name)
        self.name.set_sensitive(row != "current")
        self.history = []
        self.deband_options = None
        self.set_text(text_key(text))
        self.delete_button.set_sensitive(isinstance(row, int))
        self.save_button.set_label("Save changes" if row == "current" else "Save preset")
        self.apply_button.set_label("Apply configuration" if row == "current" else "Use preset")
        self.refresh()

    @staticmethod
    def preset_header(row, previous):
        if row.group and (previous is None or previous.group != row.group):
            header = Gtk.Label(label=row.group, xalign=0, margin=6)
            header.get_style_context().add_class("dim-label")
            row.set_header(header)
        else:
            row.set_header(None)

    def draw_list(self):
        names = tuple(preset["name"] for preset in self.document["presets"])
        active = self.active_index()
        favorites = tuple(self.favorite_rows.values())
        query = self.search.get_text().strip().casefold()
        key = (names, active, favorites, query, self.row == "new")
        self.selecting = True
        try:
            if self.list_key == key:
                return
            self.list_key = key
            for child in self.library.get_children():
                child.destroy()
            rows = [("current", "Current configuration")]
            rows.extend((i, names[i]) for i in favorites)
            rows.extend((i, name) for i, name in enumerate(names) if i not in favorites)
            if self.row == "new":
                rows.append(("new", "New preset"))
            for index, name in rows:
                if query not in name.casefold():
                    continue
                item = Gtk.ListBoxRow()
                item.index = index
                label = readout()
                label.set_text(name)
                label.set_tooltip_text(name)
                item.group = None
                if isinstance(index, int):
                    item.group = "FAVORITES" if index in favorites else "OTHER PRESETS" if favorites else "PRESETS"
                content = line(Gtk.Label(label="★" if index in favorites else ""), label,
                               Gtk.Label(label="● Active" if index == active else ""))
                content.set_border_width(6)
                item.add(content)
                self.library.add(item)
            self.library.show_all()
        finally:
            selected = self.library.get_selected_row()
            if not selected or selected.index != self.row:
                self.library.select_row(next((item for item in self.library if item.index == self.row), None))
            self.selecting = False

    def on_select(self, library, item):
        if item is None or self.selecting or item.index == self.row:
            return
        index = item.index
        if self.leave_draft():
            self.show(index)
        else:
            self.list_key = None
            self.draw_list()

    def on_activate(self, library, item):
        if isinstance(self.row, int) and self.row == item.index:
            self.save(True)

    def refresh(self):
        if self.refreshing or self.closing or self.row is None:
            return
        self.refreshing = True
        try:
            self.draw_list()
            presets = self.document["presets"]
            names = tuple(preset["name"] for preset in presets)
            choices = {**self.comparison_rows, "Default": self.store.default_row(presets)}
            for side, combo in self.inputs.items():
                if self.names != names:
                    combo.remove_all()
                    combo.append_text("No default" if side == "Default" else "Choose a preset")
                    for name in names:
                        combo.append_text(name)
                row = choices.get(side)
                combo.set_active(0 if row is None else row + 1)
            self.names = names
            target = self.comparison_target(self.active_index())
            self.compare.set_label("Switch to " + target if target else "Switch A/B")
            self.compare.set_sensitive(bool(target))
            slots = self.favorite_rows
            selected = self.row in slots.values()
            full = len(slots) >= FAVORITE_COUNT and not selected
            self.favorite.set_label("Remove favorite" if selected else "Favorites full" if full else "Add favorite")
            self.favorite.set_sensitive(isinstance(self.row, int) and not full)
            self.live.set_active(self.player.enabled(self.document["active"]))
            self.override.set_active(self.store.preset_override)
            self.scope.set_text("Global Override" if self.store.preset_override else
                                self.playing_show[1] if self.playing_show and self.pids else "Current selection")
            self.launch_button.set_label("Restart Plezy" if self.pids else "Launch Plezy")
            self.launch_button.set_sensitive(not self.fixture and self.restart_deadline is None)
            active = self.active_name(self.active_index())
            if self.reference_key != (active, self.document["active"]):
                self.reference_key = active, self.document["active"]
                self.reference_title.set_text("Active · " + active + "   (read only)")
                self.reference_text.get_buffer().set_text(self.player.strip(self.document["active"]))
            self.refresh_modules()
            summary = self.playback_summary()
            if not self.error and not self.playback_preset:
                summary += "   ·   " + active
            if self.playing_video and self.subtitle_summary:
                summary += "   ·   " + self.subtitle_summary
            self.live_status_label.set_text(summary)
            self.live_status_label.set_tooltip_text(summary)
            self.update_save_state()
            self.refresh_switcher()
        finally:
            self.refreshing = False

    update_status = refresh

    def add(self):
        if self.leave_draft():
            self.show("new")
            self.name.grab_focus()

    def duplicate(self):
        if not self.commit_fields():
            return
        base = (self.name.get_text().strip() or "Preset") + " copy"
        text = self.text()
        if not self.leave_draft():
            return
        candidate = base
        number = 2
        while candidate in self.names:
            candidate = f"{base} {number}"
            number += 1
        self.show("new", candidate, text)
        self.name.grab_focus()
        self.name.select_region(0, -1)

    def save(self, activate=False):
        if not self.commit_fields():
            return False
        try:
            row = self.save_draft(self.name.get_text(), self.text(), activate)
            self.show(row)
            self.poll_live()
            return True
        except (ValueError, OSError) as error:
            self.error_dialog(str(error))
            return False

    def delete(self):
        row = self.row
        if not isinstance(row, int):
            return
        after = copy.deepcopy(self.document)
        active = row == self.active_index()
        message = f'Delete “{after["presets"][row]["name"]}”?'
        if self.dirty():
            message += "\nThis will discard your edits to the preset."
        if active:
            message += "\nThe active settings will stay in Current configuration."
        if not self.confirm(message):
            return
        if after != self.document or self.row != row or active != (row == self.active_index()):
            self.error_dialog("The selection changed. Check the preset and try again.")
            return
        del after["presets"][row]
        try:
            self.commit(after, "" if active else self.store.selected_name)
            self.show(self.active_index())
        except (ValueError, OSError) as error:
            self.error_dialog(str(error))

    def use_saved_preset(self, row, *, automatic=False):
        try:
            after = copy.deepcopy(self.document)
            name = self.select_preset(after, row)
            reload_current = self.row == "current" and not self.dirty()
            self.commit(after, name, remember_row=None if automatic else row)
            if reload_current:
                self.show("current")
            if not automatic:
                self.poll_live()
        except (ValueError, OSError) as error:
            self.error = str(error)
        self.refresh()

    def toggle_live(self, check):
        if self.refreshing:
            return
        try:
            after = copy.deepcopy(self.document)
            after["active"] = self.player.decorate(after["active"], check.get_active())
            self.commit(after, self.store.selected_name)
            self.poll_live()
        except (ValueError, OSError) as error:
            self.error_dialog(str(error))
        self.refresh()

    def toggle_favorite(self):
        if not isinstance(self.row, int):
            return
        favorites = self.favorite_rows
        existing = next((slot for slot, row in favorites.items() if row == self.row), None)
        slot = existing or next((i for i in range(1, FAVORITE_COUNT + 1) if i not in favorites), None)
        if slot:
            try:
                self.store.set_favorite(slot, None if existing else self.document["presets"][self.row])
            except OSError as error:
                self.error_dialog(str(error))
            self.refresh()

    def change_choice(self, picker, side):
        if self.refreshing:
            return
        index = picker.get_active() - 1
        if side != "Default":
            self.set_comparison_preset(side, index)
            return
        try:
            self.store.set_default_preset(self.document["presets"][index] if index >= 0 else None)
            self.preset_context = None
            self.poll_live()
        except OSError as error:
            self.error_dialog(str(error))
        self.refresh()

    def toggle_preset_override(self):
        try:
            self.store.configure_switcher(preset_override=not self.store.preset_override)
            self.cancel_choice()
            self.preset_context = self.live_query = None
            self.poll_live()
        except OSError as error:
            self.error_dialog(str(error))
        self.refresh()

    def reload(self):
        if not self.leave_draft():
            return
        pending = self.store.pending
        if pending and not self.confirm("Discard queued preset changes and reload Plezy’s saved settings?"):
            return
        try:
            if pending != self.store.pending:
                raise ValueError("The queued edits changed. Review them before reloading.")
            if pending:
                self.store.discard()
            else:
                self.store.reload()
            self.cancel_choice()
            self.error = ""
            self.document = self.store.current
            self.show(self.active_index())
            self.poll_live()
        except (ValueError, OSError) as error:
            self.error_dialog(str(error))

    def status(self, text):
        self.note.set_text(text)
        self.note.set_tooltip_text(text)

    def error_dialog(self, text):
        question(self._picker or self.window, text, ("Close", 0), Gtk.MessageType.ERROR)

    def confirm(self, text):
        return question(self._picker or self.window, text, ("Cancel", 0, "Yes", 1)) == 1

    def check_playback(self, kind, check, complete):
        if kind in self.checks:
            return
        pids = frozenset(self.pids)
        task = self.playback_checks.submit(check, pids)

        def finish():
            if not task.done():
                return GLib.SOURCE_CONTINUE
            self.checks.pop(kind, None)
            try:
                complete(task.result() if pids == self.pids else None)
            except (OSError, ValueError) as error:
                self.error = str(error)
                self.refresh()
            return GLib.SOURCE_REMOVE

        self.checks[kind] = task, GLib.timeout_add(35, finish)

    def cancel_check(self, job):
        GLib.source_remove(job)

    def close(self, *_):
        if self.closing or self.close_job is not None or self.native_dialog is not None:
            return True
        if self._picker:
            self._picker.present()
            return True
        if not self.leave_draft():
            return True
        if {"preset", "subtitles"}.intersection(self.checks):
            self.window.set_sensitive(False)
            self.close_job = GLib.timeout_add(75, self.finish_close)
            return True
        self.finish_close()
        return True

    def finish_close(self):
        if {"preset", "subtitles"}.intersection(self.checks):
            return GLib.SOURCE_CONTINUE
        self.closing = True
        self.close_job = None
        saved = self.store.local.get("window")
        if not self.window.is_maximized() and self.window.get_mapped():
            # xdg-shell leaves positioning to the compositor. Retain any X11 position.
            position = saved[:2] if _valid_bounds(saved) else [0, 0]
            bounds = [*position, *self.window.get_size()]
            if bounds != saved:
                try:
                    self.store.save_window(bounds)
                except OSError:
                    self.error_dialog("Could not save the editor size. Your previous size was kept.")
        for task, job in self.checks.values():
            task.cancel()
            self.cancel_check(job)
        self.playback_checks.shutdown(wait=False, cancel_futures=True)
        self.close_modules()
        self.stop_playback()
        self.close_themes()
        self.window.destroy()
        return GLib.SOURCE_REMOVE


def main(args):
    fixture = args[:1] == ["--fixture"]
    if args and (not fixture or len(args) != 3):
        raise ValueError("Open Companion directly or supply --fixture with separate preferences and journal paths.")
    window = Gtk.Window(title=NAME)
    instance = None
    try:
        if fixture:
            preferences, journal = (Path(value).resolve() for value in args[1:])
            executable = None
        else:
            profile = discover(window, choose=choose_profile)
            if profile is None:
                return
            preferences, journal, executable = profile
        instance = single_instance(journal if fixture else None)
        if not instance:
            question(window, NAME + " is already open.", ("Close", 0), Gtk.MessageType.INFO)
            return
        store = Store(preferences, journal, set if fixture else plezy_pids)
        editor = WaylandEditor(window, store, executable, None if fixture else instance, fixture=fixture)
        window.connect("destroy", lambda _: Gtk.main_quit())

        def report_error(kind, _error, _traceback):
            editor.status(f"Unexpected {kind.__name__}. Check your changes before retrying.")

        previous, sys.excepthook = sys.excepthook, report_error
        try:
            Gtk.main()
        finally:
            sys.excepthook = previous
    except (OSError, ValueError, KeyError, GLib.Error) as error:
        detail = str(error) if isinstance(error, ValueError) else "Check profile access and the extracted app folder."
        question(window, detail, ("Close", 0), Gtk.MessageType.ERROR)
    finally:
        if instance:
            close_handle(instance)
        window.destroy()
