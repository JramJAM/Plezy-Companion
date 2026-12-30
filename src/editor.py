# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""JAM Plezy Companion for Windows and Linux."""

from concurrent.futures import ThreadPoolExecutor
import copy
import os
from pathlib import Path
import re
import sys
import time
import tkinter as tk
from tkinter import ttk

import workbench
from organizer_view import OrganizerView
from config_view import build_config_view
from subtitles import build_subtitles, set_dialogue_size
from shader_view import ShaderView
from appearance import Appearance, AppearanceNotifications
import theme_dialogs as messagebox
from theme_library import SYSTEM, partner
from theme_picker import ThemePicker, short_text
from show_library import ShowLibrary, subtitle_description
from live import LivePlayer
from switcher import FloatingSwitcher
from viewport import AutoScrollbar, Viewport
from presets import (
    FAVORITE_COUNT, Store,
    new_preset, option_lines, preset_reference, preset_row, text_key, update_options,
)
from desktop import (
    MOD_CONTROL, MOD_SHIFT, WINDOWS, active_dialog, bind_close, favorite_key,
    KeyboardShortcut, PresetHotkeys, close_handle, launch, plezy_pids, request_close, restore_window, single_instance,
    window_bounds,
)

APP_NAME = "JAM Plezy Companion"

DEBAND_FIELDS = {
    "deband-iterations": ("Iterations", 0, 16),
    "deband-threshold": ("Threshold", 0, 4096),
    "deband-range": ("Range", 1, 64),
    "deband-grain": ("Grain", 0, 4096),
}
DEBAND_HINT = "Blank fields use MPV defaults."
WHOLE_NUMBER = r"[+-]?[0-9]+"
DECIMAL_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
COMPARISON_HOTKEY = FAVORITE_COUNT + 1
LAUNCH_OPTIONS = {
    "auto_launch": f"Launch Plezy when {APP_NAME} opens",
    "open_switcher": "Open floating switcher when Plezy opens",
    "minimize_editor": f"Minimize {APP_NAME} when Plezy opens",
    "start_screenshot_watching": "Start screenshot watching when Plezy launches",
}


