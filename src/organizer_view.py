# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Screenshot Sorter controls and worker lifetime."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from desktop import open_folder
from organizer import WatchController
from workbench import icon
import theme_dialogs


class OrganizerView(WatchController):
    def __init__(self, editor, page):
        super().__init__(editor, editor.root.after, editor.root.after_cancel)
        self.controls = []
        saved = editor.store.organizer
        self.destination = tk.StringVar(page, saved.get("destination", ""))
        self.build(page)
        self.update_startup_hint()

    def note(self, parent, text, *, color=None, gap=0, surface=None, symbol=None):
        editor = self.editor
        label = editor.label(parent, text, bg=surface or editor.colors.panel, color=color or editor.colors.muted)
        label.configure(justify="left", width=1)
        if symbol:
            icon(label, editor.appearance, symbol)
        label.pack(fill="x", pady=(gap, 0))
        label.bind("<Configure>", lambda e: label.configure(
            wraplength=max(1, e.width - 6 - (label.icons.width() if symbol else 0))))
        return label

    def build(self, page):
        editor = self.editor
        app, c = editor.appearance, editor.colors
        body = app.make(tk.Frame, page, bg=c.bg)
        body.pack(fill="x")

        def pane(column, weight):
            body.columnconfigure(column, weight=weight, uniform="sorter")
            border = app.make(tk.Frame, body, bg=c.rule, padx=1, pady=1)
            border.grid(row=0, column=column, sticky="nsew")
            panel = app.make(tk.Frame, border, bg=c.panel, padx=16, pady=16)
            panel.pack(fill="both", expand=True)
            return panel

        body.columnconfigure(1, minsize=18)
        settings = pane(0, 3)
        preview = pane(2, 2)
        editor.label(settings, "Move screenshots to", bg=c.panel, size=11, bold=True).pack(anchor="w")
        row = app.make(tk.Frame, settings, bg=c.panel)
        row.pack(fill="x", pady=(16, 0))
        entry = ttk.Entry(row, textvariable=self.destination, width=12)
        entry.pack(side="left", expand=True, fill="both")
        self.browse_button = ttk.Button(row, text="Browse…", style="Save.TButton", command=self.browse)
        icon(self.browse_button, app, "folder")
        self.browse_button.pack(side="left", padx=8)
        self.open_button = ttk.Button(row, text="Open Folder", style="Save.TButton", command=self.open_destination)
        self.open_button.pack(side="left")
        self.controls.extend((entry, self.browse_button))
        self.note(settings, "Only new JPEG, PNG and WebP files confirmed by Plezy move. "
                  "Older screenshots stay where they are.", gap=16)

        app.make(tk.Frame, settings, bg=c.rule, height=1).pack(fill="x", pady=16)
        editor.label(settings, "Plezy screenshot folder", bg=c.panel, size=11, bold=True).pack(anchor="w")
        self.source = self.note(settings, "Detected automatically while watching.", color=c.caption,
                                symbol="folder", gap=16)
        option = "start_screenshot_watching"
        self.startup = ttk.Checkbutton(settings, text="Start screenshot watching when Plezy launches",
                                       style="Panel.TCheckbutton", variable=editor.launch_vars[option],
                                       command=lambda: editor.save_launch_option(option))
        self.startup.pack(anchor="w", pady=(16, 0))

        app.make(tk.Frame, settings, bg=c.rule, height=1).pack(fill="x", pady=16)
        row = app.make(tk.Frame, settings, bg=c.panel)
        row.pack(fill="x")
        self.status = editor.label(row, "", bg=c.panel, size=11, bold=True)
        icon(self.status, app, "live")
        self.status.pack(side="left", padx=(0, 8))
        self.toggle = ttk.Button(row, style="Use.Accent.TButton", command=self.toggle_watch)
        icon(self.toggle, app, "live")
        self.toggle.pack(side="right")
        self.detail = self.note(settings, "", gap=8)
        self.warning = self.note(settings, "Files move to the destination. No copy stays in the source folder.",
                                 color=c.warn, gap=16, symbol="warn")

        editor.label(preview, "Destination preview", bg=c.panel, size=11, bold=True).pack(anchor="w")
        self.note(preview, "Example folders for confirmed captures", gap=16)
        tree = app.make(tk.Frame, preview, bg=c.input, padx=16, pady=14)
        tree.pack(fill="x", pady=(16, 0))
        self.preview_root = self.note(tree, "", surface=c.input, color=c.input_text, symbol="folder")
        children = app.make(tk.Frame, tree, bg=c.input)
        children.pack(fill="x", padx=(16, 0), pady=(8, 0))
        app.make(tk.Frame, children, bg=c.input_border, width=1).pack(side="left", fill="y", padx=(0, 16))
        for index, title in enumerate(("Garden Club", "Northern Skies", "Unsorted")):
            self.note(children, title, color=c.input_text, surface=c.input, symbol="folder",
                      gap=4 if index else 0)
        self.note(preview, "Unknown shows go to Unsorted. If a name is already taken, a number keeps both files.",
                  gap=16)
        self.destination.trace_add("write", self.update_destination)
        self.update_destination()

    def update_destination(self, *_):
        raw = self.destination.get()
        self.preview_root.configure(text=(Path(raw).name or raw) if raw.strip() else "Destination folder")
        self.update_open_button()

    def open_button_ready(self, ready):
        self.open_button.state(["!disabled" if ready else "disabled"])

    def get_destination(self):
        return self.destination.get()

    def set_destination(self, destination):
        self.destination.set(destination)

    def set_source(self, source):
        self.source.configure(text=source)

    @staticmethod
    def open_folder(path):
        open_folder(path)

    def open_error(self, message):
        theme_dialogs.showerror("Could not open folder", message, parent=self.editor.root)

    def browse(self):
        folder = filedialog.askdirectory(parent=self.editor.root, title="Move screenshots to", mustexist=True)
        if folder:
            self.destination.set(str(Path(folder)))

    def show(self, status, detail, role="information"):
        app = self.editor.appearance
        if role == "information" and self.watch is None:
            app.configure(self.status, text=status, bg=app.colors.panel, fg=app.colors.caption)
        else:
            app.configure_status(self.status, status, role, panel=True)
        self.detail.configure(text=detail)
        if detail and not self.detail.winfo_manager():
            self.detail.pack(fill="x", pady=(8, 0), before=self.warning)
        elif not detail:
            self.detail.pack_forget()
        enabled = self.watch is not None
        self.toggle.configure(text="Stop watching" if enabled else "Start watching")
        for widget in self.controls:
            widget.state(["disabled" if enabled else "!disabled"])
