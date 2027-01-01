# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""JAM Plezy Companion for Windows and Linux."""

from concurrent.futures import ThreadPoolExecutor
import copy
import os
from pathlib import Path
import sys
import time
import tkinter as tk
from tkinter import ttk

import workbench
from editor_core import DEBAND_FIELDS, DEBAND_HINT, EditorCore, deband_updates
from organizer_view import OrganizerView
from config_view import build_config_view
from subtitles import build_subtitles, set_dialogue_size
from shader_view import ShaderView
from appearance import Appearance, AppearanceNotifications
import theme_dialogs as messagebox
from theme_library import SYSTEM, partner
from theme_picker import ThemePicker, short_text
from module_settings import subtitle_description, subtitle_details
from show_library import ShowLibrary
from playback import COMPARISON_HOTKEY, LAUNCH_OPTIONS, PlaybackController
from switcher import FloatingSwitcher
from viewport import AutoScrollbar, Viewport
from presets import (
    FAVORITE_COUNT, Store,
    option_lines, text_key, update_options,
)
from desktop import (
    MOD_CONTROL, MOD_SHIFT, WINDOWS, active_dialog, bind_close, favorite_key,
    PresetHotkeys, close_handle, launch, plezy_pids, request_close, restore_window, single_instance,
    window_bounds,
)

APP_NAME = "JAM Plezy Companion"


