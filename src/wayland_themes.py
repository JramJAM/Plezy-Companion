# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Native GTK appearance and theme management. All edits use Companion's Store."""
import os
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, Gtk, Pango

from theme_library import SYSTEM, TOKENS, export_name, partner


def _short(text, limit=90):
    return " ".join(text.replace("\x00", " ").splitlines())[:limit]


def _colors(theme):
    return {key: theme.roles[role] for key, role in TOKENS.items()}


def _provider(css):
    provider = Gtk.CssProvider()
    provider.load_from_data(css.encode())
    return provider


# Only validated six-digit colors enter CSS. Keep the desktop's font metrics,
# scaling, animations, control geometry and keyboard interaction.
_CUSTOM = """
.background, headerbar, toolbar, notebook > header, stack, viewport {
    background: %(bg)s; color: %(text)s; }
list, menu, popover, notebook, treeview.view, .view, .companion-panel {
    background: %(panel)s; color: %(text)s; }
row:nth-child(even) { background: %(alternate_row)s; }
entry, spinbutton, textview text, combo box {
    background: %(input)s; color: %(input_text)s; border-color: %(input_border)s;
    caret-color: %(input_text)s; }
button, modelbutton {
    background: %(secondary_button)s; color: %(secondary_button_text)s;
    border-color: %(strong)s; text-shadow: none; box-shadow: none; }
button.suggested-action, check:checked, radio:checked, scale highlight, progress {
    background: %(button)s; color: %(button_text)s; }
button:hover, menuitem:hover, modelbutton:hover, scrollbar slider:hover {
    background: %(hover)s; color: %(hover_text)s; }
button:active, button:checked {
    background: %(pressed)s; color: %(pressed_text)s; }
selection, row:selected, treeview.view:selected, notebook tab:checked {
    background: %(select)s; color: %(selected)s; }
scrollbar slider { background: %(strong)s; }
*:focus { outline-color: %(focus)s; outline-style: solid; outline-width: 2px; }
*:disabled { color: %(disabled)s; }
"""


def _preference(schema_name, key):
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup(schema_name, True) if source else None
    if schema and schema.has_key(key):
        return Gio.Settings.new_full(schema, None, None)


