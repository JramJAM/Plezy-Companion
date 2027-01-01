# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""GTK controls for Companion's playback modules, independent of Tk and X11."""
from fractions import Fraction

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from auto_shaders import BANDS, CHOICES, CUTOFFS
from module_settings import POSITIONS, ShowCatalog, shader_ranges, shader_rules, shader_status, subtitle_details
from presets import Conflict
from shows import cached_show_titles
from wayland_organizer import OrganizerView, heading, note, workspace


def column():
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)


def button(text, action, primary=False):
    control = Gtk.Button(label=text)
    if primary:
        control.get_style_context().add_class("suggested-action")
    control.connect("clicked", lambda _: action())
    return control


class DialogueControls:
    """Preview a change locally. Refresh only when the selected scope or saved value changes."""

    def __init__(self, page, compact=False):
        self.compact = compact
        self.preview = Gtk.Label(justify=Gtk.Justification.CENTER, wrap=True, xalign=.5,
                                 max_width_chars=25, height_request=120 if compact else 190)
        self.preview.get_accessible().set_name("Subtitle preview")
        # A local sample background, never a screen grab. The native label handles
        # wrapping, monitor scale and font changes without a Python Cairo binding.
        background = Gtk.CssProvider()
        background.load_from_data(b"label {background-image: linear-gradient(to bottom, "
                                  b"#42417e, #bd7797 38%, #ffa977 57%, #74517c 62%, #141b35);"
                                  b"border-radius: 6px; padding: 10px;}")
        self.preview.get_style_context().add_provider(background, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        page.add(heading("Dialogue position"))
        positions = Gtk.Box(spacing=8, homogeneous=True)
        self.positions = {}
        first = None
        for key, name in POSITIONS.items():
            control = Gtk.RadioButton.new_with_label_from_widget(first, name)
            if first is None:
                first = control
            self.positions[key] = control
            positions.add(control)
            control.connect("toggled", self.redraw)
        page.add(positions)
        size_row = Gtk.Box(spacing=8)
        page.add(heading("Dialogue size"))
        size_row.add(Gtk.Label(label="50%"))
        self.size = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 50, 250, 5)
        self.size.set_hexpand(True)
        self.size.set_draw_value(False)
        self.size.get_accessible().set_name("Dialogue size in percent")
        self.size.set_value(100)
        self.size.connect("change-value", self.snap)
        self.size.connect("value-changed", self.redraw)
        self.percent = Gtk.Label(width_chars=5, xalign=1)
        size_row.add(self.size)
        size_row.add(self.percent)
        page.add(size_row)
        self.redraw()

    @staticmethod
    def snap(scale, scroll, value):
        scale.set_value(round(value / 5) * 5)
        return True

    def settings(self):
        position = next(key for key, control in self.positions.items() if control.get_active())
        return {"position": position, "size": round(self.size.get_value())}

    def redraw(self, widget=None):
        if widget in self.positions.values() and not widget.get_active():
            return
        settings = self.settings()
        self.percent.set_text(f"{settings['size']}%")
        self.preview.set_yalign({"bottom": .95, "center": .5, "top": .05}[settings["position"]])
        points = (11 if self.compact else 15) * settings["size"] / 100
        self.preview.set_markup(f'<span size="{round(points * Pango.SCALE)}" weight="bold" '
                                'foreground="#ffffff" background="#171428"> The light is fading. </span>')

    def load(self, saved, enabled):
        self.positions[saved["position"] if saved else "bottom"].set_active(True)
        self.size.set_value(saved["size"] if saved else 100)
        for control in (*self.positions.values(), self.size):
            control.set_sensitive(enabled)


