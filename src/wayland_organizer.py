# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Native screenshot destination controls. Only the shared watcher handles files."""
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from desktop import open_folder
from organizer import WatchController
from playback import LAUNCH_OPTIONS


OPTION = "start_screenshot_watching"


def note(text=""):
    return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                     max_width_chars=60, hexpand=True)


def heading(text):
    label = note(text)
    label.get_style_context().add_class("title")
    return label


def workspace(main, inspector):
    """The editor stacks these columns on narrow displays."""
    for widget in inspector.get_children():
        if isinstance(widget, Gtk.Label) and widget.get_line_wrap():
            widget.set_max_width_chars(30)
    body = Gtk.Box(spacing=12)
    main.set_hexpand(True)
    main.set_border_width(8)
    inspector.set_hexpand(False)
    inspector.set_size_request(310, -1)
    inspector.set_border_width(12)
    inspector.get_style_context().add_class("companion-panel")
    body.add(main)
    body.add(inspector)
    return body


class OrganizerView(WatchController):
    open_folder = staticmethod(open_folder)

    def __init__(self, editor):
        super().__init__(editor, GLib.timeout_add, GLib.source_remove)
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        tools = Gtk.Box(spacing=8)
        tools.add(heading("Screenshot watching"))
        self.status = note()
        self.toggle = Gtk.Button()
        self.toggle.get_style_context().add_class("suggested-action")
        self.toggle.connect("clicked", lambda _: self.toggle_watch())
        tools.add(self.status)
        tools.add(self.toggle)
        main.add(tools)
        main.add(Gtk.Separator())
        main.add(heading("Plezy screenshot folder"))
        self.source = note("Detected automatically while watching.")
        main.add(self.source)
        self.startup = Gtk.CheckButton(label=LAUNCH_OPTIONS[OPTION])
        self.startup.connect("toggled", self.change_startup)
        main.add(self.startup)
        main.add(Gtk.Separator())
        main.add(heading("Move screenshots to"))
        row = Gtk.Box(spacing=8)
        self.destination = Gtk.Entry(hexpand=True, width_chars=15)
        self.destination.get_accessible().set_name("Screenshot destination")
        self.browse_button = Gtk.Button(label="Browse…")
        self.open_button = Gtk.Button(label="Open Folder")
        self.browse_button.connect("clicked", self.browse)
        self.open_button.connect("clicked", lambda _: self.open_destination())
        row.add(self.destination)
        row.add(self.browse_button)
        row.add(self.open_button)
        main.add(row)
        main.add(note("Only new JPEG, PNG and WebP files confirmed by Plezy move. "
                      "Older screenshots stay where they are."))
        main.add(heading("No copy stays in the source folder."))
        self.detail = note()
        main.add(self.detail)
        example = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        example.add(heading("Destination preview"))
        example.add(note("Example folders for confirmed captures"))
        self.preview_root = note()
        example.add(self.preview_root)
        for title in ("Garden Club", "Northern Skies", "Unsorted"):
            folder = Gtk.Box(spacing=8, margin_start=20)
            folder.add(Gtk.Image.new_from_icon_name("folder-symbolic", Gtk.IconSize.MENU))
            folder.add(note(title))
            example.add(folder)
        example.add(note("Unknown shows go to Unsorted. If a name is taken, a number keeps both files."))
        self.page = workspace(main, example)
        self.destination.connect("changed", self.update_destination)
        self.set_destination(editor.store.organizer.get("destination", ""))
        self.update_destination()
        self.update_startup_hint()

    def change_startup(self, check):
        if check.get_active() == bool(self.editor.store.launch_options.get(OPTION)):
            return
        try:
            self.editor.store.configure_launch(OPTION, check.get_active())
        except OSError as error:
            self.editor.error_dialog(str(error))
        self.update_startup_hint()
        self.editor.refresh()

    def update_startup_hint(self):
        self.startup.set_active(bool(self.editor.store.launch_options.get(OPTION)))
        super().update_startup_hint()

    def browse(self, button):
        dialog = Gtk.FileChooserNative.new("Move screenshots to", self.editor.window,
                                           Gtk.FileChooserAction.SELECT_FOLDER, "Choose", "Cancel")
        dialog.set_modal(True)
        try:
            response = self.editor.run_native_dialog(dialog)
            if not self.watch and response == Gtk.ResponseType.ACCEPT and dialog.get_filename():
                self.set_destination(dialog.get_filename())
        finally:
            dialog.destroy()

    def get_destination(self):
        return self.destination.get_text()

    def set_destination(self, destination):
        self.destination.set_text(destination)

    def set_source(self, source):
        self.source.set_text(source)

    def update_destination(self, *_):
        raw = self.get_destination()
        self.preview_root.set_text((Path(raw).name or raw) if raw.strip() else "Destination folder")
        self.update_open_button()

    def open_button_ready(self, ready):
        self.open_button.set_sensitive(ready)

    def open_error(self, message):
        self.editor.error_dialog(message)

    def show(self, status, detail, role="information"):
        self.status.set_text(status)
        self.detail.set_text(detail)
        active = self.watch is not None
        self.toggle.set_label("Stop watching" if active else "Start watching")
        self.destination.set_sensitive(not active)
        self.browse_button.set_sensitive(not active)