class Editor:
    def __init__(self, root, store, executable, *, fixture=False):
        self.fixture = fixture
        self.closing = False
        self.checks = {}
        self.close_job = None
        self.playback_checks = ThreadPoolExecutor(max_workers=1)
        self.root, self.store, self.executable = root, store, executable
        self.find_plezy = store.is_running
        self.player = LivePlayer(store.preferences)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.live_task = None
        self.requested_preset = self.playback_preset = None
        self.video_title = self.playback_shader = None
        self.shader_readout = (self.player.shaders.status, None)
        self.live_status = ("off", ())
        self.live_query = None
        self.live_started = self.video_sample = 0
        self.playing_locator = self.playing_show = self.pending_show_choice = None
        self.playing_video = self.temporary_subtitles = None
        self.preset_context = None
        self.pids = self.find_plezy()
        self.shortcut_video_active = False
        self.observed_pids = set()
        self.launch_windows_pending = False
        self.restart_deadline = None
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
        choice = SYSTEM if store.palette.missing else store.appearance_choice
        self.appearance = root.appearance = Appearance(root, choice, store.palette.themes)
        if choice.startswith("theme:") and self.appearance.theme_id is None:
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
        if library.missing:
            return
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
        library = self.store.palette
        was_missing = library.missing
        library.reload()
        if library.missing and not was_missing:
            self.appearance.dark_override = None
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
        if self.store.palette.missing:
            return "Restore JAM Themes.json and reopen Color themes before importing."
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
        self.page_tools = {}
        self.titles = {}
        for name, page in self.pages.items():
            if name == "Conf Control":
                continue
            header = self.appearance.make(tk.Frame, page, bg=c.bg)
            header.pack(fill="x", pady=(0, 12))
            title = self.titles[name] = self.label(header, name, size=14, bold=True)
            workbench.icon(title, self.appearance, "home" if name == "Select Module" else name)
            title.pack(side="left")
            tools = self.page_tools[name] = self.appearance.make(tk.Frame, header, bg=c.bg)
            tools.pack(side="right")
            self.appearance.make(tk.Frame, page, height=1, bg=c.rule).pack(fill="x", pady=(0, 14))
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
        count = self.label(self.page_tools["Per-Show Settings"], "", color=c.muted, size=9)
        count.configure(textvariable=self.show_library.count)
        count.pack()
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

        def resize(event):
            if event.width > self.shortcuts_hint.winfo_reqwidth() + app.typeface().measure("M") * 35:
                self.shortcuts_hint.pack(side="right", padx=8)
            else:
                self.shortcuts_hint.pack_forget()

        footer.bind("<Configure>", resize)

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
        self.label(top, "Preset name").pack(side="left", padx=(0, 12))
        self.name = tk.StringVar(self.root)
        self.name_entry = app.make(tk.Entry, top, textvariable=self.name, width=1, bg=c.input, fg=c.input_text,
                                   insertbackground=c.input_text, relief="flat", font=app.typeface(bold=True),
                                   highlightbackground=c.input_border)
        self.name_entry.pack(side="left", fill="x", expand=True, ipady=3)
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
            self.line_count = self.label(hints, "", bg=c.panel, color=c.muted, size=9)
            self.line_count.pack(side="right")
            hint = self.code_hint = self.label(hints, "Use option=value and # for comments", bg=c.panel,
                                                color=c.muted, size=9)
            hint.configure(width=1, anchor="w", justify="left", wraplength=240)
            hint.pack(side="left", fill="x", expand=True)
            hint.bind("<Configure>", lambda ev: hint.configure(wraplength=max(1, ev.width)))
        actions = app.make(tk.Frame, parent, bg=c.bg)
        actions.pack(fill="x", pady=(10, 0))
        self.scope = self.label(actions, "", color=c.muted, size=9)
        self.scope.configure(width=1)
        self.scope.pack(side="left", fill="x", expand=True)
        workbench.icon(self.scope, app, "Per-Show Settings")
        self.save_button = ttk.Button(actions, text="Save preset", style="Save.TButton", command=self.save)
        self.apply_button = ttk.Button(actions, text="Use preset", style="Use.Accent.TButton",
                                       command=lambda: self.save(activate=True))
        self.apply_button.pack(side="right")
        self.save_button.pack(side="right", padx=8)
        workbench.icon(self.save_button, app, "save")
        workbench.icon(self.apply_button, app, "play")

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
        for col, ratio, limit in ((0, .21, 340), (4, .22, 330)):
            size = max(242, min(round(limit * unit), round(width * ratio)))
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
        new = ttk.Button(bar, text="New preset", style="Save.TButton", command=self.add)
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
        tree.bind("<Double-Button-1>", self.double_click)
        tree.bind("<Return>", self.use_selected)
        self.label(parent, "Double-click a preset to use it.", bg=c.panel, color=c.muted, size=9).pack(
            anchor="w", pady=(8, 10))
        app.make(tk.Frame, parent, bg=c.rule, height=1).pack(fill="x", pady=(0, 8))
        actions = app.make(tk.Frame, parent, bg=c.panel)
        actions.pack(fill="x")
        duplicate = ttk.Button(actions, text="Duplicate", style="Pane.TButton", command=self.duplicate)
        duplicate.pack(side="left")
        self.favorite_button = ttk.Button(actions, text="Add favorite", style="Pane.TButton", command=self.toggle_favorite)
        self.delete_button = ttk.Button(actions, text="Delete", style="Pane.TButton", command=self.delete)
        workbench.icon(duplicate, app, "copy")
        for button, symbol in ((self.delete_button, "delete"), (self.favorite_button, "star")):
            workbench.icon(button, app, symbol)
            button.configure(compound="image")
            button.pack(side="right", padx=1)
            self.toolbar.tip(button)

    def search_placeholder(self):
        if not self.filter.get() and self.root.focus_get() is not self.search:
            self.search_hint.place(x=6, rely=.5, anchor="w")
        else:
            self.search_hint.place_forget()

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
        self.compare_button.pack(fill="x", padx=(23, 0))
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

    def subtitle_scope(self):
        override = self.store.global_subtitles
        if override.get("enabled"):
            return "Global", None, override["settings"]
        if self.pids and self.player.enabled(self.document["active"]):
            if self.playing_show:
                return "This show", self.playing_show, self.store.subtitles.get(self.playing_show[0])
            video = self.playing_video
            if video and video.key:
                return "This video", video, self.store.video_subtitles.get(video.key)
            if video:
                temporary = self.temporary_subtitles
                saved = temporary[1] if temporary and temporary[0] == video else None
                return "This playback", video, saved
        return None, None, None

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
        if scope:
            if global_mode:
                message = "Global settings for all videos"
            elif scope == "This show":
                message = source[1] + " · This show"
            elif scope == "This video":
                title = f", {self.video_title}" if self.video_title else ""
                message = f"This video{title} · " + ("Saved" if saved else "Using player settings")
            else:
                message = "This playback only · " + ("Applied" if saved else "Using player settings")
            failures = [key for key in self.live_status[1] if key.startswith("sub-")]
            if failures:
                message += " · Could not apply: " + ", ".join(failures)
        else:
            message = ("Play a video in Plezy." if self.player.enabled(self.store.disk["active"])
                       else "Enable live switching to adjust subtitles during playback.")
        self.subtitle_status.configure(text=message)
        summary = subtitle_description(saved) if saved else "Player settings"
        self.subtitle_saved.configure(text="Saved setting   ·   " + summary if scope else "")
        self.subtitle_summary = summary if scope else ""
        hint = {
            "Global": "Turn off Global Override to use individual video or show settings.",
            "This show": "These settings apply to every episode of this show.",
            "This video": "Companion will remember these settings for this video only.",
            "This playback": "Companion cannot identify this video. Changes last only for this playback.",
            None: "Leave Global Override off to adjust just the current video or show.",
        }[scope]
        if scope:
            hint += " Select a subtitle track in Plezy to see changes."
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

    def save_subtitles(self, reset=False):
        context = self.subtitle_scope()
        scope, source, _ = context
        locator = self.playing_locator
        expected = locator if scope == "This show" else source
        settings = self.subtitle_controls()

        def save(current):
            try:
                if scope == "Global":
                    self.store.configure_global_subtitles(True, settings)
                elif not current or context != self.subtitle_scope() or current != expected:
                    self.error = "Playback changed. Check the current video and apply subtitles again."
                    self.update_status()
                    return
                elif scope == "This show":
                    self.store.save_subtitles(source[0], None if reset else settings)
                elif scope == "This video":
                    self.store.save_video_subtitles(source.key, None if reset else settings)
                else:
                    self.temporary_subtitles = None if reset else (source, settings)
            except OSError as error:
                messagebox.showerror("Could not save subtitles", str(error), parent=self.root)
                return
            self.error = ""
            self.poll_live()
            self.refresh_subtitles()

        if scope == "Global":
            save(None)
        elif scope == "This show":
            self.check_playback("subtitles", self.player.current_locator, save)
        elif scope:
            self.check_playback("subtitles", self.player.current_playback, save)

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

    def active_index(self):
        name = self.store.selected_name
        if name == "":
            return "current"
        current = text_key(self.player.strip(self.document["active"]))
        matches = [index for index, preset in enumerate(self.document["presets"])
                   if text_key(preset["text"]) == current]
        for index in matches:
            if self.document["presets"][index]["name"] == name:
                return index
        return next(iter(matches), "current")

    def active_name(self, row):
        if isinstance(row, int):
            return self.document["presets"][row]["name"]
        return "Custom configuration" if self.player.strip(self.document["active"]).strip() else "Plezy defaults"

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
        space = tree.winfo_width() - self.preset_width
        show_icon = space >= self.preset_icon_size + 8
        if self.show_preset_icons != show_icon:
            self.show_preset_icons = show_icon
            tree.configure(show="tree" if show_icon else "")
            # Reclaim the leading column immediately on Tk builds that retain its old width.
            available = tree.winfo_width() - 4
            markers = sum(tree.column(key, "width") for key in ("active", "star"))
            if show_icon:
                markers += tree.column("#0", "width")
            tree.column("name", width=max(tree.column("name", "minwidth"), available - markers))

    def style_preset_rows(self):
        tree, colors = self.preset_tree, self.colors
        for tag, index in (("even", 0), ("odd", 1)):
            tree.tag_configure(tag, background=colors.row_background(index), foreground=colors.panel_text)
        tree.tag_configure("playing", foreground=colors.panel_success)
        font = self.appearance.typeface()
        width = max((font.measure(tree.set(item, "name")) for item in tree.get_children()), default=0)
        tree.column("name", width=width + 8, minwidth=width + 8)
        tree.column("star", width=font.measure("★") + 8)
        tree.column("active", width=font.measure("● Active") + 8)
        self.preset_width = width + 12 + sum(tree.column(key, "width") for key in ("active", "star"))
        self.preset_icon_size = size = max(14, font.metrics("linespace") - 2)
        tree.column("#0", width=size + 5)
        self.show_preset_icons = None
        self.fit_preset_icons()
        if getattr(self, "preset_palette", None) != (colors, size):
            self.preset_palette = colors, size
            self.preset_icons = {}
            for name, icon in (("config", "monitor"), ("file", "file")):
                self.preset_icons[name] = workbench.symbol(tree, icon, size, colors.panel_muted, colors.panel)
                tree.tag_configure(name, image=self.preset_icons[name])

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
        rows = ["current", *range(len(presets))]
        if self.row == "new":
            rows.append("new")
        query = self.filter.get().strip().casefold()
        for index, row in enumerate(rows):
            name = (presets[row]["name"] if isinstance(row, int)
                    else "Current configuration" if row == "current" else "New preset")
            if query not in name.casefold():
                continue
            marker = "● Active" if row == active else ""
            tags = ["config" if row == "current" else "file", "odd" if index % 2 else "even"]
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
        pad = 0 if name == "Conf Control" else self.margin
        self.content.pack_configure(padx=pad, pady=pad)
        self.page = name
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

    @property
    def comparison_shortcut(self):
        return KeyboardShortcut.from_saved(self.store.comparison_key)

    def comparison_target(self, active):
        a, b = self.comparison_rows.get("A"), self.comparison_rows.get("B")
        if a is None or b is None or a == b:
            return None
        return "B" if active == a else "A"

    def toggle_comparison(self):
        target = self.comparison_target(self.active_index())
        if target:
            self.use_saved_preset(self.comparison_rows[target])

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

    def use_favorite(self, slot):
        row = self.favorite_rows.get(slot)
        if row is not None:
            self.use_saved_preset(row)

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
        updates = {}
        for key, draft in self.deband_edits().items():
            label, low, high = DEBAND_FIELDS[key]
            value = draft.strip()
            whole = key == "deband-iterations"
            pattern = WHOLE_NUMBER if whole else DECIMAL_NUMBER
            if value and (not re.fullmatch(pattern, value) or not low <= float(value) <= high):
                kind = "a whole number" if whole else "a number"
                self.appearance.configure(self.deband_hint, text=f"{label} needs {kind} from {low} to {high}.", fg=self.colors.warn)
                return False
            updates[key] = value or None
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

    def cancel_choice(self):
        self.pending_show_choice = None
        if pending := self.checks.pop("preset", None):
            task, job = pending
            task.cancel()
            self.root.after_cancel(job)

    def commit(self, after, name, renamed_row=None, remember_row=None):
        self.store.stage(self.document, after, name, renamed_row)
        if remember_row is not None:
            self.cancel_choice()
            self.live_query = None
            if not self.store.preset_override and self.pids and self.player.enabled(after["active"]):
                reference = preset_reference(after["presets"][remember_row])
                observed, show = self.playing_locator, self.playing_show

                def remember(locator):
                    if not locator or self.store.preset_override:
                        return
                    if observed and observed != locator:
                        self.error = "Playback changed. Select the preset again to remember it for this show."
                        return
                    row = preset_row(self.document["presets"], reference)
                    if row is not None and show and locator == observed:
                        self.store.set_show_preset(show[0], self.document["presets"][row])
                    else:
                        # Let the background playback poll resolve the series from the cache.
                        self.pending_show_choice = locator, reference
                    self.live_query = None

                self.check_playback("preset", self.player.current_locator, remember)
        self.document = self.store.current
        self.error = ""
        self.flush()

    def select_preset(self, document, row):
        preset = document["presets"][row]
        document["active"] = self.player.decorate(preset["text"], self.player.enabled(document["active"]))
        return preset["name"]

    def flush(self):
        if self.pids or not self.store.pending:
            return False
        try:
            if self.store.flush():
                self.error = ""
                return True
        except (OSError, ValueError) as error:
            self.error = str(error)
        return False

    def save(self, activate=False):
        if not self.commit_deband_fields():
            return False
        after = copy.deepcopy(self.document)
        name = self.store.selected_name
        row = self.row
        text = self.text()
        renamed_row = None
        try:
            if row != "current":
                label = self.name.get().strip()
                if not label:
                    raise ValueError("Enter a name for the preset.")
                if any(p["name"] == label for i, p in enumerate(after["presets"]) if i != row):
                    raise ValueError("A preset with that name already exists.")
                if row == "new":
                    row = len(after["presets"])
                    after["presets"].append(new_preset(label, text))
                else:
                    if after["presets"][row]["name"] != label:
                        renamed_row = row
                    after["presets"][row].update(name=label, text=text)
                if activate or self.row == self.active_index():
                    name = self.select_preset(after, row)
            else:
                if text_key(text) != text_key(self.player.strip(after["active"])):
                    name = ""
                after["active"] = self.player.decorate(text, self.player.enabled(after["active"]))
            self.commit(after, name, renamed_row, remember_row=row if activate and isinstance(row, int) else None)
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

    def poll_live(self):
        override = self.store.global_subtitles
        global_settings = override.get("settings") if override.get("enabled") else None
        query = (frozenset(self.pids), self.store.disk["active"], self.document["active"], self.store.subtitles,
                 global_settings, self.store.video_subtitles, self.temporary_subtitles, self.store.auto_shaders)
        if query != self.live_query:
            self.live_status = ("applying", ())
            self.playback_shader = None
        if self.live_task is not None and self.live_task.done():
            task, self.live_task = self.live_task, None
            if query == self.live_query:
                try:
                    self.live_status, locator, show, active, video = task.result()
                except Exception:
                    self.live_status, locator, show, active, video = ("waiting", ()), None, None, False, None
                    self.error = "Playback could not be checked. Reload to retry."
                # Only a completed poll for this request can confirm the preset.
                # Keep it separate from the selection while a new one is applying.
                self.playback_preset = self.requested_preset if active and self.live_status[0] == "live" else None
                shaders = self.player.shaders
                self.playback_shader = shaders.confirmed_name if active else None
                self.shader_readout = (shaders.status, shaders.band)
                self.video_title = self.player.media_title if active else None
                self.video_sample = self.live_started if active else 0
                if video != self.playing_video:
                    self.temporary_subtitles = None
                    self.playing_video = video
                if active != self.shortcut_video_active:
                    self.shortcut_video_active = active
                    self.sync_shortcuts()
                self.observe_show(locator if active else None, show if active else None)
        if self.live_task is None:
            self.live_query = (query[0], query[1], self.document["active"], self.store.subtitles,
                               global_settings, self.store.video_subtitles, self.temporary_subtitles, self.store.auto_shaders)
            self.requested_preset = self.active_name(self.active_index())
            self.live_started = time.time_ns()
            self.live_task = self.pool.submit(self.player.poll, *self.live_query)

    def observe_show(self, locator, show):
        self.playing_locator, self.playing_show = locator, show
        if show:
            self.store.remember_titles({show[0]: show[1]})
        if self.store.preset_override or "preset" in self.checks:
            return
        presets = self.document["presets"]
        if self.pending_show_choice:
            source, reference = self.pending_show_choice
            if source == locator and not show:
                return
            self.pending_show_choice = None
            if source == locator and show and (row := preset_row(presets, reference)) is not None:
                self.store.stage(self.document, self.document, self.store.selected_name,
                                 show_choice=(show[0], row))
                return
        # With live switching disabled the running player cannot report its show.
        if self.pids and self.live_status[0] == "off":
            return
        active = self.shortcut_video_active
        row = self.store.show_row(show[0], presets) if show else None
        if row is None:
            row = self.store.default_row(presets)
        context = (active, locator, show, row)
        changed = self.preset_context != context
        self.preset_context = context
        if row is not None and (changed or not active) and row != self.active_index():
            self.use_saved_preset(row, automatic=True)
            if active:
                self.live_status = ("applying", ())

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
            previous_pids = self.observed_pids
            self.pids = self.find_plezy()
            if previous_pids != self.pids:
                self.playback_preset = self.video_title = self.playback_shader = None
                self.shortcut_video_active = False
                self.sync_shortcuts()
            if not self.pids and previous_pids and not self.store.pending:
                self.store.reload()
            self.observed_pids = self.pids
            if previous_pids and self.pids.isdisjoint(previous_pids):
                self.organizer.player_closed()
            if self.pids and self.pids.isdisjoint(previous_pids):
                self.organizer.player_started()
            if not self.pids:
                self.launch_windows_pending = False
            elif self.pids.isdisjoint(previous_pids) or self.launch_windows_pending:
                self.apply_launch_options()
            saved = self.flush()
            if self.document != (self.store.pending["after"] if self.store.pending else self.store.disk):
                if self.dirty():
                    self.error = "Plezy changed its MPV settings. Reload before saving."
                else:
                    self.document = self.store.current
                    self.show(self.active_index())
            elif saved:
                self.draw_list()
            if self.restart_deadline is not None:
                if not self.pids:
                    self.restart_deadline = None
                    if not self.store.pending:
                        self.pids = {launch(self.executable)}
                elif time.monotonic() >= self.restart_deadline:
                    self.restart_deadline = None
                    self.error = "Plezy stayed open. Exit it to save changes, then open it again."
            self.poll_live()
        except (OSError, ValueError) as error:
            self.error = str(error)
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
            self.player.cancelled = True
            self.pool.submit(self.player.disconnect)
            self.pool.shutdown(wait=False)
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