class ShowLibrary(ShowCatalog):
    lookup_titles = staticmethod(cached_show_titles)

    def __init__(self, editor):
        super().__init__(editor, GLib.timeout_add, GLib.source_remove)
        main, panel = column(), column()
        self.search = Gtk.SearchEntry(placeholder_text="Search shows…")
        self.search.connect("changed", lambda _: self.refresh())
        main.add(self.search)
        self.rows = Gtk.ListStore(str, str, str, str)
        self.tree = Gtk.TreeView(model=self.rows, enable_search=False)
        self.tree.get_accessible().set_name("Shows")
        for index, name in ((0, "Show"), (2, "Saved preset"), (3, "Saved subtitles")):
            renderer = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END, ypad=6)
            field = Gtk.TreeViewColumn(name, renderer, text=index)
            field.set_expand(True)
            field.set_resizable(True)
            field.set_min_width(120)
            self.tree.append_column(field)
        self.tree.set_tooltip_column(0)
        viewport = Gtk.ScrolledWindow(min_content_height=180, vexpand=True, shadow_type=Gtk.ShadowType.IN)
        viewport.add(self.tree)
        main.add(viewport)
        self.note = note()
        self.title = heading("No show selected")
        main.add(self.note)
        panel.add(self.title)
        panel.add(Gtk.Separator())
        panel.add(heading("Picture preset"))
        self.preset = Gtk.ComboBoxText(hexpand=True)
        self.preset.get_accessible().set_name("Show preset")
        self.preset.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
        self.preset_save = button("Save preset", lambda: self.save("preset"), True)
        self.preset_clear = button("Clear preset", lambda: self.save("preset", True))
        row = Gtk.Box(spacing=8)
        panel.add(self.preset)
        row.add(self.preset_clear)
        row.add(self.preset_save)
        panel.add(row)
        panel.add(Gtk.Separator())
        self.dialogue = DialogueControls(panel, compact=True)
        self.subtitle_save = button("Save subtitles", lambda: self.save("subtitles"), True)
        self.subtitle_clear = button("Clear subtitles", lambda: self.save("subtitles", True))
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        row.add(self.subtitle_clear)
        row.add(self.subtitle_save)
        panel.add(row)
        panel.add(self.dialogue.preview)
        self.page = workspace(main, panel)
        self.selection = self.tree.get_selection()
        self.selection.set_mode(Gtk.SelectionMode.BROWSE)
        self.handler = self.selection.connect("changed", self.load_selection)
        self.key = None

    def warn(self, text):
        self.note.set_text(text)

    def refresh(self):
        result = self.visible_rows(self.search.get_text())
        if result is None:
            return
        rows, playing, count, message = result
        self.note.set_text(("1 show" if count == 1 else f"{count} shows") + "   ·   " + message)
        # Rebuilding the model emits a temporary empty selection. Suppress it
        # so an unrelated playback update cannot discard the user's edits.
        with self.selection.handler_block(self.handler):
            self.rows.clear()
            target = 0
            for index, (title, key, preset, subs) in enumerate(rows):
                if key == self.key:
                    target = index
                if key == playing:
                    title = "▶  " + title
                self.rows.append((title, key, preset, subs))
            if rows:
                path = Gtk.TreePath.new_from_indices([target])
                self.tree.set_cursor(path)
                self.tree.scroll_to_cell(path)
        self.load_selection()

    def load_selection(self, *_):
        model, selected = self.selection.get_selected()
        self.key = key = model[selected][1] if selected is not None else None
        self.title.set_text(model[selected][0] if key else "No show selected")
        presets = self.editor.document["presets"]
        row = self.store.show_row(key, presets)
        names = tuple(item["name"] for item in presets)
        if self.preset_context != (key, row, names):
            self.preset_context = (key, row, names)
            self.preset.remove_all()
            for name in names:
                self.preset.append_text(name)
            self.preset.set_active(row if row is not None else -1)
        subs = self.store.subtitles.get(key)
        if self.subtitle_context != (key, subs):
            self.subtitle_context = (key, subs)
            self.dialogue.load(subs, bool(key))
        self.preset.set_sensitive(bool(key and names))
        self.preset_save.set_sensitive(bool(key and names))
        self.preset_clear.set_sensitive(row is not None)
        self.subtitle_save.set_sensitive(bool(key))
        self.subtitle_clear.set_sensitive(bool(subs))

    def save(self, section, clear=False):
        if not self.key:
            return
        try:
            if section == "preset":
                index = self.preset.get_active()
                if not clear and index < 0:
                    self.warn("Choose a preset to save.")
                    return
                self.save_preset(self.key, None if clear else index)
            else:
                self.store.save_subtitles(self.key, None if clear else self.dialogue.settings())
        except OSError as error:
            self.editor.error_dialog(str(error))
            return
        self.editor.poll_live()
        self.editor.refresh()
        self.note.set_text(f"{section.capitalize()} {'cleared' if clear else 'saved'}.")


