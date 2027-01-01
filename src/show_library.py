# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search and edit the per-series settings shared by the playback modules."""
import tkinter as tk
from tkinter import ttk

import theme_dialogs as messagebox
from module_settings import POSITIONS, ShowCatalog, subtitle_description
from shows import cached_show_titles
from subtitles import SubtitlePreview, dialogue_scale, set_dialogue_size, wrapping
from workbench import icon, inspector_panes
from viewport import AutoScrollbar


class ShowLibrary(ShowCatalog):
    def __init__(self, page, editor):
        super().__init__(editor, page.after, page.after_cancel)
        self.page = page
        colors, app = editor.colors, editor.appearance
        self.count = tk.StringVar(page, "0 shows")
        area, form = inspector_panes(editor, page, stack_at=35)
        header = app.make(tk.Frame, area, bg=colors.bg)
        header.pack(fill="x", padx=16, pady=12)
        count = editor.label(header, "", size=11, bold=True)
        count.configure(textvariable=self.count)
        count.pack(side="left", padx=(0, 16))
        self.build_search(header)
        table = editor.appearance.make(tk.Frame, area, bg=colors.bg, width=220, height=150)
        table.pack(fill="both", expand=True)
        # Let just the table scroll horizontally on narrower screens.
        table.grid_propagate(False)
        self.tree = ttk.Treeview(table, columns=("preset", "subs"), show="tree headings",
                                 selectmode="browse", style="Shows.Treeview", height=6)
        for key, heading in (("#0", "Show"), ("preset", "Saved preset"), ("subs", "Saved subtitles")):
            self.tree.heading(key, text=heading, anchor="w")
        self.update_row_colors()
        table.bind("<Configure>", self.on_table_resize)
        bar = AutoScrollbar(table, command=self.tree.yview)
        horizontal = AutoScrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=bar.set, xscrollcommand=horizontal.set)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        bar.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.note = wrapping(editor.label(area, "", size=9, color=colors.muted))
        self.note.pack(fill="x", padx=16, pady=6)
        heading = app.make(tk.Frame, form, bg=colors.panel)
        heading.pack(fill="x")
        self.current = editor.label(heading, "", bg=colors.panel, color=colors.panel_success, size=9, bold=True)
        self.current.pack(side="right")
        self.title = wrapping(editor.label(heading, "No show selected", bg=colors.panel, size=11, bold=True))
        self.title.pack(side="left", fill="x", expand=True)

        self.buttons = []
        self.rules = []
        self.actions = []
        self.section(form, "Picture preset")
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
            compact = event.height < 535
            gap = 8 if compact else 12
            padding = 10 if compact else 14
            form.configure(padx=padding, pady=padding)
            for rule in self.rules:
                rule.pack_configure(pady=gap)
            for actions in self.actions:
                actions.pack_configure(pady=(gap, 0))
            self.preview.canvas.pack_configure(pady=(gap, 0))
            width = event.width - 2 * padding
            self.preview.canvas.configure(height=max(96, round(width / (3.4 if compact else 2.8))))

        form.bind("<Configure>", fit, add="+")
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
        field = ttk.Entry(area, name="search_shows", textvariable=self.search, width=25,
                          style="ShowSearch.TEntry", font=app.typeface())
        field.pack(side="right")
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
        style = "Save.TButton" if section == "preset" else "Use.Accent.TButton"
        save = ttk.Button(actions, text="Save " + section, style=style,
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
        self.fit_columns()

    def on_table_resize(self, event):
        def settled():
            if self.tree.winfo_reqwidth() > self.tree.winfo_width():
                self.fit_columns()
        self.tree.after_idle(settled)

    def fit_columns(self):
        # Treeview promotes stretched columns to requested sizes on style changes.
        # Reset when the available space shrinks below the stale request too.
        app = self.editor.appearance
        font = app.typeface(9, bold=True)
        for column, sample in (("#0", "0" * 16), ("preset", "No saved preset"), ("subs", "Player settings")):
            width = max(font.measure(self.tree.heading(column, "text")), app.typeface().measure(sample))
            self.tree.column(column, width=width + 16, minwidth=width + 16)
        # Tk caches the previous stretched request until a geometry option is set.
        self.tree.configure(height=6)

    @staticmethod
    def lookup_titles(*args):
        return cached_show_titles(*args)

    def warn(self, text):
        self.editor.appearance.configure_status(self.note, text, "warn")

    def refresh(self):
        result = self.visible_rows(self.search.get())
        if result is None:
            return
        rows, playing, count, note = result
        self.count.set("1 show" if count == 1 else f"{count} shows")
        previous = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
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
                self.save_preset(key, None if clear else row)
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