class ThemesMixin:
    def init_themes(self):
        self._picker = None
        self._providers = []
        self._screen = self.window.get_screen()
        self._settings = Gtk.Settings.get_for_screen(self._screen)
        self._scheme = _preference("org.gnome.desktop.interface", "color-scheme")
        self._contrast = _preference("org.gnome.desktop.a11y.interface", "high-contrast")
        self._subscriptions = []
        self.mode_button = Gtk.Button()
        self.mode_button.connect("clicked", self._switch_mode)
        self.mode_button.connect("button-press-event", self._reset_mode)
        self.themes_button = Gtk.Button(label="Color themes")
        self.themes_button.connect("clicked", self.open_themes)
        self._apply_theme()
        for source, signal in ((self._settings, "notify::gtk-theme-name"),
                               (self._settings, "notify::gtk-application-prefer-dark-theme"),
                               (self._scheme, "changed::color-scheme"),
                               (self._contrast, "changed::high-contrast")):
            if source:
                self._subscriptions.append((source, source.connect(signal, self._apply_theme)))

    def _clear_providers(self):
        for provider in self._providers:
            Gtk.StyleContext.remove_provider_for_screen(self._screen, provider)
        self._providers.clear()

    def close_themes(self):
        for source, signal in self._subscriptions:
            source.disconnect(signal)
        self._subscriptions.clear()
        if self._picker:
            self._picker.destroy()
            self._picker = None
        self._clear_providers()

    def _install(self, provider):
        Gtk.StyleContext.add_provider_for_screen(
            self._screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + len(self._providers))
        self._providers.append(provider)

    def _apply_theme(self, *_):
        self._clear_providers()
        library = self.store.palette
        choice = self.store.appearance_choice
        self._active = None
        if choice.startswith("theme:"):
            key = choice[6:].casefold()
            self._active = next((t for t in library.themes.values() if t.id.casefold() == key), None)
            if not self._active:
                library.notice = "The selected color theme is unavailable. Using System Default."
                if not (library.defaults.error or library.personal.error):
                    try:
                        self.store.set_theme(SYSTEM)
                    except OSError:
                        library.notice += " Could not save System Default."

        override = os.environ.get("GTK_THEME")
        name = override or self._settings.props.gtk_theme_name or ""
        contrast = "highcontrast" in name.casefold().replace("-", "")
        self._high = contrast or bool(self._contrast and self._contrast.get_boolean("high-contrast"))
        style = self.window.get_style_context()
        found_bg, bg = style.lookup_color("theme_bg_color")
        found_fg, fg = style.lookup_color("theme_fg_color")
        native_dark = ("dark" in name.casefold() or self._settings.props.gtk_application_prefer_dark_theme)
        if found_bg and found_fg:
            native_dark = sum(tuple(bg)[:3]) < sum(tuple(fg)[:3])
        scheme = self._scheme.get_string("color-scheme") if self._scheme and not override else ""
        self._system_dark = {"prefer-dark": True, "prefer-light": False}.get(scheme, native_dark)
        self._dark = {"manual-dark": True, "manual-light": False}.get(choice, self._system_dark)
        if self._high:
            self._dark = native_dark
            if not contrast:
                self._install(Gtk.CssProvider.get_named("HighContrast", "dark" if native_dark else None))
        else:
            self._install(_provider("""
                .companion-panel { background-color: alpha(currentColor, 0.04); }
                .modules button { border-radius: 0; }
                .modules button:checked { border-bottom: 3px solid currentColor; }
            """))
            if self._active:
                self._dark = self._active.dark
            if self._dark != native_dark:
                self._install(Gtk.CssProvider.get_named("Adwaita", "dark" if self._dark else None))
            if self._active:
                self._install(_provider(_CUSTOM % _colors(self._active)))
        other = partner(library.themes, self._active)
        target = "light mode" if self._dark else "dark mode"
        if other:
            target = f"{_short(other.name)} ({other.mode})"
        action = "Restore System Default" if self._high else f"Switch to {target}"
        self.mode_button.set_label("☾" if self._dark else "☀")
        self.mode_button.get_accessible().set_name(action)
        self.mode_button.set_tooltip_text(action + ". Shift-click or right-click to restore System Default.")
        if self._picker and self._picker.choices.get_active() >= 0:
            self._picker.preview()

    def _reset_mode(self, button, event):
        if event.button == 3 or (event.button == 1 and event.state & Gdk.ModifierType.SHIFT_MASK):
            self._save_theme(SYSTEM)
            return True
        return False

    def _switch_mode(self, *_):
        other = partner(self.store.palette.themes, self._active)
        if self._high:
            choice = SYSTEM
        elif other:
            choice = "theme:" + other.id
        elif self._system_dark != self._dark:
            choice = SYSTEM
        else:
            choice = "manual-light" if self._dark else "manual-dark"
        self._save_theme(choice)

    def _save_theme(self, choice):
        try:
            if self.store.appearance_choice != choice:
                self.store.set_theme(choice)
        except OSError as error:
            self.error_dialog(f"Could not save theme. {error}")
            return False
        self.store.palette.notice = None
        self._apply_theme()
        return True

    def open_themes(self, *_):
        if self._picker:
            self._picker.present()
            return
        self.store.palette.reload()
        self._apply_theme()
        self._picker = ThemePicker(self)
        self._picker.show_all()
        self._picker.populate()