class ShaderView:
    def __init__(self, editor):
        self.editor = editor
        main, panel = column(), column()
        saved = editor.store.auto_shaders
        self.toggle = Gtk.CheckButton(label="Enable Auto Shaders")
        self.toggle.connect("toggled", self.switch)
        header = Gtk.Box(spacing=8)
        header.add(heading("Shader rules"))
        header.add(self.toggle)
        main.add(header)
        panel.add(heading("Bitrate cutoffs"))
        fields = Gtk.Grid(column_spacing=12, row_spacing=6)
        self.cutoffs = []
        for row, (key, name) in enumerate(zip(CUTOFFS, ("Low limit", "Medium limit", "High limit"))):
            field = Gtk.Entry(width_chars=7, text=str(saved[key]), hexpand=True)
            field.get_accessible().set_name(name + " in Mbps")
            field.connect("activate", lambda _: self.save())
            self.cutoffs.append(field)
            fields.attach(Gtk.Label(label=name, xalign=0), 0, row, 1, 1)
            fields.attach(field, 1, row, 1, 1)
            fields.attach(Gtk.Label(label="Mbps"), 2, row, 1, 1)
        panel.add(fields)
        panel.add(button("Save cutoffs", self.save, True))
        main.add(Gtk.Separator())
        table = Gtk.Grid(column_spacing=16, row_spacing=18)
        for index, title in enumerate(("Band", "Average bitrate", "Shader preset")):
            table.attach(heading(title), index, 0, 1, 1)
        self.titles, self.ranges, self.pickers = {}, {}, {}
        for row, (key, name) in enumerate(BANDS.items(), 1):
            self.titles[key] = Gtk.Label(label=name, xalign=0)
            self.ranges[key] = note()
            picker = Gtk.ComboBoxText(hexpand=True)
            picker.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
            picker.get_accessible().set_name(name + " shader preset")
            for choice in CHOICES:
                picker.append_text(choice)
            picker.connect("changed", self.select, key)
            self.pickers[key] = picker
            table.attach(self.titles[key], 0, row, 1, 1)
            table.attach(self.ranges[key], 1, row, 1, 1)
            table.attach(picker, 2, row, 1, 1)
        main.add(table)
        main.add(Gtk.Separator())
        self.status = note()
        main.add(self.status)
        self.meter = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, .01)
        self.meter.set_draw_value(False)
        self.meter.set_can_focus(False)
        self.meter.set_sensitive(False)
        self.meter.set_no_show_all(True)
        self.meter.get_accessible().set_name("Current bitrate relative to cutoffs")
        self.scale_key = None
        main.add(self.meter)
        main.add(note("Shader choices save automatically and apply to the next video. "
                      "Choose Off to remove processing or Keep Plezy setting to leave it alone."))
        panel.add(Gtk.Separator())
        panel.add(heading("Shader preference"))
        panel.add(note("Plezy’s remembered shader can conflict with Auto Shaders. In Plezy, choose "
                       "Settings → Video Playback → Remember Player Changes → Shader Preset → Don’t save. "
                       "Close Plezy before changing that preference here."))
        self.stop_saving = button("Set Plezy to Don’t save", self.stop_remembering)
        self.stop_saving.set_halign(Gtk.Align.START)
        panel.add(self.stop_saving)
        panel.add(note("Companion applies a shader once per video. The in-player shader selector may "
                       "show a different preset or Off. Later changes in Plezy take priority."))
        self.page = workspace(main, panel)

    def stop_remembering(self):
        try:
            changed = self.editor.store.stop_remembering_shaders()
        except Conflict as error:
            self.editor.error_dialog(str(error))
        except (OSError, ValueError):
            self.editor.error_dialog("Could not confirm the change. Check Shader Preset in Plezy "
                                     "under Video Playback → Remember Player Changes.")
        else:
            self.editor.status("Plezy’s Shader Preset is " + ("now" if changed else "already") + " set to Don’t save.")

    def select(self, picker, band):
        choice = picker.get_active_text()
        if choice and choice != self.editor.store.auto_shaders[band]:
            self.persist({band: choice})

    def switch(self, toggle):
        if toggle.get_active() != self.editor.store.auto_shaders["enabled"]:
            if toggle.get_active():
                self.save()
            else:
                self.persist({"enabled": False})

    def save(self):
        try:
            rules = shader_rules(self.editor.store.auto_shaders, self.toggle.get_active(),
                                 (field.get_text() for field in self.cutoffs))
        except ValueError:
            self.refresh()
            self.editor.error_dialog("Enter three positive numbers in increasing order from low to high.")
            return
        self.persist(rules)

    def persist(self, changes):
        try:
            self.editor.store.save_auto_shaders(changes)
        except OSError as error:
            self.refresh()
            self.editor.error_dialog(str(error))
            return
        self.editor.poll_live()
        self.editor.refresh()

    def refresh(self):
        saved = self.editor.store.auto_shaders
        self.toggle.set_active(saved["enabled"])
        live = all(self.editor.player.enabled(doc["active"]) for doc in (self.editor.store.disk, self.editor.document))
        text, active = shader_status(self.editor, saved["enabled"], live)
        self.status.set_text("Current playback   ·   " + text)
        rate = self.editor.shader_rate if active else None
        self.meter.set_visible(rate is not None)
        if rate is not None:
            limits = tuple(saved[key] for key in CUTOFFS)
            # Normalize before crossing GTK's double boundary. Older profiles can
            # have a derived upper cutoff outside the finite float range.
            maximum = max(Fraction(limits[-1]) * 4 / 3, Fraction(rate))
            if self.scale_key != (limits, maximum):
                self.meter.clear_marks()
                for limit in limits:
                    self.meter.add_mark(float(Fraction(limit) / maximum), Gtk.PositionType.BOTTOM, str(limit))
                self.scale_key = limits, maximum
            self.meter.set_value(float(Fraction(rate) / maximum))
        for band, limits in zip(BANDS, shader_ranges(saved)):
            self.titles[band].set_text(BANDS[band] + ("   ✓" if band == active else ""))
            self.ranges[band].set_text(limits)
            self.pickers[band].set_active(CHOICES.index(saved[band]))


