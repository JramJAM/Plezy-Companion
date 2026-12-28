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
from subtitles import SubtitlePreview, dialogue_scale, panel, set_dialogue_size, wrapping
from workbench import icon
from viewport import AutoScrollbar


POSITIONS = {"bottom": "Bottom", "center": "Middle", "top": "Top"}


def subtitle_description(settings):
    return f"{POSITIONS[settings['position']]} · {settings['size']}%"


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
        colors, app = editor.colors, editor.appearance
        self.count = tk.StringVar(page, "0 shows")
        page.rowconfigure(0, weight=1)
        page.columnconfigure(0, weight=30, uniform="library")
        page.columnconfigure(1, minsize=18)
        page.columnconfigure(2, weight=20, uniform="library")
        area = app.make(tk.Frame, page, bg=colors.bg)
        form = panel(editor, page, 14)
        area.grid(row=0, column=0, sticky="nsew")
        form.grid(row=0, column=2, sticky="nsew")
        self.build_search(area)
        table = editor.appearance.make(tk.Frame, area, bg=colors.bg, width=220, height=150)
        table.pack(fill="both", expand=True, pady=(8, 8))
        # Let just the table scroll horizontally on narrower screens.
        table.grid_propagate(False)
        self.tree = ttk.Treeview(table, columns=("preset", "subs"), show="tree headings",
                                 selectmode="browse", style="Shows.Treeview", height=6)
        for key, heading in (("#0", "Show"), ("preset", "Saved preset"), ("subs", "Saved subtitles")):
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
        self.note = wrapping(editor.label(area, "", size=9, color=colors.muted))
        self.note.pack(fill="x")
        heading = app.make(tk.Frame, form, bg=colors.panel)
        heading.pack(fill="x")
        self.current = editor.label(heading, "", bg=colors.panel, color=colors.success, size=9, bold=True)
        self.current.pack(side="right")
        self.title = wrapping(editor.label(heading, "No show selected", bg=colors.panel, size=13, bold=True))
        self.title.pack(side="left", fill="x", expand=True)

        self.buttons = []
        self.rules = []
        self.actions = []
        self.section(form, "Preset")
        self.preset = ttk.Combobox(form, width=14, font=app.typeface())
        self.preset.pack(fill="x")
        self.build_actions(form, "preset")
        self.section(form, "Subtitles")
        position = tk.StringVar(form, "Bottom")
        self.position = ttk.Combobox(form, values=list(POSITIONS.values()), textvariable=position, width=9,
                                     font=app.typeface())
        self.position.pack(fill="x", pady=(0, 8))
        self.size = dialogue_scale(editor, form, compact=True)
        self.build_actions(form, "subtitles")
        self.preview = SubtitlePreview(editor, form, position, self.size.value, compact=True)
        self.preview.canvas.pack(fill="x", pady=(12, 0))

        def fit(event):
            narrow = event.width <= 1148
            compact = narrow or event.height < 535
            gap = 8 if compact else 12
            padding = 10 if compact else 14
            form.configure(padx=padding, pady=padding)
            for rule in self.rules:
                rule.pack_configure(pady=gap)
            for actions in self.actions:
                actions.pack_configure(pady=(gap, 0))
            self.preview.canvas.pack_configure(pady=(gap, 0))
            left = 27 if narrow else 30
            page.columnconfigure(0, weight=left)
            width = (event.width - 18) * 20 / (left + 20) - 2 * (padding + 1)
            self.preview.canvas.configure(height=max(96, round(width / (3.4 if compact else 2.8))))

        page.bind("<Configure>", fit, add="+")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.load_selection())
        self.search.trace_add("write", lambda *_: self.refresh())

    def section(self, form, name):
        editor = self.editor
        rule = editor.appearance.make(tk.Frame, form, bg=editor.colors.rule, height=1)
        rule.pack(fill="x", pady=12)
        self.rules.append(rule)
        editor.label(form, name, bg=editor.colors.panel, bold=True).pack(anchor="w", pady=(0, 8))

    def build_search(self, area):
        app = self.editor.appearance
        self.search = tk.StringVar(area)
        field = ttk.Entry(area, name="search_shows", textvariable=self.search,
                          style="ShowSearch.TEntry", font=app.typeface())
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
            ttk.Style(field).configure("ShowSearch.TEntry", padding=(line + 12, 4, 6, 4))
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
        app = self.editor.appearance
        actions = app.make(tk.Frame, form, bg=self.editor.colors.panel)
        actions.pack(fill="x", pady=(12, 0))
        self.actions.append(actions)
        clear = ttk.Button(actions, text="Clear " + section, style="Pane.TButton",
                           command=lambda: self.save(section, True))
        clear.pack(side="left", padx=(0, 8))
        save = ttk.Button(actions, text="Save " + section, style="Use.Accent.TButton",
                          command=lambda: self.save(section, False))
        icon(save, app, "save")
        save.pack(side="right")
        self.buttons.extend((save, clear))

    def update_row_colors(self):
        colors = self.editor.colors
        self.tree.tag_configure("alternate", background=colors.row_background(1), foreground=colors.alternate_text)
        app = self.editor.appearance
        font = app.typeface(9, bold=True)
        style = ttk.Style(self.tree)
        style.configure("Shows.Treeview", rowheight=app.typeface().metrics("linespace") + 14,
                        font=app.typeface(), indent=0)
        style.configure("Shows.Treeview.Heading", padding=(8, 7), background=colors.elevated, borderwidth=0,
                        foreground=colors.panel_muted, font=font, lightcolor=colors.elevated, darkcolor=colors.elevated)
        style.map("Shows.Treeview", background=[("selected", colors.highlight)],
                  foreground=[("selected", colors.highlight_text)])
        # A small playback meter marks the current episode even when editing a different row.
        line = app.typeface().metrics("linespace")
        self.meter = tk.PhotoImage(master=self.tree, width=line + 5, height=line)
        for index, height in enumerate((.45, .85, .55, .7, .3)):
            left = round(line * index / 5)
            self.meter.put(colors.success, to=(left, round(line * (1 - height) / 2),
                                              left + max(1, line // 10), round(line * (1 + height) / 2)))
        self.tree.tag_configure("current", image=self.meter)
        # Treeview promotes stretched columns to requested sizes on style changes.
        # Recompute their natural widths so reducing text scale can shrink the page.
        for column, sample in (("#0", "0" * 16), ("preset", "No saved preset"), ("subs", "Player settings")):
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
        playing = self.editor.playing_show[0] if self.editor.playing_show else None
        snapshot = (local.get("show_titles", {}), local.get("switcher", {}).get("shows", {}),
                    self.store.subtitles, self.search.get(), self.editor.document["presets"], playing)
        if snapshot == self.snapshot:
            return
        self.snapshot = snapshot
        titles, _, _, query, presets, _ = snapshot
        keys = self.keys()
        self.count.set("1 show" if len(keys) == 1 else f"{len(keys)} shows")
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
            rows.append((title, key, presets[row]["name"] if row is not None else "—",
                         subtitle_description(subs) if subs else "—"))
        previous = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        rows.sort(key=lambda item: (item[1] != playing, item[0].casefold()))
        for index, (title, key, preset, subs) in enumerate(rows):
            tags = ("alternate",) if index % 2 else ()
            self.tree.insert("", "end", iid=key, text=title, values=(preset, subs),
                             tags=tags + ("current",) if key == playing else tags)
        if rows:
            wanted = previous[0] if previous else playing
            target = wanted if wanted and self.tree.exists(wanted) else self.tree.get_children()[0]
            self.tree.focus(target)
            self.tree.selection_set(target)
            self.tree.see(target)
        note = "Shows from Plezy’s local episode history" if rows else (
            "No matching shows. Try part of a title." if keys else "Play an episode in Plezy to add its show.")
        self.editor.appearance.configure(self.note, text=note, bg=self.editor.colors.bg, fg=self.editor.colors.muted)
        self.load_selection()

    def load_selection(self):
        selection = self.tree.selection()
        key = selection[0] if selection else None
        title = self.tree.item(key, "text") if key else "No show selected"
        badge = "Current show" if key and self.tree.tag_has("current", key) else ""
        if (self.title["text"], self.current["text"]) != (title, badge):
            self.title.configure(text=title)
            self.current.configure(text=badge)
            # When a long title wraps, the expanding table can mask the new
            # height request. Let it propagate before measuring the viewport.
            if self.page.winfo_ismapped():
                self.page.update_idletasks()
                self.editor.viewport.schedule()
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
            set_dialogue_size(self.size, subs["size"] if subs else 100, bool(key))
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