class ThemePicker(Gtk.Dialog):
    """Browse variants without changing the editor until Apply is activated."""

    def __init__(self, editor):
        super().__init__(title="Color themes", transient_for=editor.window, modal=True,
                         destroy_with_parent=True)
        self.editor = editor
        self.library = editor.store.palette
        self.connect("response", lambda *_: self.destroy())
        self.connect("destroy", lambda *_: setattr(editor, "_picker", None))
        self.add_button("Done", Gtk.ResponseType.CLOSE)
        self.set_default_size(650, 490)
        scroll = Gtk.ScrolledWindow()
        self.get_content_area().pack_start(scroll, True, True, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, border_width=14)
        scroll.add(box)
        self.current = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        box.add(self.current)
        self.choices = Gtk.ComboBoxText()
        self.choices.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
        self.choices.get_accessible().set_name("Preview a theme")
        box.add(self.choices)
        self.choices.connect("changed", self.preview)
        preview_area = Gtk.EventBox()
        self.sample = Gtk.Grid()
        preview_area.add(self.sample)
        box.pack_start(preview_area, True, True, 0)
        self.description = Gtk.Label(xalign=0, wrap=True, max_width_chars=50)
        box.add(self.description)
        actions = Gtk.Box(spacing=8)
        box.add(actions)
        self.variant = self._button(actions, "Preview other mode", self._variant)
        apply = self._button(actions, "Apply", self._apply)
        apply.get_style_context().add_class("suggested-action")
        self._button(actions, "Add themes…", self._add)
        self.remove = self._button(actions, "Remove…", self._remove)
        self.export = Gtk.MenuButton(label="Export…")
        actions.add(self.export)
        self.connect("popup-menu", self._show_export)
        preview_area.connect("button-press-event", self._context_click)
        self.feedback = Gtk.Label(xalign=0, wrap=True, max_width_chars=50)
        box.add(self.feedback)

    @staticmethod
    def _button(box, name, callback):
        button = Gtk.Button(label=name)
        button.connect("clicked", callback)
        box.add(button)
        return button

    def populate(self, notice=""):
        # Use indices so even opaque imported IDs never become GTK identifiers.
        self.items = [None] + sorted(self.library.themes.values(), key=lambda t: (t.name.casefold(), t.dark))
        self.choices.remove_all()
        self.choices.append_text("System Default")
        for item in self.items[1:]:
            self.choices.append_text(f"{_short(item.name)}  ·  {item.mode}")
        self.choices.set_active(self.items.index(self.editor._active))
        self.feedback.set_text(" ".join(filter(None, (notice, self.library.warning))))

    def preview(self, *_):
        index = self.choices.get_active()
        if index < 0:
            return
        self.theme = theme = self.items[index]
        active = self.editor._active
        current = "System Default"
        if self.editor._high:
            current = "High contrast"
        elif active:
            current = f"{_short(active.name)} ({active.mode})"
        elif self.editor.store.appearance_choice in ("manual-dark", "manual-light"):
            current = "Dark mode" if self.editor._dark else "Light mode"
        self.current.set_text("Current appearance — " + current)
        self.other = partner(self.library.themes, theme)
        self.variant.set_sensitive(bool(self.other))
        self.variant.set_label("Preview " + self.other.mode if self.other else "Preview other mode")
        self.remove.set_sensitive(bool(theme))
        self._export_menu()
        for child in self.sample.get_children():
            child.destroy()
        description = "Follow your desktop colors and appearance."
        if theme:
            description = f"{self.library.owner(theme.id).path.name} • {_short(theme.description, 300)}"
        if self.editor._high:
            description = "High contrast takes priority. Your choice returns when it ends."
        elif theme:
            self._sample(theme)
        self.description.set_text(description)
        self.sample.show_all()

    def _sample(self, theme):
        colors = _colors(theme)

        def cell(row, column, width, text, bg, fg):
            label = Gtk.Label(label=text, hexpand=True, vexpand=True)
            provider = _provider(f"label {{ background: {bg}; color: {fg}; padding: 4px; }}")
            label.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 5)
            self.sample.attach(label, column, row, width, 1)

        cell(0, 0, 5, "Select Module     ·     Preset   Blue Hour", colors["sidebar"], colors["sidebar_text"])
        modules = ("Conf Control", "Auto Shaders", "Subtitle Control", "Per-Show Settings", "Screenshot Sorter")
        for row, module in enumerate(modules, 1):
            cell(row, 0, 4, module, colors["panel" if row % 2 else "alternate_row"], colors["text"])
            role = "button" if row == 1 else "secondary_button"
            cell(row, 4, 1, "Open", colors[role], colors[role + "_text"])
        for column, color in enumerate(theme.swatches):
            cell(6, column, 1, "", color, color)

    def _variant(self, *_):
        self.choices.set_active(self.items.index(self.other))

    def _show_export(self, *_):
        self.export.set_active(True)
        return True

    def _context_click(self, widget, event):
        return event.button == 3 and self._show_export()

    def _apply(self, *_):
        choice = "theme:" + self.theme.id if self.theme else SYSTEM
        if self.editor._save_theme(choice):
            self.feedback.set_text("Theme applied.")

    def _files(self, title, action, filename=None):
        opening = action == Gtk.FileChooserAction.OPEN
        chooser = Gtk.FileChooserNative.new(title, self, action, "Add" if opening else "Export", "Cancel")
        chooser.set_select_multiple(opening)
        if filename:
            chooser.set_current_name(filename)
        if action != Gtk.FileChooserAction.SELECT_FOLDER:
            file_filter = Gtk.FileFilter()
            file_filter.set_name("JSON files")
            file_filter.add_pattern("*.[jJ][sS][oO][nN]")
            chooser.add_filter(file_filter)
        try:
            return chooser.get_filenames() if chooser.run() == Gtk.ResponseType.ACCEPT else []
        finally:
            chooser.destroy()

    def _add(self, *_):
        paths = self._files("Add themes", Gtk.FileChooserAction.OPEN)
        if not paths:
            return
        try:
            if not self.editor._active and self.editor.store.appearance_choice.startswith("theme:"):
                self.editor.store.set_theme(SYSTEM)
                self.library.notice = None
            notice = self.library.add(paths)
        except (OSError, ValueError) as error:
            self.feedback.set_text(f"Could not add themes. {error}")
            return
        self.choices.set_active(-1)
        self.editor._apply_theme()
        self.populate(notice)

    def _remove(self, *_):
        theme = self.theme
        owner = self.library.owner(theme.id)
        prompt = f"Remove {_short(theme.name)} ({theme.mode}) from {owner.path.name}?"
        if owner is self.library.defaults:
            prompt += " This changes the installed file for everyone using this copy."
        if not self.editor.confirm(prompt):
            return
        try:
            self.library.remove(theme.id)
        except (OSError, ValueError) as error:
            self.feedback.set_text(f"Could not remove theme. {error}")
            return
        self.choices.set_active(-1)
        if theme != self.editor._active or not self.editor._save_theme(SYSTEM):
            self.editor._apply_theme()
        self.populate("Theme removed.")

    def _export_menu(self):
        menu = Gtk.Menu()
        for kind, label in (("single", "Export theme…"), ("pair", "Export light and dark together…"),
                            ("split", "Export light and dark separately…"),
                            ("collection", "Export whole collection…")):
            item = Gtk.MenuItem(label=label)
            item.set_sensitive(bool(self.other or kind == "collection" or (kind == "single" and self.theme)))
            item.connect("activate", self._export, kind)
            menu.append(item)
        menu.show_all()
        self.export.set_popup(menu)

    def _export(self, item, kind):
        theme = self.theme if kind != "collection" else None
        if kind == "split":
            paths = self._files("Choose a folder for both themes", Gtk.FileChooserAction.SELECT_FOLDER)
        else:
            paths = self._files("Choose a new filename", Gtk.FileChooserAction.SAVE, export_name(theme, kind))
        if not paths:
            return
        target = Path(paths[0])
        if kind != "split" and not target.suffix:
            target = target.with_suffix(".json")
        try:
            files = self.library.export(target, theme.id if theme else None, kind)
        except (OSError, ValueError) as error:
            self.feedback.set_text(f"Could not export themes. {error}")
            return
        self.feedback.set_text("Exported " + " and ".join(file.name for file in files) + ".")