class ModulesMixin:
    def build_modules(self):
        self.organizer = OrganizerView(self)
        self.shader_view = ShaderView(self)
        self.show_library = ShowLibrary(self)
        self.subtitle_context = None
        self.subtitle_summary = ""
        self.library_visible = False
        preview, page = column(), column()
        preview.add(heading("Subtitle preview   ·   Sample scene"))
        self.dialogue = DialogueControls(page)
        self.dialogue.preview.set_vexpand(True)
        preview.add(self.dialogue.preview)
        page.add(Gtk.Separator())
        self.global_override = Gtk.CheckButton(label="Global Override")
        self.global_override.connect("toggled", self._global_changed)
        scope = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True)
        scope.get_accessible().set_name("Scope divider")
        self.subtitle_status, self.subtitle_saved, self.subtitle_hint = note(), note(), note()
        self.subtitle_status.set_max_width_chars(14)
        scope_details = column()
        scope_details.add(Gtk.Label(label="Scope", xalign=0))
        scope_details.add(self.subtitle_status)
        scope.pack1(scope_details, True, False)
        scope.pack2(self.global_override, False, False)
        scope.connect("notify::max-position", self._fit_scope)
        scope.connect("button-release-event", self._save_scope)
        scope.connect("key-release-event", self._save_scope)
        page.add(scope)
        for label in (self.subtitle_saved, self.subtitle_hint):
            page.add(label)
        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True, valign=Gtk.Align.END)
        self.subtitle_reset = button("Use player settings", lambda: self.save_subtitles(True))
        self.subtitle_save = button("Apply", self.save_subtitles, True)
        actions.add(self.subtitle_save)
        actions.add(self.subtitle_reset)
        page.add(actions)
        return {"Auto Shaders": self.shader_view.page, "Subtitle Control": workspace(preview, page),
                "Per-Show Settings": self.show_library.page, "Screenshot Sorter": self.organizer.page}

    def _fit_scope(self, scope, *_):
        width = self.store.scope_width or 0
        minimum = self.global_override.get_preferred_width().minimum_width
        scope.set_position(max(scope.props.min_position, scope.props.max_position - max(0, width - minimum)))

    def _save_scope(self, scope, event):
        extra = scope.props.max_position - scope.get_position()
        width = self.global_override.get_preferred_width().minimum_width + extra if extra > 0 else None
        if width != self.store.scope_width:
            try:
                self.store.save_scope_width(width)
            except OSError as error:
                self._fit_scope(scope)
                self.error_dialog(str(error))
        return False

    def _global_changed(self, check):
        if check.get_active() != bool(self.store.global_subtitles.get("enabled")):
            self.toggle_global_subtitles()

    def toggle_global_subtitles(self):
        current = self.store.global_subtitles
        try:
            self.store.configure_global_subtitles(not current.get("enabled"),
                                                  current.get("settings") or self.subtitle_controls())
        except OSError as error:
            self.refresh_subtitles()
            self.error_dialog(str(error))
            return
        self.poll_live()
        self.refresh()

    def toggle_auto_shaders(self):
        self.shader_view.toggle.set_active(not self.store.auto_shaders["enabled"])

    def subtitle_controls(self):
        return self.dialogue.settings()

    def refresh_subtitles(self):
        context = self.subtitle_scope()
        scope, source, saved = context
        self.global_override.set_active(scope == "Global")
        if self.subtitle_context != context:
            self.subtitle_context = context
            self.dialogue.load(saved, bool(scope))
            actions = {"Global": "Apply globally", "This show": "Apply to this show",
                       "This playback": "Apply for now"}
            self.subtitle_save.set_label(actions.get(scope, "Apply to this video"))
            self.subtitle_save.set_sensitive(bool(scope))
            self.subtitle_reset.set_sensitive(bool(saved and scope != "Global"))
        message, self.subtitle_summary, hint = subtitle_details(self, context)
        self.subtitle_status.set_text(message)
        self.subtitle_saved.set_text("Saved setting   ·   " + self.subtitle_summary if scope else "")
        self.subtitle_hint.set_text(hint)

    def module_opened(self, label):
        self.library_visible = label == "Per-Show Settings"
        if self.library_visible:
            self.show_library.open()
        self.refresh_modules()

    def refresh_modules(self):
        self.refresh_subtitles()
        self.shader_view.refresh()
        if self.library_visible:
            self.show_library.refresh()
        if self.organizer.startup.get_active() != bool(self.store.launch_options.get("start_screenshot_watching")):
            self.organizer.update_startup_hint()

    def close_modules(self):
        self.organizer.close()
        self.show_library.close()
