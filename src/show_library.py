# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search and edit the per-series settings shared by the playback modules."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import threading
import tkinter as tk
from tkinter import ttk

import theme_dialogs as messagebox
from settings_validation import valid_text
from shows import cached_show_titles
from subtitles import dialogue_scale
from workbench import split_page
from viewport import AutoScrollbar


POSITIONS = {"bottom": "Bottom", "center": "Middle", "top": "Top"}


def subtitle_description(settings):
    return f"{POSITIONS[settings['position']]}, {settings['size']}%"


def _distinguish(title, key):
    try:
        parts = json.loads(key)
        if isinstance(parts, list) and len(parts) == 2 and all(valid_text(str(part)) for part in parts):
            return f"{title or 'Series'} · {parts[1]} ({parts[0]})"
    except (ValueError, RecursionError):
        pass  # Keep older or unknown series identifiers editable.
    return f"{title or 'Series'} · {key}"


class ShowLibrary:
    def __init__(self, page, editor):
        self.editor = editor
        self.store = editor.store
        self.page = page
        self.snapshot = self.preset_context = self.subtitle_context = None
        self.lookup = self.lookup_job = None
        self.stopping = threading.Event()
        self.reader = ThreadPoolExecutor(max_workers=1)
        colors = editor.colors
        area, form = split_page(page, editor, 11, 8)
        self.build_search(area)
        table = editor.appearance.make(tk.Frame, area, bg=colors.bg, width=220, height=150)
        table.pack(fill="both", expand=True, pady=(14, 0))
        # Let just the table scroll horizontally on narrower screens.
        table.grid_propagate(False)
        self.tree = ttk.Treeview(table, columns=("show", "preset", "subs"), show="headings",
                                 selectmode="browse", style="Shows.Treeview", height=6)
        for key, heading in (("show", "Show"), ("preset", "Saved preset"), ("subs", "Saved subtitles")):
            self.tree.heading(key, text=heading, anchor="w")
        self.update_row_colors()
        bar = AutoScrollbar(table, command=self.tree.yview)
        horizontal = AutoScrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=bar.set, xscrollcommand=horizontal.set)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        bar.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.note = editor.label(area, "")
        self.title = editor.label(form, "No show selected", color=colors.heading, size=20, bold=True)
        for label in (self.note, self.title):
            label.configure(width=1, justify="left", wraplength=240)
            label.pack(fill="x")
            label.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(100, e.width - 6)))
        self.buttons = []
        editor.label(form, "Preset", color=colors.heading, size=12, bold=True).pack(anchor="w", pady=(12, 8))
        font = editor.appearance.typeface(11)
        self.preset = ttk.Combobox(form, width=14, font=font, style="Switcher.TCombobox")
        self.preset.pack(fill="x")
        self.build_actions(form, "preset")
        editor.appearance.make(tk.Frame, form, bg=colors.rule, height=1).pack(fill="x", pady=16)
        editor.label(form, "Subtitles", color=colors.heading, size=13, bold=True).pack(anchor="w", pady=(0, 8))
        self.position = ttk.Combobox(form, values=list(POSITIONS.values()), width=9, font=font,
                                     style="Switcher.TCombobox")
        self.position.pack(fill="x")
        self.size = dialogue_scale(editor, form, compact=True)
        self.build_actions(form, "subtitles")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.load_selection())
        self.search.trace_add("write", lambda *_: self.refresh())

    def build_search(self, area):
        app = self.editor.appearance
        self.search = tk.StringVar(area)
        field = ttk.Entry(area, name="search_shows", textvariable=self.search, style="Search.TEntry")
        field.pack(fill="x")
        glass = app.make(tk.Canvas, field, bg=app.colors.input, highlightthickness=0)
        hint = self.editor.label(field, "Search shows…", bg=app.colors.input, color=app.colors.placeholder)
        for widget in (glass, hint):
            widget.bind("<Button-1>", lambda _: field.focus_set())

        def show_hint(*_):
            if self.search.get() or field.instate(["focus"]):
                hint.place_forget()
            else:
                hint.place(x=app.typeface().metrics("linespace") + 14, rely=.5, anchor="w")

        def layout(event=None):
            line = app.typeface().metrics("linespace")
            ttk.Style(field).configure("Search.TEntry", padding=(line + 12, 7, 6, 7))
            glass.place(x=8, rely=.5, anchor="w", width=line, height=line)
            ink = app.colors.input_text
            glass.delete("all")
            glass.create_oval(2, 2, line * .67, line * .67, outline=ink, width=2)
            glass.create_line(line * .58, line * .58, line - 2, line - 2, fill=ink, width=2, capstyle="round")
            show_hint()

        field.bind("<FocusIn>", lambda _: hint.place_forget())
        field.bind("<FocusOut>", show_hint)
        self.search.trace_add("write", show_hint)
        app.root.bind("<<AppearanceChanged>>", layout, add="+")
        layout()

    def build_actions(self, form, section):
        actions = self.editor.appearance.make(tk.Frame, form, bg=self.editor.colors.bg)
        actions.pack(fill="x", anchor="s", expand=section == "subtitles", pady=(14, 0))
        actions.columnconfigure((0, 2), weight=1, uniform="actions")
        actions.columnconfigure(1, minsize=10)
        clear = ttk.Button(actions, text="Clear " + section, style="Save.TButton",
                           command=lambda: self.save(section, True))
        clear.grid(row=0, column=0, sticky="ew")
        save = ttk.Button(actions, text="Save " + section, style="Use.Accent.TButton",
                          command=lambda: self.save(section, False))
        save.grid(row=0, column=2, sticky="ew")
        self.buttons.extend((save, clear))

    def update_row_colors(self):
        colors = self.editor.colors
        self.tree.tag_configure("alternate", background=colors.row_background(1), foreground=colors.alternate_text)
        app = self.editor.appearance
        font = app.typeface(bold=True)
        style = ttk.Style(self.tree)
        style.configure("Shows.Treeview", rowheight=font.metrics("linespace") + 24)
        style.configure("Shows.Treeview.Heading", padding=(6, 10), background=colors.tint, borderwidth=0,
                        foreground=colors.tint_text, font=font, lightcolor=colors.tint, darkcolor=colors.tint)
        style.map("Shows.Treeview", background=[("selected", colors.highlight)],
                  foreground=[("selected", colors.highlight_text)], font=[("selected", font)])
        # Treeview promotes stretched columns to requested sizes on style changes.
        # Recompute their natural widths so reducing text scale can shrink the page.
        for column, sample in (("show", "0" * 13), ("preset", "No saved preset"), ("subs", "Player settings")):
            width = max(font.measure(self.tree.heading(column, "text")), app.typeface().measure(sample))
            self.tree.column(column, width=width + 16, minwidth=width + 16)

    def keys(self):
        local = self.store.local
        return set(local.get("show_titles", {})) | set(local.get("switcher", {}).get("shows", {})) | set(self.store.subtitles)

    def open(self):
        self.refresh()
        missing = self.keys() - self.store.local.get("show_titles", {}).keys()
        if missing and self.lookup is None:
            database = self.store.preferences.with_name("plezy_downloads.db")
            self.lookup = self.reader.submit(cached_show_titles, database, missing, self.stopping)
            self.lookup_job = self.page.after(100, self._finish_lookup)

    def _finish_lookup(self):
        if not self.lookup.done():
            self.lookup_job = self.page.after(100, self._finish_lookup)
            return
        lookup, self.lookup, self.lookup_job = self.lookup, None, None
        try:
            names = lookup.result()
        except (sqlite3.Error, OSError):
            return  # The saved associations remain editable by series ID.
        missing = self.keys() - self.store.local.get("show_titles", {}).keys()
        try:
            self.store.remember_titles({key: name for key, name in names.items() if key in missing})
        except OSError:
            self.editor.appearance.configure_status(self.note, "Could not save show titles. Try reopening this page.", "warn")
            return
        self.refresh()

    def close(self):
        if self.lookup_job is not None:
            self.page.after_cancel(self.lookup_job)
        self.stopping.set()
        self.reader.shutdown(wait=False, cancel_futures=True)

    def refresh(self):
        local = self.store.local
        snapshot = (local.get("show_titles", {}), local.get("switcher", {}).get("shows", {}),
                    self.store.subtitles, self.search.get(), self.editor.document["presets"])
        if snapshot == self.snapshot:
            return
        self.snapshot = snapshot
        titles, _, _, query, presets = snapshot
        keys = self.keys()
        counts = Counter(titles.get(key) for key in keys)
        rows = []
        for key in keys:
            title = titles.get(key)
            if not title or counts[title] > 1:
                title = _distinguish(title, key)
            if query.casefold() not in title.casefold():
                continue
            row = self.store.show_row(key, presets)
            subs = self.store.subtitles.get(key)
            rows.append((title, key, presets[row]["name"] if row is not None else "No saved preset",
                         subtitle_description(subs) if subs else "Player settings"))
        previous = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        rows.sort(key=lambda item: item[0].casefold())
        for index, (title, key, preset, subs) in enumerate(rows):
            self.tree.insert("", "end", iid=key, values=(title, preset, subs), tags=("alternate",) if index % 2 else ())
        if rows:
            wanted = previous[0] if previous else (self.editor.playing_show or ("",))[0]
            target = wanted if wanted and self.tree.exists(wanted) else self.tree.get_children()[0]
            self.tree.focus(target)
            self.tree.selection_set(target)
            self.tree.see(target)
        note = "" if rows else ("No matching shows." if keys else "Play an episode in Plezy to add its show.")
        self.editor.appearance.configure_status(self.note, note, "information")
        self.load_selection()

    def load_selection(self):
        selection = self.tree.selection()
        key = selection[0] if selection else None
        self.title.configure(text=self.tree.set(key, "show") if key else "No show selected")
        presets = self.editor.document["presets"]
        row = self.store.show_row(key, presets)
        subs = self.store.subtitles.get(key)
        names = tuple(p["name"] for p in presets)
        if self.preset_context != (key, row, names):
            self.preset_context = (key, row, names)
            self.preset.configure(values=names, state="readonly" if key and names else "disabled")
            self.preset.set("")
            if row is not None:
                self.preset.current(row)
        if self.subtitle_context != (key, subs):
            self.subtitle_context = (key, subs)
            self.position.configure(state="readonly" if key else "disabled")
            self.position.set(POSITIONS[subs["position"]] if subs else "Bottom")
            self.size.configure(state="normal")
            self.size.set(subs["size"] if subs else 100)
            self.size.configure(state="normal" if key else "disabled")
        for button, enabled in zip(self.buttons, (key and names, row is not None, key, bool(subs))):
            button.configure(state="normal" if enabled else "disabled")

    def save(self, section, clear):
        selected = self.tree.selection()
        if not selected:
            return
        key = selected[0]
        try:
            if section == "preset":
                row = self.preset.current()
                if row < 0 and not clear:
                    self.editor.appearance.configure_status(self.note, "Choose a preset to save.", "warn")
                    return
                self.store.set_show_preset(key, None if clear else self.editor.document["presets"][row])
                if self.editor.playing_show and self.editor.playing_show[0] == key:
                    self.editor.cancel_choice()
                    self.editor.preset_context = None
            else:
                if not clear and self.position.current() < 0:
                    self.editor.appearance.configure_status(self.note, "Choose a subtitle position.", "warn")
                    return
                settings = {"position": list(POSITIONS)[self.position.current()], "size": int(self.size.get())}
                self.store.save_subtitles(key, None if clear else settings)
        except OSError as error:
            messagebox.showerror("Could not save show settings", str(error), parent=self.page)
            return
        self.refresh()
        self.editor.poll_live()
        self.editor.update_status()
        message = f"{section.capitalize()} {'cleared' if clear else 'saved'}."
        self.editor.appearance.configure_status(self.note, message, "success")