class Editor(EditorCore, PlaybackController):
    def __init__(self, root, store, executable, *, fixture=False):
        self.fixture = fixture
        self.closing = False
        self.checks = {}
        self.close_job = None
        self.playback_checks = ThreadPoolExecutor(max_workers=1)
        self.root, self.store, self.executable = root, store, executable
        self.init_player()
        self.error = ""
        self.document = store.current
        self.switcher = None
        self.hotkeys = None
        self.unavailable_shortcuts = set()
        self.tick_job = None
        self.shortcut_job = None
        self.selecting = False
        self.row = None
        self.original_name = ""
        self.original_text = ""
        self.appearance = root.appearance = Appearance(root, store.appearance_choice, store.palette.themes)
        if store.appearance_choice.startswith("theme:") and self.appearance.theme_id is None:
            self.missing_theme()
        self.theme_picker = None
        self.appearance_job = None
        self.build()
        if not WINDOWS:
            from linux_desktop import configure_editing
            configure_editing(root)
        self.appearance_notifications = AppearanceNotifications(root, self.apply_appearance)
        self.show(self.active_index())
        self.tick_job = self.root.after_idle(self.startup)
        self.appearance_job = root.after(750, self.refresh_appearance)

    @property
    def colors(self):
        return self.appearance.colors

    def refresh_appearance(self):
        try:
            self.apply_appearance()
        finally:
            self.appearance_job = self.root.after(750, self.refresh_appearance)

    def paint_transition(self, colors):
        # Interpolate only the presentation. The selected palette, controls
        # and saved choice already refer to the destination.
        self.appearance.paint_widgets(colors, frame=True)
        self.appearance.configure_styles(colors)
        workbench.configure_styles(self.appearance, colors)

    def apply_appearance(self, *, selection_changed=False, animate=False):
        changed = self.appearance.refresh(animate=animate)
        if changed:
            self.appearance.configure_styles()
            workbench.configure_styles(self.appearance)
            self.appearance.refresh_windows(self.root)
            self.fit_controls()
            self.update_save_state()
            self.style_preset_rows()
            self.update_inspector(self.active_index())
            self.show_library.update_row_colors()
            if self.switcher:
                self.switcher.apply_opacity()
        if changed or selection_changed:
            self.update_mode_button()
            if self.theme_picker:
                self.theme_picker.refresh()
        if changed and animate:
            self.appearance.fade.play(self.paint_transition)

    def missing_theme(self):
        library = self.store.palette
        library.notice = "The selected color theme is unavailable. Using System Default."
        # Keep the preference if a temporarily unreadable file could explain the loss.
        if not (library.defaults.error or library.personal.error):
            try:
                self.store.set_theme(SYSTEM)
            except OSError:
                library.notice += " Could not save System Default."

    def refresh_palette(self):
        app = self.appearance
        previous = app.themes.get(app.theme_id)
        app.themes = self.store.palette.themes
        if previous:
            app.theme_id = next((key for key in app.themes if key.casefold() == previous.id.casefold()), None)
            if app.theme_id is None:
                self.missing_theme()
        self.apply_appearance(selection_changed=True, animate=previous != app.themes.get(app.theme_id))

    def open_themes(self):
        self.mode_hint.place_forget()
        self.store.palette.reload()
        self.refresh_palette()
        if self.theme_picker:
            manager = self.theme_picker.manager
            if manager:
                if manager.pending is not None:
                    manager.cancel_removal()
                manager.populate(self.store.palette.warning)
            self.theme_picker.window.lift()
            self.theme_picker.focus_current()
        else:
            self.theme_picker = ThemePicker(self)

    def select_theme(self, theme_id, *, manual=None):
        if not isinstance(theme_id, str) or theme_id not in self.appearance.themes:
            theme_id = None
        choice = "theme:" + theme_id if theme_id else SYSTEM
        if manual is not None:
            choice = "manual-dark" if manual else "manual-light"
        if choice != self.store.appearance_choice:
            try:
                self.store.set_theme(choice)
            except OSError as error:
                owner = self.theme_picker.window if self.theme_picker else self.root
                messagebox.showerror("Could not save theme", str(error), parent=owner)
                return
        self.store.palette.notice = None
        changed = (theme_id, manual) != (self.appearance.theme_id, self.appearance.dark_override)
        self.appearance.theme_id = theme_id
        self.appearance.dark_override = manual
        self.apply_appearance(selection_changed=True, animate=changed)

    def import_themes(self, paths):
        try:
            # An unavailable selection must never reactivate on a later import.
            if self.appearance.theme_id is None and self.store.appearance_choice.startswith("theme:"):
                self.store.set_theme(SYSTEM)
                self.store.palette.notice = None
            notice = self.store.palette.add(paths)
        except (ValueError, OSError) as error:
            return f"Could not add themes. {error}"
        self.refresh_palette()
        return notice

    def remove_theme(self, theme_id):
        active = self.appearance.theme_id == theme_id
        try:
            self.store.palette.remove(theme_id)
        except (ValueError, OSError) as error:
            return f"Could not remove theme. {error}"
        self.appearance.themes = self.store.palette.themes
        if active:
            self.appearance.theme_id = None
            self.appearance.dark_override = None
            try:
                self.store.set_theme(SYSTEM)
            except OSError:
                self.store.palette.notice = "Theme removed. Could not save System Default."
        self.apply_appearance(selection_changed=True, animate=active)
        return "Theme removed. System Default selected." if active else "Theme removed."

    def mode_partner(self):
        app = self.appearance
        return partner(app.themes, app.themes.get(app.theme_id))

    def update_mode_button(self):
        resources = self.appearance.resources
        other = self.mode_partner()
        target = "light mode" if resources.dark else "dark mode"
        if other:
            target = f"{short_text(other.name)} ({other.mode})"
        self.mode_button.configure(text=f"Switch to {target}")
        self.mode_hint.place_forget()

    def describe_mode(self, event):
        if event.type in (tk.EventType.Leave, tk.EventType.FocusOut):
            text = ""
        elif event.widget is self.theme_button:
            text = "Color themes"
        else:
            app = self.appearance
            state = "Dark" if app.resources.dark else "Light"
            source = "System Default" if app.dark_override is None else "Manual"
            if app.theme:
                source = short_text(app.theme.name)
            if app.resources.high_contrast:
                source = "High contrast"
            text = f"{state} ({source})\n" + self.mode_button["text"] + ". Right-click or Shift-click to restore System Default."
            if self.appearance.resources.high_contrast:
                text += " High contrast takes priority."
        if text:
            self.mode_hint.configure(text=text, wraplength=max(100, min(420, self.root.winfo_width() - 50)))
            button = event.widget
            x = button.winfo_rootx() - self.root.winfo_rootx() + button.winfo_width()
            y = button.winfo_rooty() - self.root.winfo_rooty() + button.winfo_height() + 4
            self.mode_hint.place(x=min(x, self.root.winfo_width()), y=y, anchor="ne")
            self.mode_hint.lift()
        else:
            self.mode_hint.place_forget()

    def toggle_mode(self):
        other = self.mode_partner()
        if other:
            self.select_theme(other.id)
        else:
            self.select_theme(None, manual=not self.appearance.resources.dark)

    def reset_mode(self, event):
        self.select_theme(None)
        return "break"

    def build(self):
        root = self.root
        root.title(APP_NAME)
        restore_window(root, self.store.local.get("window"), self.appearance.resources.scale)
        self.appearance.configure(root, bg=self.colors.bg)
        self.appearance.configure_styles()
        workbench.configure_styles(self.appearance)
        c = self.colors
        self.margin = 16
        self.expanded = False
        self.build_footer()
        self.viewport = Viewport(root, self.appearance)
        self.toolbar = workbench.Toolbar(self, LAUNCH_OPTIONS)
        self.content = content = self.appearance.make(tk.Frame, self.viewport.body, bg=c.bg)
        self.pages = {name: self.appearance.make(tk.Frame, content, bg=c.bg)
                      for name in ("Select Module", *workbench.MODULES)}
        home = self.pages["Select Module"]
        title = self.label(home, "Select Module", size=14, bold=True)
        self.titles = {"Select Module": title}
        workbench.icon(title, self.appearance, "home")
        title.pack(anchor="w", pady=(0, 12))
        self.appearance.make(tk.Frame, home, height=1, bg=c.rule).pack(fill="x", pady=(0, 14))
        content.pack(fill="both", expand=True)
        workbench.build_home(self, self.pages["Select Module"])
        self.build_configuration(self.pages["Conf Control"])

        def module_body(name):
            body = self.appearance.make(tk.Frame, self.pages[name], bg=c.bg)
            body.pack(fill="both", expand=True)
            return body

        build_subtitles(self, module_body("Subtitle Control"))
        self.organizer = OrganizerView(self, module_body("Screenshot Sorter"))
        self.shader_view = ShaderView(self, module_body("Auto Shaders"))
        self.show_library = ShowLibrary(module_body("Per-Show Settings"), self)
        self.open_page("Conf Control")
        root.bind("<Control-s>", lambda _: self.page == "Conf Control" and self.save())
        root.bind("<Control-Return>", lambda _: self.page == "Conf Control" and self.save(activate=True))
        self.config.bind("<Control-Return>", self.apply_shortcut)
        self.fit_controls()
        bind_close(root, self.close)

    def build_footer(self):
        app, c = self.appearance, self.colors
        footer = app.make(tk.Frame, self.root, bg=c.panel)
        footer.pack(side="bottom", fill="x")
        app.make(tk.Frame, footer, height=1, bg=c.rule).pack(fill="x")
        self.save_state = self.label(footer, "", bg=c.panel, color=c.muted, size=9)
        self.save_state.configure(width=1)
        self.save_state.pack(side="left", fill="x", expand=True, padx=12, pady=3)
        self.save_state.configure(compound="left")
        self.save_icon_key = None
        ttk.Button(footer, text="Shortcuts", style="Status.Pane.TButton", command=self.show_shortcuts).pack(
            side="right", padx=(8, 12))
        self.shortcuts_hint = self.label(footer, "Ctrl+S   Save     ·     Ctrl+Enter   Use preset", bg=c.panel,
                                         color=c.muted, size=9)
        workbench.icon(self.shortcuts_hint, app, "keyboard")

        footer.bind("<Configure>", self.fit_shortcuts)

    def fit_shortcuts(self, event=None):
        hint = self.shortcuts_hint
        minimum = hint.winfo_reqwidth() + self.appearance.typeface().measure("M") * 35
        if getattr(self, "page", None) == "Conf Control" and hint.master.winfo_width() > minimum:
            hint.pack(side="right", padx=8)
        else:
            hint.pack_forget()

    def show_shortcuts(self):
        workbench.show_options(self, shortcuts=True)

    def open_startup(self):
        workbench.show_options(self, shortcuts=False)

    def open_comparison_key(self):
        self.open_switcher()
        self.switcher.open_key_recorder()

    def build_configuration(self, page):
        app, c = self.appearance, self.colors
        page.columnconfigure(2, weight=1)
        page.rowconfigure(0, weight=1)
        self.library = app.make(tk.Frame, page, bg=c.panel, padx=12, pady=12)
        self.library.grid(row=0, column=0, sticky="nsew")
        self.library_border = app.make(tk.Frame, page, width=1, bg=c.rule)
        self.library_border.grid(row=0, column=1, sticky="ns")
        self.edit_pane = app.make(tk.Frame, page, bg=c.bg, padx=14, pady=12)
        self.edit_pane.grid(row=0, column=2, sticky="nsew")
        self.inspector = app.make(tk.Frame, page, bg=c.panel, padx=14, pady=12)
        self.divider = app.make(tk.Frame, page, bg=c.rule, width=1, height=1)
        self.build_library(self.library)
        self.build_source(self.edit_pane)
        self.build_inspector(self.inspector)
        self.stacked = None
        self.viewport.canvas.bind("<Configure>", self.arrange_panes, add="+")
        self.name.trace_add("write", self.update_save_state)
        for value in self.deband_values.values():
            value.trace_add("write", self.update_save_state)

    def build_source(self, parent):
        app, c = self.appearance, self.colors
        top = app.make(tk.Frame, parent, bg=c.bg)
        top.pack(fill="x", pady=(0, 10))
        top.columnconfigure(0, weight=1)
        name_bar = app.make(tk.Frame, top, bg=c.bg)
        name_bar.grid(row=0, column=0, sticky="ew")
        self.name = tk.StringVar(self.root)
        self.name_entry = app.make(tk.Entry, name_bar, textvariable=self.name, width=1, bg=c.input, fg=c.input_text,
                                   insertbackground=c.input_text, relief="flat", font=app.typeface(bold=True),
                                   highlightbackground=c.input_border)
        self.name_entry.pack(side="left", fill="x", expand=True, ipady=3)
        self.toolbar.tip(self.name_entry, "Preset name")
        self.favorite_button = ttk.Button(name_bar, text="Add favorite", style="Appearance.Flat.TButton",
                                          command=self.toggle_favorite)
        workbench.icon(self.favorite_button, app, "star")
        self.favorite_button.configure(compound="image")
        self.favorite_button.pack(side="left", padx=4)
        self.toolbar.tip(self.favorite_button)
        actions = app.make(tk.Frame, top, bg=c.bg)
        actions.grid(row=0, column=1, sticky="e")
        self.save_button = ttk.Button(actions, text="Save preset", style="Save.TButton", command=self.save)
        self.apply_button = ttk.Button(actions, text="Use preset", style="Use.Accent.TButton",
                                       command=lambda: self.save(activate=True))
        self.apply_button.pack(side="right")
        self.save_button.pack(side="right", padx=8)
        workbench.icon(self.save_button, app, "save")
        workbench.icon(self.apply_button, app, "play")

        def fit_actions(event):
            minimum = (actions.winfo_reqwidth() + self.favorite_button.winfo_reqwidth()
                       + app.typeface(bold=True).measure("Current configuration   "))
            compact = top.winfo_width() < minimum
            if compact != bool(int(actions.grid_info()["row"])):
                name_bar.grid_configure(columnspan=2 if compact else 1)
                actions.grid_configure(row=int(compact), column=0 if compact else 1, columnspan=2 if compact else 1,
                                       pady=(6 if compact else 0, 0))

        top.bind("<Configure>", fit_actions)
        actions.bind("<Configure>", fit_actions)
        self.files = files = app.make(tk.Frame, parent, bg=c.bg)
        files.pack(fill="both", expand=True)
        files.columnconfigure((0, 1), weight=1, uniform="sources")
        files.rowconfigure(0, weight=1)
        for column in range(2):
            group = app.make(tk.Frame, files, bg=c.panel, highlightbackground=c.input_border, highlightthickness=1)
            group.grid(row=0, column=column, sticky="nsew", padx=(10 if column else 0, 0))
            header = app.make(tk.Frame, group, bg=c.panel)
            header.pack(fill="x", padx=8, pady=2)
            label = self.label(header, "mpv.conf", bg=c.panel, bold=True)
            label.pack(side="left", fill="x", expand=True)
            workbench.icon(label, app, "monitor" if column else "file")
            app.make(tk.Frame, group, bg=c.rule, height=1).pack(fill="x")
            area = app.make(tk.Frame, group, bg=c.input)
            area.pack(fill="both", expand=True)
            text = build_config_view(self, area, readonly=bool(column))
            if column:
                self.reference = group
                self.reference_title = label
                label.configure(width=1)
                self.reference_text = text
                self.reference_key = None
                self.label(header, "Read only", bg=c.panel, color=c.muted, size=9).pack(side="right", pady=5)
                group.grid_remove()
                continue
            self.config = text
            text.bind("<<Modified>>", self.on_config_modified, add="+")
            self.expand_button = ttk.Button(header, text="Expand editor", style="Pane.TButton",
                                             command=self.toggle_editor)
            workbench.icon(self.expand_button, app, "focus")
            self.expand_button.configure(compound="image")
            self.expand_button.pack(side="right")
            self.toolbar.tip(self.expand_button)
            app.make(tk.Frame, group, bg=c.rule, height=1).pack(fill="x")
            hints = app.make(tk.Frame, group, bg=c.panel)
            hints.pack(fill="x", padx=10, pady=4)
            self.line_count = self.label(header, "", bg=c.panel, color=c.muted, size=9)
            self.line_count.pack(side="right", padx=6)
            self.scope = self.label(hints, "", bg=c.panel, color=c.muted, size=9)
            self.scope.configure(width=1, anchor="e")
            self.scope.pack(side="right", fill="x", expand=True)
            workbench.icon(self.scope, app, "Per-Show Settings")
            hint = self.code_hint = self.label(hints, "Use option=value and # for comments", bg=c.panel,
                                                color=c.muted, size=9)
            hint.configure(width=1, anchor="w", justify="left", wraplength=240)
            hint.pack(side="left", fill="x", expand=True)
            hint.bind("<Configure>", lambda ev: hint.configure(wraplength=max(1, ev.width)))

    def toggle_editor(self):
        if self.page != "Conf Control":
            self.open_page("Conf Control")
        self.expanded = not self.expanded
        self.expand_button.configure(text="Restore panes" if self.expanded else "Expand editor")
        self.arrange_panes()
        self.config.focus_set()

    def arrange_panes(self, event=None):
        page = self.pages["Conf Control"]
        width = self.viewport.canvas.winfo_width()
        face = self.appearance.typeface()
        unit = max(1, face.metrics("linespace") / 17)
        minimum = sum(w.winfo_reqwidth() for w in (self.library, self.inspector, self.edit_pane))
        compact = self.root.winfo_height() <= 740 * unit
        if compact != getattr(self, "short_layout", None):
            self.short_layout = compact
            for field in self.deband_fields:
                field.pack_configure(pady=2 if compact else 4)
            for rule in self.inspector_rules:
                rule.pack_configure(pady=7 if compact else 12)
            for text in (self.config, self.reference_text):
                text.configure(spacing1=1 if compact else 2, spacing3=0 if compact else 2)
        self.stacked = width < max(minimum + 4, 850 * unit)
        for col, ratio, limit in ((0, .217, 340), (4, .236, 330)):
            size = min(round(limit * unit), round(width * ratio))
            if col == 0:
                # Allow the standard configuration name, icon and active marker
                # to coexist at the smallest three-pane window size.
                size = max(size, face.measure("Current configuration") + face.measure("● Active")
                           + face.metrics("linespace") + 60)
            page.columnconfigure(col, minsize=0 if self.expanded or self.stacked else size)
        if self.expanded:
            for pane in (self.library, self.inspector, self.library_border, self.divider):
                pane.grid_remove()
        else:
            self.library.grid()
            self.library_border.grid(rowspan=3 if self.stacked else 1)
            self.edit_pane.grid_configure(rowspan=3 if self.stacked else 1)
            if self.stacked:
                self.divider.grid(row=1, column=0, sticky="ew")
                self.inspector.grid(row=2, column=0, sticky="nsew")
            else:
                self.divider.grid(row=0, column=3, sticky="ns")
                self.inspector.grid(row=0, column=4, sticky="nsew")
        if width >= 1600 * unit and not self.expanded:
            self.reference.grid()
            self.files.columnconfigure(1, weight=1, uniform="sources")
        else:
            self.reference.grid_remove()
            self.files.columnconfigure(1, weight=0, uniform="")

    def build_library(self, parent):
        app, c = self.appearance, self.colors
        bar = app.make(tk.Frame, parent, bg=c.panel)
        bar.pack(fill="x", pady=(0, 10))
        self.label(bar, "Presets", bg=c.panel, size=11, bold=True).pack(side="left", padx=(0, 10))
        new = ttk.Button(bar, text="New", style="Pane.TButton", command=self.add)
        workbench.icon(new, app, "plus")
        new.pack(side="right")
        self.filter = tk.StringVar(self.root)
        self.search = search = ttk.Entry(parent, textvariable=self.filter, width=8)
        search.pack(fill="x", pady=(0, 10))
        self.search_hint = self.label(search, "Search presets…", bg=c.input, color=c.placeholder)
        workbench.icon(self.search_hint, app, "search")
        self.search_hint.bind("<Button-1>", lambda _: search.focus_set())
        search.bind("<FocusIn>", lambda _: self.search_hint.place_forget())
        search.bind("<FocusOut>", lambda _: self.search_placeholder())
        search.bind("<Escape>", lambda _: self.filter.set(""))
        self.filter.trace_add("write", self.filter_presets)
        view = app.make(tk.Frame, parent, bg=c.panel, width=196, height=100)
        view.grid_propagate(False)
        view.pack(fill="both", expand=True)
        view.columnconfigure(0, weight=1)
        view.rowconfigure(0, weight=1)
        tree = self.preset_tree = ttk.Treeview(view, columns=("name", "star", "active"), show="", height=3,
                                              style="Presets.Treeview", selectmode="browse")
        tree.column("#0", width=20, minwidth=0, stretch=False)
        tree.column("name", width=96, minwidth=84)
        tree.bind("<Configure>", self.fit_preset_icons)
        tree.column("star", width=20, anchor="center", stretch=False)
        tree.column("active", width=56, anchor="center", stretch=False)
        tree.grid(row=0, column=0, sticky="nsew")
        vertical = AutoScrollbar(view, command=tree.yview)
        horizontal = AutoScrollbar(view, orient="horizontal", command=tree.xview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.no_matches = self.label(view, "No matching presets", bg=c.panel, color=c.muted)
        tree.bind("<<TreeviewSelect>>", self.on_select)
        tree.bind("<Button-1>", self.skip_heading)
        tree.bind("<Up>", lambda _: self.step_preset(-1))
        tree.bind("<Down>", lambda _: self.step_preset(1))
        tree.bind("<Double-Button-1>", self.double_click)
        tree.bind("<Return>", self.use_selected)
        self.label(parent, "Double-click a preset to use it.", bg=c.panel, color=c.muted, size=9).pack(
            anchor="w", pady=(8, 10))
        app.make(tk.Frame, parent, bg=c.rule, height=1).pack(fill="x", pady=(0, 8))
        actions = app.make(tk.Frame, parent, bg=c.panel)
        actions.pack(fill="x")
        duplicate = ttk.Button(actions, text="Duplicate", style="Pane.TButton", command=self.duplicate)
        duplicate.pack(side="left")
        self.delete_button = ttk.Button(actions, text="Delete", style="Pane.TButton", command=self.delete)
        workbench.icon(duplicate, app, "copy")
        workbench.icon(self.delete_button, app, "delete")
        self.delete_button.configure(compound="image")
        self.delete_button.pack(side="right")
        self.toolbar.tip(self.delete_button)

    def search_placeholder(self):
        if not self.filter.get() and self.root.focus_get() is not self.search:
            self.search_hint.place(x=6, rely=.5, anchor="w")
        else:
            self.search_hint.place_forget()

    def skip_heading(self, event):
        item = self.preset_tree.identify_row(event.y)
        if item and self.preset_tree.tag_has("heading", item):
            return "break"

    def step_preset(self, direction):
        tree = self.preset_tree
        item = tree.focus()
        if not item:
            return
        step = tree.next if direction > 0 else tree.prev
        target = step(item)
        while target and tree.tag_has("heading", target):
            target = step(target)
        if target:
            tree.focus(target)
            tree.selection_set(target)
            tree.see(target)
        return "break"

    def filter_presets(self, *_):
        # Filtering must not reset the draft, global shortcuts or comparison choices.
        self.draw_rows(self.active_index(), set(self.favorite_rows.values()))

    def build_inspector(self, parent):
        app, c = self.appearance, self.colors
        self.label(parent, "Playback settings", bg=c.panel, size=11, bold=True).pack(
            anchor="w", pady=(4, 14))
        self.label(parent, "Default Preset", bg=c.panel).pack(anchor="w", pady=(0, 5))
        self.default_picker = ttk.Combobox(parent, state="readonly", width=12, font=app.typeface())
        self.default_picker.pack(fill="x")
        self.default_picker.bind("<<ComboboxSelected>>", self.change_default_preset)
        self.preset_override = tk.BooleanVar(self.root, value=self.store.preset_override)
        override = self.preset_override_checkbox(parent)
        override.configure(style="Switch.Panel.TCheckbutton")
        workbench.check_indicator(override, app)
        override.pack(anchor="w", pady=(10, 6))
        self.override_note = self.label(parent, "", bg=c.panel, color=c.muted, size=9)
        self.override_note.pack(anchor="w")
        self.inspector_rules = [app.make(tk.Frame, parent, bg=c.rule, height=1) for _ in range(2)]
        self.inspector_rules[0].pack(fill="x", pady=12)
        self.build_deband(parent)
        self.inspector_rules[1].pack(fill="x", pady=12)
        head = app.make(tk.Frame, parent, bg=c.panel)
        head.pack(fill="x", pady=(0, 6))
        self.label(head, "A/B Toggle", bg=c.panel, size=11, bold=True).pack(side="left")
        key = ttk.Button(head, text="Set comparison key", style="Pane.TButton", command=self.open_comparison_key)
        workbench.icon(key, app, "keyboard")
        key.configure(compound="image")
        key.pack(side="right")
        self.toolbar.tip(key)
        self.pair_inputs = {}
        self.pair_labels = {}
        for side in ("A", "B"):
            line = app.make(tk.Frame, parent, bg=c.panel)
            line.pack(fill="x", pady=(0, 7))
            label = self.pair_labels[side] = self.label(line, side, bg=c.panel, bold=True)
            label.pack(side="left", padx=(3, 10))
            combo = self.pair_inputs[side] = ttk.Combobox(line, state="readonly", width=12, font=app.typeface())
            combo.pack(side="left", expand=True, fill="x")
            combo.bind("<<ComboboxSelected>>", lambda _, s=side, p=combo: self.set_comparison_preset(s, p.current() - 1))
        self.compare_button = ttk.Button(parent, style="Save.TButton", command=self.toggle_comparison)
        self.compare_button.pack(fill="x")
        workbench.icon(self.compare_button, app, "compare")
        self.toolbar.tip(self.compare_button, lambda: self.comparison_shortcut.label if self.comparison_shortcut
                         else "Choose two different saved presets for A and B.")

    def apply_shortcut(self, _event):
        self.save(activate=True)
        return "break"

    def fit_controls(self):
        face = self.appearance.typeface()
        self.preset_tree.master.configure(width=max(175, face.measure("Current configuration") + 45),
                                          height=3 * (face.metrics("linespace") + 15) + 8)
        self.arrange_panes()
        self.update_icon()

    def update_icon(self):
        # A play symbol and two adjustment tracks using the current action colors.
        icon = tk.PhotoImage(master=self.root, width=32, height=32)
        icon.put(self.colors.button, to=(1, 1, 31, 31))
        for y in range(6, 25):
            icon.put(self.colors.button_text, to=(6, y, 17 - abs(y - 15), y + 1))
        for x, y in ((20, 11), (25, 20)):
            icon.put(self.colors.button_text, to=(x, 7, x + 1, 25))
            icon.put(self.colors.button_text, to=(x - 1, y, x + 2, y + 3))
        self.root.iconphoto(True, icon)
        self.icon = icon
        self.brand_image = icon.subsample(2, 2) if self.appearance.typeface().metrics("linespace") < 24 else icon
        self.toolbar.brand.configure(image=self.brand_image)

    def refresh_subtitles(self):
        context = self.subtitle_scope()
        scope, source, saved = context
        global_mode = scope == "Global"
        self.global_override.set(global_mode)
        if self.subtitle_context != context:
            self.subtitle_context = context
            position = saved["position"] if saved else "bottom"
            self.subtitle_position.set({"center": "Middle", "top": "Top", "bottom": "Bottom"}[position])
            set_dialogue_size(self.subtitle_size, saved["size"] if saved else 100, bool(scope))
            action = {"Global": "Apply globally", "This show": "Apply to this show",
                      "This playback": "Apply for now"}.get(scope, "Apply to this video")
            self.subtitle_save.configure(text=action, state="normal" if scope else "disabled")
            self.subtitle_reset.configure(state="normal" if saved and not global_mode else "disabled")
            self.subtitle_position.configure(state="readonly" if scope else "disabled")
        message, self.subtitle_summary, hint = subtitle_details(self, context)
        self.subtitle_status.configure(text=message)
        self.subtitle_saved.configure(text="Saved setting   ·   " + self.subtitle_summary if scope else "")
        self.subtitle_hint.configure(text=hint)

    def subtitle_controls(self):
        positions = {"Middle": "center", "Bottom": "bottom", "Top": "top"}
        return {"position": positions[self.subtitle_position.get()], "size": int(self.subtitle_size.get())}

    def preset_override_checkbox(self, parent, label="Global Override"):
        return ttk.Checkbutton(parent, text=label, variable=self.preset_override,
                               style="App.TCheckbutton", command=lambda: self.toggle_preset_override(parent))

    def toggle_preset_override(self, parent=None):
        try:
            self.store.configure_switcher(preset_override=self.preset_override.get())
        except OSError as error:
            self.preset_override.set(self.store.preset_override)
            owner = self.root if WINDOWS or parent is None else parent.winfo_toplevel()
            messagebox.showerror("Could not save preset override", str(error), parent=owner)
            return
        self.cancel_choice()
        # Reevaluate the current show on the next fresh playback observation.
        self.preset_context = None
        self.live_query = None
        self.poll_live()

    def global_override_checkbox(self, parent, label="Global Override"):
        return ttk.Checkbutton(parent, text=label, variable=self.global_override,
                               style="App.TCheckbutton", command=lambda: self.toggle_global_subtitles(parent))

    def toggle_global_subtitles(self, parent=None):
        settings = self.store.global_subtitles.get("settings") or self.subtitle_controls()
        try:
            self.store.configure_global_subtitles(self.global_override.get(), settings)
        except OSError as error:
            owner = self.root if WINDOWS or parent is None else parent.winfo_toplevel()
            messagebox.showerror("Could not save global override", str(error), parent=owner)
        self.refresh_subtitles()
        self.poll_live()

    def cancel_check(self, job):
        self.root.after_cancel(job)

    def check_playback(self, kind, check, complete):
        # A pipe read can stall for over a second. Deliver the result on Tk's thread.
        if kind in self.checks:
            return
        pids = frozenset(self.pids)
        task = self.playback_checks.submit(check, pids)

        def finish():
            if not task.done():
                self.checks[kind] = task, self.root.after(35, finish)
                return
            self.checks.pop(kind, None)
            try:
                complete(task.result() if pids == self.pids else None)
            except (OSError, ValueError) as error:
                self.error = str(error)
                self.update_status()

        self.checks[kind] = task, self.root.after(35, finish)

    def subtitle_save_error(self, error):
        messagebox.showerror("Could not save subtitles", str(error), parent=self.root)

    def build_deband(self, parent):
        app, c = self.appearance, self.colors
        self.deband_enabled = tk.BooleanVar(self.root)
        head = app.make(tk.Frame, parent, bg=c.panel)
        head.pack(fill="x", pady=(0, 6))
        self.label(head, "Deband", bg=c.panel, size=11, bold=True).pack(side="left")
        toggle = ttk.Checkbutton(head, text="Deband", variable=self.deband_enabled,
                                 style="Switch.Panel.TCheckbutton", command=self.toggle_deband)
        workbench.check_indicator(toggle, app, image_only=True)
        toggle.pack(side="right")
        self.deband_values = {}
        self.deband_options = {}
        self.deband_fields = []
        for key, (label, low, high) in DEBAND_FIELDS.items():
            field = app.make(tk.Frame, parent, bg=c.panel)
            self.deband_fields.append(field)
            field.pack(fill="x", pady=4)
            self.label(field, label, bg=c.panel).pack(side="left")
            value = self.deband_values[key] = tk.StringVar(self.root)
            entry = app.make(tk.Entry, field, textvariable=value, width=7, bg=c.input, fg=c.input_text,
                             insertbackground=c.input_text, relief="flat", justify="right",
                             font=app.typeface(10, fixed=True), highlightbackground=c.input_border)
            entry.pack(side="right", ipady=3)
            self.label(field, f"{low}–{high}", bg=c.panel, color=c.muted, size=9).pack(side="right", padx=8)
            entry.bind("<FocusOut>", self.commit_deband_fields, add="+")
            entry.bind("<Return>", self.commit_deband_fields)
        self.deband_hint = self.label(parent, DEBAND_HINT, bg=c.panel, color=c.muted, size=9)
        self.deband_hint.configure(wraplength=210, justify="left")
        self.deband_hint.pack(anchor="w", pady=(6, 0))

    def label(self, parent, text, bg=None, color=None, size=10, bold=False):
        return self.appearance.make(tk.Label, parent, text=text, bg=bg or self.colors.bg, fg=color or (self.colors.caption if bg is self.colors.panel else self.colors.text),
                        font=self.appearance.typeface(size, bold), anchor="w")

    def update_save_state(self, *_):
        if self.row is None:
            return
        if self.dirty():
            state = "Unsaved edits"
        elif self.store.pending:
            state = "Saved locally · Syncs when Plezy closes"
        else:
            state = "All changes saved"
        saved = state == "All changes saved"
        if self.save_icon_key != (state, self.colors):
            self.save_icon_key = state, self.colors
            size = max(15, self.appearance.typeface().metrics("linespace") - 1)
            self.save_icon = workbench.symbol(self.save_state, "ok" if saved else "save", size,
                                              self.colors.panel_success if saved else self.colors.panel_warn,
                                              self.colors.panel, 6)
            self.save_state.configure(text=state, image=self.save_icon)
        count = self.config.index("end-1c").split(".")[0]
        self.line_count.configure(text=count + (" line" if count == "1" else " lines"))

    def update_scope(self):
        override = self.store.preset_override
        self.override_note.configure(text="One preset for all videos." if override else "Each show can use its own preset.")
        show = self.playing_show[1] if self.playing_show and self.pids and self.player.enabled(self.document["active"]) else ""
        self.scope.configure(text="Global Override" if override else show or "Current selection")

    def update_inspector(self, active):
        self.update_scope()
        presets = self.document["presets"]
        names = tuple(item["name"] for item in presets)
        if names != getattr(self, "pair_names", None):
            self.pair_names = names
            labels = ["Choose a preset"]
            for name in names:
                label, suffix = name, 2
                while label in labels:
                    label = f"{name} ({suffix})"
                    suffix += 1
                labels.append(label)
            for combo in self.pair_inputs.values():
                combo.configure(values=labels)
        for side, combo in self.pair_inputs.items():
            index = self.comparison_rows.get(side, -1)
            if combo.current() != index + 1:
                combo.current(index + 1)
            color = self.colors.panel_success if active == index else self.colors.panel_text
            self.appearance.configure(self.pair_labels[side], fg=color)
        target = self.comparison_target(active)
        self.compare_button.configure(text=f"Switch to {target}" if target else "Switch A/B",
                                      state="normal" if target else "disabled")
        active_name = self.active_name(active)
        if self.reference_key != (active_name, self.document["active"]):
            self.reference_key = active_name, self.document["active"]
            self.reference_title.configure(text="Active · " + active_name)
            self.reference_text.configure(state="normal")
            self.reference_text.delete("1.0", "end")
            self.reference_text.insert("1.0", self.player.strip(self.document["active"]))
            self.reference_text.edit_modified(False)
            self.reference_text.configure(state="disabled")

    def fit_preset_icons(self, event=None):
        tree = self.preset_tree
        if not hasattr(self, "preset_width"):
            return
        show_icon = tree.winfo_width() >= self.preset_width + self.preset_icon_size + 8
        if self.show_preset_icons != show_icon:
            self.show_preset_icons = show_icon
            tree.configure(show="tree" if show_icon else "",
                           displaycolumns=("name", "active") if show_icon else ("name", "star", "active"))
            # Reclaim the leading column immediately on Tk builds that retain its old width.
            available = tree.winfo_width() - 4
            markers = tree.column("active", "width") + tree.column("#0" if show_icon else "star", "width")
            tree.column("name", width=max(tree.column("name", "minwidth"), available - markers))

    def style_preset_rows(self):
        tree, colors = self.preset_tree, self.colors
        for tag, index in (("even", 0), ("odd", 1)):
            tree.tag_configure(tag, background=colors.row_background(index), foreground=colors.panel_text)
        tree.tag_configure("playing", foreground=colors.panel_success)
        tree.tag_configure("heading", foreground=colors.panel_muted, background=colors.panel,
                           font=self.appearance.typeface(9, bold=True))
        font = self.appearance.typeface()
        width = max((font.measure(tree.set(item, "name")) for item in tree.get_children()), default=0)
        tree.column("name", width=width + 8, minwidth=width + 8)
        tree.column("star", width=font.measure("★") + 8)
        tree.column("active", width=font.measure("● Active") + 8)
        self.preset_width = width + 12 + tree.column("active", "width")
        self.preset_icon_size = size = max(14, font.metrics("linespace") - 2)
        tree.column("#0", width=size + 5)
        self.show_preset_icons = None
        self.fit_preset_icons()
        if getattr(self, "preset_palette", None) != (colors, size):
            self.preset_palette = colors, size
            self.preset_icons = {}
            for name, icon in (("config", "monitor"), ("file", "file"), ("favorite", "star")):
                ink = colors.favorite if name == "favorite" else colors.panel_muted
                image = self.preset_icons[name] = workbench.symbol(tree, icon, size, ink, colors.panel)
                # Let alternate row backgrounds show through.
                for y, pixels in enumerate(workbench.line_mask(icon, size)):
                    for x, coverage in enumerate(pixels):
                        if not coverage:
                            image.transparency_set(x, y, True)
                tree.tag_configure(name, image=image)
                selected = "selected_" + name
                self.preset_icons[selected] = workbench.symbol(
                    tree, icon, size, colors.highlight_text, colors.highlight)
                tree.tag_configure(selected, image=self.preset_icons[selected])

    def draw_list(self):
        active = self.active_index()
        presets = self.document["presets"]
        choices = ["No default", *(preset["name"] for preset in presets)]
        self.default_picker.configure(values=choices)
        default = self.store.default_row(presets)
        self.default_picker.current(0 if default is None else default + 1)
        self.favorite_rows = self.store.favorite_rows(presets)
        self.comparison_rows = self.store.comparison_rows(presets)
        favorites = set(self.favorite_rows.values())
        self.draw_rows(active, favorites)
        self.favorite_button.state(["selected" if self.row in favorites else "!selected"])
        self.update_save_state()
        self.update_inspector(active)
        full = len(favorites) == FAVORITE_COUNT and self.row not in favorites
        favorite_text = "Remove favorite" if self.row in favorites else "Favorites full" if full else "Add favorite"
        self.favorite_button.configure(text=favorite_text,
                                       state="normal" if isinstance(self.row, int) and not full else "disabled")
        self.sync_shortcuts()

    def draw_rows(self, active, favorites):
        tree = self.preset_tree
        tree.delete(*tree.get_children())
        presets = self.document["presets"]
        # Group by shortcut slot without reordering the player's preset array.
        others = [i for i in range(len(presets)) if i not in favorites]
        rows = ["current", *self.favorite_rows.values(), *others]
        if self.row == "new":
            rows.append("new")
        query = self.filter.get().strip().casefold()
        previous_group = None
        for index, row in enumerate(rows):
            name = (presets[row]["name"] if isinstance(row, int)
                    else "Current configuration" if row == "current" else "New preset")
            if query not in name.casefold():
                continue
            if favorites and not query and row != "current":
                group = "Favorites" if row in favorites else "Other presets"
                if group != previous_group:
                    tree.insert("", "end", iid=group, values=(group.upper(),), tags=("heading",))
                    previous_group = group
            marker = "● Active" if row == active else ""
            icon = "config" if row == "current" else "favorite" if row in favorites else "file"
            if row == self.row:
                icon = "selected_" + icon
            tags = [icon, "odd" if index % 2 else "even"]
            if row == active:
                tags.insert(0, "playing")
            tree.insert("", "end", iid=str(row), values=(name, "★" if row in favorites else "", marker), tags=tags)
            if row == self.row:
                tree.selection_set(str(row))
                tree.focus(str(row))
                tree.see(str(row))
        self.style_preset_rows()
        self.search_placeholder()
        if tree.get_children():
            self.no_matches.place_forget()
        else:
            self.no_matches.place(relx=.5, y=10, anchor="n")

    def change_default_preset(self, _event):
        index = self.default_picker.current()
        try:
            self.store.set_default_preset(self.document["presets"][index - 1] if index > 0 else None)
            self.preset_context = None
            self.poll_live()
        except OSError as error:
            self.draw_list()
            messagebox.showerror("Could not save default preset", str(error), parent=self.root)

    def open_switcher(self):
        if self.switcher is None:
            self.switcher = FloatingSwitcher(self)
        self.update_status()
        self.switcher.window.deiconify()
        self.switcher.window.lift()

    def open_page(self, name):
        self.mode_hint.place_forget()
        for key, frame in self.pages.items():
            if key == name:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
            if key in self.tab_marks:
                self.navigation[key].state(["selected" if key == name else "!selected"])
                self.navigation[key].configure(style="Current.Tab.Flat.TButton" if key == name else "Tab.Flat.TButton")
                edge = self.colors.navigation_edge if key == name else self.colors.navigation
                self.appearance.configure(self.tab_marks[key], bg=edge)
        pad = self.margin if name == "Select Module" else 0
        self.content.pack_configure(padx=pad, pady=pad)
        self.page = name
        self.fit_shortcuts()
        if name == "Auto Shaders":
            self.update_status()
        self.viewport.home()
        if name == "Per-Show Settings":
            self.show_library.open()
        focus = self.root.focus_get()
        if focus and not focus.winfo_ismapped():
            self.navigation[name].focus_set()

    def show_editor(self):
        self.open_page("Conf Control")
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def toggle_favorite(self):
        if not isinstance(self.row, int):
            return
        existing = next((slot for slot, row in self.favorite_rows.items() if row == self.row), None)
        slot = existing or next((i for i in range(1, FAVORITE_COUNT + 1) if i not in self.favorite_rows), None)
        if slot is None:
            return
        try:
            preset = None if existing else self.document["presets"][self.row]
            self.store.set_favorite(slot, preset)
            self.draw_list()
            self.update_status()
        except OSError as error:
            messagebox.showerror("Could not save favorite", str(error), parent=self.root)

    def set_shortcuts(self, enabled):
        try:
            self.store.configure_switcher(shortcuts=enabled)
            self.sync_shortcuts()
        except OSError as error:
            messagebox.showerror("Could not save shortcut preference", str(error), parent=self.switcher.window)
        self.update_status()

    def set_comparison_preset(self, side, row):
        try:
            presets = self.document["presets"]
            self.store.set_comparison_preset(side, presets[row] if 0 <= row < len(presets) else None)
            self.comparison_rows = self.store.comparison_rows(presets)
            self.sync_shortcuts()
        except OSError as error:
            messagebox.showerror("Could not save comparison preset", str(error), parent=self.root)
        self.update_inspector(self.active_index())
        self.update_status()

    def set_comparison_key(self, key):
        try:
            self.store.configure_switcher(comparison_key=key.saved() if key else None)
        except OSError as error:
            messagebox.showerror("Could not save comparison key", str(error), parent=self.switcher.window)
        self.sync_shortcuts()
        self.update_status()

    def sync_shortcuts(self):
        requested = {}
        if (not self.fixture and self.shortcut_video_active and self.pids
                and (self.switcher is None or self.switcher.key_recorder is None)):
            if self.store.shortcuts_enabled:
                requested.update({slot: (MOD_CONTROL | MOD_SHIFT, favorite_key(slot)) for slot in self.favorite_rows})
            key = self.comparison_shortcut
            if key and self.comparison_target(None):
                requested[COMPARISON_HOTKEY] = (key.modifiers, key.key)
        try:
            if requested and self.hotkeys is None:
                self.hotkeys = PresetHotkeys(self.root.winfo_id() if WINDOWS else self.root)
            self.unavailable_shortcuts = self.hotkeys.update(requested) if self.hotkeys else set()
        except OSError:
            self.unavailable_shortcuts = set(requested)
        if self.hotkeys and self.hotkeys.registered:
            if self.shortcut_job is None:
                self.shortcut_job = self.root.after(50, self.poll_shortcuts)
        elif self.shortcut_job is not None:
            self.root.after_cancel(self.shortcut_job)
            self.shortcut_job = None

    def poll_shortcuts(self):
        self.shortcut_job = self.root.after(50, self.poll_shortcuts)
        if "shortcut" in self.checks:
            return
        events = self.hotkeys.take_events()
        if not events:
            return
        try:
            self.pids = self.find_plezy()
        except OSError:
            self.pids = set()
        registered = self.hotkeys.requested.copy()
        self.check_playback("shortcut", self.player.confirm_video,
                            lambda active: self.apply_shortcuts(active, events, registered))

    def apply_shortcuts(self, active, events, registered):
        if not active or not self.pids:
            self.shortcut_video_active = False
            self.sync_shortcuts()
            return
        for slot in events:
            if slot not in self.hotkeys.registered or registered.get(slot) != self.hotkeys.requested.get(slot):
                continue
            if slot == COMPARISON_HOTKEY:
                self.toggle_comparison()
            else:
                self.use_favorite(slot)

    def use_saved_preset(self, row, *, automatic=False):
        try:
            after = copy.deepcopy(self.document)
            name = self.select_preset(after, row)
            refresh_current = self.row == "current" and not self.dirty()
            self.commit(after, name, remember_row=None if automatic else row)
            if refresh_current:
                self.show("current")
            else:
                self.draw_list()
            if not automatic:
                self.poll_live()
        except (OSError, ValueError) as error:
            self.error = str(error)
        self.update_status()

    def show(self, row, name="", text=""):
        if row == "new" and self.filter.get():
            self.filter.set("")
        self.row = row
        if isinstance(row, int):
            preset = self.document["presets"][row]
            name, text = preset["name"], preset["text"]
        elif row == "current":
            name, text = "Current configuration", self.player.strip(self.document["active"])
        self.original_name, self.original_text = name, text
        self.name_entry.configure(state="disabled" if row == "current" else "normal")
        self.name.set(name)
        self.config.delete("1.0", "end")
        self.config.insert("1.0", text_key(text))
        self.config.edit_reset()
        self.config.edit_modified(False)
        self.config.mark_set("insert", "1.0")
        self.config.see("1.0")
        self.sync_deband(reset=True)
        self.delete_button.configure(state="normal" if isinstance(row, int) else "disabled")
        self.save_button.configure(text="Save changes" if row == "current" else "Save preset")
        self.apply_button.configure(text="Apply configuration" if row == "current" else "Use preset")
        self.draw_list()

    def text(self):
        text = self.config.get("1.0", "end-1c")
        return self.original_text if text == text_key(self.original_text) else text

    def on_config_modified(self, _event):
        if self.config.edit_modified():
            self.config.edit_modified(False)
            self.sync_deband()

    def sync_deband(self, reset=False):
        options = option_lines(self.config.get("1.0", "end-1c"))
        self.deband_enabled.set(options.get("deband") in ("yes", ""))
        for key, field in self.deband_values.items():
            if reset or self.deband_options.get(key) != options.get(key):
                field.set(options.get(key, ""))
        self.deband_options = options
        self.update_save_state()
        if not self.deband_edits():
            self.appearance.configure(self.deband_hint, text=DEBAND_HINT, fg=self.colors.muted)

    def deband_edits(self):
        return {key: value for key, field in self.deband_values.items()
                if (value := field.get()) != self.deband_options.get(key, "")}

    def toggle_deband(self):
        self.edit_config_options({"deband": "yes" if self.deband_enabled.get() else "no"})

    def commit_deband_fields(self, _event=None):
        self.sync_deband()
        try:
            updates = deband_updates(self.deband_edits())
        except ValueError as error:
            self.appearance.configure(self.deband_hint, text=str(error), fg=self.colors.warn)
            return False
        if updates:
            for key, value in updates.items():
                self.deband_values[key].set(value or "")
            self.edit_config_options(updates)
        return True

    def edit_config_options(self, updates):
        text = self.config.get("1.0", "end-1c")
        edited = update_options(text, updates)
        if edited != text:
            cursor = self.config.index("insert")
            left, top = self.config.xview()[0], self.config.yview()[0]
            self.config.edit_separator()
            self.config.replace("1.0", "end-1c", edited)
            self.config.edit_separator()
            self.config.edit_modified(False)
            self.config.mark_set("insert", cursor)
            self.config.xview_moveto(left)
            self.config.yview_moveto(top)
        self.sync_deband()

    def dirty(self):
        return (self.name.get() != self.original_name or self.text() != self.original_text
                or bool(self.deband_edits())
                or (self.row == "new" and bool(self.original_name or self.original_text)))

    def leave_draft(self):
        if not self.dirty():
            return True
        answer = messagebox.askyesnocancel("Unsaved edits", "Save the edits to this configuration?",
                                           parent=self.root, editing=self.name.get().strip() or "Current configuration")
        if answer is True:
            return self.save() is True
        return answer is False

    def on_select(self, _):
        selected = self.preset_tree.selection()
        if self.selecting or not selected or selected[0] == str(self.row):
            return
        key = selected[0]
        if self.preset_tree.tag_has("heading", key):
            self.draw_rows(self.active_index(), set(self.favorite_rows.values()))
            return
        # Rebuilding the tree queues selection events. A modal prompt can
        # deliver them before the original selection has finished saving.
        self.selecting = True
        try:
            if self.leave_draft():
                self.show(int(key) if key.isdecimal() else key)
            else:
                self.draw_list()
        finally:
            self.selecting = False

    def double_click(self, event):
        if self.preset_tree.identify_row(event.y) == str(self.row):
            self.use_selected()
        return "break"

    def use_selected(self, _event=None):
        if isinstance(self.row, int) and self.preset_tree.selection() == (str(self.row),):
            self.save(activate=True)
        return "break"

    def add(self):
        if self.leave_draft():
            self.show("new")
            self.name_entry.focus_set()

    def duplicate(self):
        if not self.commit_deband_fields():
            return
        name = self.name.get().strip() or "Preset"
        text = self.text()
        if self.leave_draft():
            names = {preset["name"] for preset in self.document["presets"]}
            candidate = name + " copy"
            number = 2
            while candidate in names:
                candidate = f"{name} copy {number}"
                number += 1
            self.show("new", candidate, text)
            self.name_entry.focus_set()
            self.name_entry.selection_range(0, "end")

    def save(self, activate=False):
        if not self.commit_deband_fields():
            return False
        try:
            row = self.save_draft(self.name.get(), self.text(), activate)
            self.show(row)
            self.poll_live()
            self.update_status()
            return True
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save", str(error), parent=self.root)
            return False

    def delete(self):
        if not isinstance(self.row, int):
            return
        row = self.row
        snapshot = copy.deepcopy(self.document)
        name = snapshot["presets"][row]["name"]
        active = row == self.active_index()
        message = f"Delete “{name}”?"
        if self.dirty():
            message += "\n\nThis will discard unsaved edits to the preset."
        if active:
            message += "\n\nIts settings will stay selected as the current configuration."
        if not messagebox.askyesno("Delete preset", message, parent=self.root):
            return
        if self.row != row or self.document != snapshot or (row == self.active_index()) != active:
            messagebox.showinfo("Preset changed", "Review the current selection and try again.", parent=self.root)
            return
        after = snapshot
        del after["presets"][row]
        try:
            self.commit(after, "" if active else self.store.selected_name)
            self.show(self.active_index())
            self.update_status()
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not delete", str(error), parent=self.root)

    def toggle_live(self):
        after = copy.deepcopy(self.document)
        enabled = self.player.enabled(after["active"])
        try:
            after["active"] = self.player.decorate(after["active"], not enabled)
            self.commit(after, self.store.selected_name)
            self.draw_list()
            self.poll_live()
            self.update_status()
        except (OSError, ValueError) as error:
            self.live_enabled.set(enabled)
            messagebox.showerror("Could not change Live playback", str(error), parent=self.root)

    def reload(self):
        if not self.leave_draft():
            return
        pending = self.store.pending
        if pending and not messagebox.askyesno(
            "Discard queued changes", "Discard the changes queued by this editor and reload Plezy’s saved settings?",
            parent=self.root,
        ):
            return
        try:
            if self.store.pending != pending:
                raise ValueError("The queued edits changed. Review them before reloading.")
            if self.store.pending:
                self.store.discard()
            else:
                self.store.reload()
            self.error = ""
            self.cancel_choice()
            self.document = self.store.current
            self.show(self.active_index())
            self.poll_live()
            self.update_status()
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not reload", str(error), parent=self.root)

    def save_launch_option(self, option):
        value = self.launch_vars[option]
        try:
            self.store.configure_launch(option, value.get())
            if option == "start_screenshot_watching":
                self.organizer.update_startup_hint()
        except OSError as error:
            value.set(self.store.launch_options.get(option, False))
            messagebox.showerror("Could not save launch option", str(error), parent=self.root)

    def startup(self):
        if not self.fixture and self.store.launch_options.get("auto_launch"):
            self.open_plezy(automatic=True)
        self.tick()

    def apply_launch_options(self):
        # Playback polling continues inside Tk's modal event loop. Wait to
        # change windows until the user has answered the current dialog.
        self.launch_windows_pending = bool(active_dialog(self.root))
        if self.launch_windows_pending:
            return
        options = self.store.launch_options
        if options.get("open_switcher"):
            self.open_switcher()
        if options.get("minimize_editor") and self.root.state() != "iconic":
            self.root.iconify()

    def open_plezy(self, parent=None, *, automatic=False):
        if self.fixture:
            return
        parent = parent if parent is not None else self.root
        try:
            self.pids = self.find_plezy()
            if self.restart_deadline is not None or (automatic and self.pids):
                return
            if not self.executable.is_file():
                raise OSError("Plezy.exe could not be found in its default installation folder." if WINDOWS
                              else "Install Plezy or set JAM_PLEZY_EXECUTABLE to its launcher. See the manual.")
            if self.pids:
                targets = frozenset(self.pids)
                question = ("Restart Plezy now? Any current playback will close." if WINDOWS else
                            "Restart Plezy? After choosing Yes, close Plezy yourself within one minute. "
                            "Companion will save queued changes and reopen Plezy.")
                if messagebox.askyesno("Restart Plezy", question, parent=parent):
                    if targets != self.find_plezy() or self.restart_deadline is not None:
                        raise OSError("The player changed. Check playback and try again.")
                    request_close(targets)
                    self.restart_deadline = time.monotonic() + (12 if WINDOWS else 60)
                return
            self.flush()
            if self.store.pending:
                raise OSError(self.error or "Queued changes could not be saved.")
            self.pids = {launch(self.executable)}
        except OSError as error:
            action = "restart" if self.pids else "launch"
            messagebox.showerror(f"Could not {action} Plezy", str(error), parent=parent)
        finally:
            self.update_status()

    def set_status(self, *parts, playback=()):
        message = "  ·  ".join(filter(None, parts))
        if message != self.playback_status or playback != self.playback_parts:
            self.playback_status = message
            self.playback_parts = playback
            self.toolbar.set_segments(playback)
            workbench.fit_readout(self)

    def update_status(self):
        if self.page == "Per-Show Settings":
            self.show_library.refresh()
        self.refresh_subtitles()
        pending = self.store.pending
        enabled = self.player.enabled(self.document["active"])
        configured = self.player.enabled(self.store.disk["active"])
        if self.page == "Auto Shaders":
            self.shader_view.refresh(enabled and configured)
        self.live_enabled.set(enabled)
        self.update_scope()
        restarting = self.restart_deadline is not None
        launch_buttons = (self.launch_button, self.switcher.launch_button) if self.switcher else (self.launch_button,)
        for button in launch_buttons:
            button.configure(text="Restarting…" if restarting else "Launch Plezy",
                             state="disabled" if restarting or self.fixture else "normal")
        state, failures = self.live_status
        detail = ""
        if self.error:
            status = self.error
        elif self.restart_deadline is not None:
            status = "Restarting Plezy" if WINDOWS else "Close Plezy now to complete the restart"
        elif enabled != configured:
            status = "Live switching setup pending"
            detail = "Use Launch Plezy to restart once and apply this change."
        elif not self.pids:
            status = "Plezy is closed"
            detail = "Presets are saved to Plezy." if not pending else "Waiting to save presets to Plezy."
        elif not configured:
            status = "Live switching is off"
            detail = "Enable live switching to use presets during playback."
        elif state == "live":
            status = "" if self.playing_video else "Waiting for Plezy playback"
        elif state == "partial":
            status = "Preset partially applied"
            detail = "Could not apply live: " + ", ".join(failures)
        elif state == "applying":
            status = "Applying selected preset…"
        elif not WINDOWS and os.environ.get("XDG_SESSION_TYPE") == "x11":
            status = "Plezy is open"
            detail = "Plezy 2.26 needs Wayland for video. You can still edit and save presets here."
        else:
            status = "Waiting for Plezy playback"
        if pending and not detail:
            detail = "Saved in Conf Control. Syncs to Plezy when it closes."
        playing = self.pids and enabled and self.playing_video
        show = self.playing_show[1] if self.playing_show and self.pids and enabled else None
        title = show or (self.video_title if playing else None)
        if not status:
            shader = self.playback_shader if self.store.auto_shaders["enabled"] else None
            summary = (f"Playback: {title}" if title else None,
                       f"Preset: {self.playback_preset}" if self.playback_preset else None,
                       f"Shader: {shader}" if shader else None, detail)
            playback = (title, self.playback_preset, shader, self.subtitle_summary) if title and not detail else ()
            self.set_status(" | ".join(filter(None, summary)), playback=playback)
            status = shader or ""
        else:
            last = self.playback_preset if playing else None
            self.set_status(title, status, "Last active preset" if last else None, last, detail)
        if self.switcher:
            status = "  ·  ".join(filter(None, (show, status)))
            active = self.active_index()
            target = self.comparison_target(active)
            side = next((side for side, row in self.comparison_rows.items() if row == active), None)
            name = self.active_name(active)
            if side and target:
                name = f"{side}  ·  {name}"
            active_slot = next((slot for slot, row in self.favorite_rows.items() if row == active), None)
            names = tuple(preset["name"] for preset in self.document["presets"])
            favorites = {slot: names[row] for slot, row in self.favorite_rows.items()}
            playback_status = detail if state == "partial" and detail else status
            key = self.playing_show[0] if self.playing_show and self.shortcut_video_active else None
            presets = self.document["presets"]
            if self.store.preset_override:
                source = "Global"
            elif key and active == self.store.show_row(key, presets):
                source = "This show"
            elif active == self.store.default_row(presets):
                source = "Default"
            else:
                source = "Current selection"
            origin, _, subs = self.subtitle_scope()
            subtitle_line = "Subtitles · Player settings"
            if subs:
                subtitle_line = f"Subtitles · {subtitle_description(subs)} ({origin})"
            elif any(k.startswith("sub-") for k in option_lines(self.document["active"])):
                subtitle_line = "Subtitles · Player settings + preset options"
            self.switcher.subtitle_source.set(subtitle_line)
            self.switcher.update(favorites, active_slot, f"Preset · {name} ({source})", playback_status,
                                 bool(self.error) or state == "partial", self.store.shortcuts_enabled,
                                 self.unavailable_shortcuts - {COMPARISON_HOTKEY})
            self.switcher.update_comparison(names, self.comparison_rows, target, self.comparison_shortcut,
                                            COMPARISON_HOTKEY in self.unavailable_shortcuts, active_side=side)

    def tick(self):
        try:
            self.check_player(launch)
        finally:
            if not self.closing:
                self.tick_job = self.root.after(250 if self.pids else 750, self.tick)
        self.update_status()

    def close(self):
        if self.closing:
            return
        if self.close_job is not None:
            self.root.after_cancel(self.close_job)
            self.close_job = None
        if "subtitles" in self.checks or "preset" in self.checks:
            self.close_job = self.root.after(75, self.close)
            return
        if self.leave_draft():
            self.closing = True
            bounds = window_bounds(self.root, self.store.local.get("window"))
            if bounds is not None and self.store.local.get("window") != bounds:
                try:
                    self.store.save_window(bounds)
                except OSError:
                    messagebox.showerror("Window position not saved",
                                         "Your previous window position was kept.", parent=self.root)
            if self.theme_picker:
                if self.theme_picker.manager:
                    self.theme_picker.manager.close()
                self.theme_picker.close()
            self.organizer.close()
            self.show_library.close()
            if self.switcher:
                self.switcher.flush_opacity()
            for task, job in self.checks.values():
                task.cancel()
                self.root.after_cancel(job)
            for job in (self.shortcut_job, self.tick_job, self.appearance_job, self.toolbar.readout_job):
                if job is not None:
                    self.root.after_cancel(job)
            if self.hotkeys:
                self.hotkeys.close()
            self.playback_checks.shutdown(wait=False, cancel_futures=True)
            self.stop_player()
            self.appearance_notifications.close()
            self.appearance.close()
            self.root.destroy()


def main():
    root = tk.Tk() if WINDOWS else tk.Tk(className="JamPlezyCompanion")
    root.withdraw()
    instance = None
    try:
        fixture = sys.argv[1:2] == ["--fixture"]
        if len(sys.argv) > 1 and not fixture:
            raise ValueError("Unrecognized launch options. Open the JAM Plezy Companion launcher directly.")
        if fixture:
            if len(sys.argv) != 4:
                raise ValueError("Provide separate test preferences and journal paths.")
            preferences, journal = (Path(arg).resolve() for arg in sys.argv[2:])
            if journal == preferences:
                raise ValueError("Use different files for the test preferences and journal.")
            exe = None
            find_plezy = set
        elif not WINDOWS:
            from linux_player import discover
            profile = discover(root)
            if profile is None:
                root.destroy()
                return
            preferences, journal, exe = profile
            find_plezy = plezy_pids
        else:
            local = Path(os.environ["LOCALAPPDATA"])
            preferences = Path(os.environ["APPDATA"]) / "com.edde746" / "Plezy" / "shared_preferences.json"
            journal = local / "Plezy MPV Preset Editor" / "changes.json"
            exe = local / "Programs" / "Plezy" / "plezy.exe"
            if not exe.is_file() and os.environ.get("ProgramFiles"):
                exe = Path(os.environ["ProgramFiles"]) / "Plezy" / "plezy.exe"
            find_plezy = plezy_pids
        instance = single_instance(journal if fixture else None)
        if not instance:
            messagebox.showinfo(APP_NAME, f"{APP_NAME} is already open.", parent=root)
            root.destroy()
            return
        store = Store(preferences, journal, find_plezy)
        editor = Editor(root, store, exe, fixture=fixture)

        if not WINDOWS and not fixture:
            from linux_desktop import listen
            listen(instance, editor)

        def report_error(kind, _error, _traceback):
            editor.error = f"Unexpected {kind.__name__}. Check your changes before retrying."
            editor.set_status(editor.error)

        root.report_callback_exception = report_error
        root.deiconify()
        root.mainloop()
    except (OSError, ValueError, KeyError, tk.TclError) as error:
        if isinstance(error, FileNotFoundError):
            detail = "Open Plezy once under this account, then close it and try again."
        elif isinstance(error, ValueError):
            detail = str(error)
        else:
            detail = "Check access to your profile, Python with Tk, and the extracted app folder."
        messagebox.showerror(APP_NAME, detail, parent=root)
        root.destroy()
    finally:
        if instance:
            close_handle(instance)


if __name__ == "__main__":
    main()
