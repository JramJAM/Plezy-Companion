# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Screenshot Sorter controls and worker lifetime."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from capture_files import RecoveryRequired
from desktop import open_folder
from organizer import Watcher
import theme_dialogs


class OrganizerView:
    def __init__(self, editor, page):
        self.editor = editor
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.opener = ThreadPoolExecutor(max_workers=1)
        self.open_job = None
        self.watch = self.job = None
        self.automatic = False
        self.controls = []
        saved = editor.store.organizer
        self.destination = tk.StringVar(page, saved.get("destination", ""))
        self.build(page)
        self.update_startup_hint()

    def update_startup_hint(self):
        if self.watch:
            return
        if self.editor.store.launch_options.get("start_screenshot_watching"):
            if not self.destination.get():
                self.show("Choose a destination", "Select a folder and start watching once to save it.", "warn")
                return
            detail = "Watching will start the next time Plezy launches."
        else:
            detail = "To start automatically when Plezy launches, use Startup options."
        self.show("Watching is off", detail)

    def player_started(self):
        if self.editor.store.launch_options.get("start_screenshot_watching") and not self.watch:
            if self.destination.get():
                self.start(automatic=True)
            else:
                self.update_startup_hint()

    def player_closed(self):
        if self.automatic:
            self.stop()
            self.update_startup_hint()

    def build(self, page):
        editor = self.editor
        app, c = editor.appearance, editor.colors
        body = app.make(tk.Frame, page, bg=c.bg)
        body.pack(fill="both", expand=True)

        def note(text, *, gap=0, muted=False):
            label = editor.label(body, text, size=12, color=c.muted if muted else c.text)
            label.configure(justify="left", width=1)
            label.pack(fill="x", pady=(gap, 0))
            label.bind("<Configure>", lambda e: label.configure(wraplength=max(1, e.width - 6)))
            return label

        note("Move new screenshots into a folder for each show. Existing files stay where they are. "
             "Screenshots from unknown shows go to Unsorted.")
        editor.label(body, "Move screenshots to", size=15, bold=True, color=c.heading).pack(anchor="w", pady=(24, 18))
        row = app.make(tk.Frame, body, bg=c.bg)
        row.pack(fill="x")
        entry = ttk.Entry(row, textvariable=self.destination, width=12)
        entry.pack(side="left", expand=True, fill="both")
        self.browse_button = ttk.Button(row, text="Browse…", style="Save.TButton", command=self.browse)
        self.browse_button.pack(side="left", padx=(12, 0), ipady=2)
        self.open_button = ttk.Button(row, text="Open Folder", style="Save.TButton", command=self.open_destination)
        self.open_button.pack(side="left", padx=(10, 0), ipady=2)
        self.controls.extend((entry, self.browse_button))
        self.destination.trace_add("write", self.update_open_button)
        self.update_open_button()

        editor.label(body, "Plezy screenshot folder", size=15, bold=True, color=c.heading).pack(anchor="w", pady=(30, 10))
        self.source = note("Detected automatically while watching.")
        note("Enable live switching and keep a video open so Plezy can confirm each screenshot. "
             "Companion follows folder changes.", gap=20)
        app.make(tk.Frame, body, bg=c.rule, height=1).pack(fill="x", pady=29)
        row = app.make(tk.Frame, body, bg=c.bg)
        row.pack(fill="x")
        self.indicator = editor.label(row, "", size=20, color=c.accent)
        self.indicator.pack(side="left")
        self.status = editor.label(row, "", size=15, bold=True)
        self.status.pack(side="left", padx=(10, 32))
        self.toggle = ttk.Button(row, style="Watch.Accent.TButton", command=self.toggle_watch)
        self.toggle.pack(side="left", ipadx=14, ipady=4)
        self.detail = note("", gap=26, muted=True)

    def update_open_button(self, *_):
        ready = self.destination.get().strip() and self.open_job is None
        self.open_button.state(["!disabled" if ready else "disabled"])

    def browse(self):
        folder = filedialog.askdirectory(parent=self.editor.root, title="Move screenshots to", mustexist=True)
        if folder:
            self.destination.set(str(Path(folder)))

    def open_destination(self):
        self.open_button.state(["disabled"])
        task = self.opener.submit(open_folder, self.destination.get())

        def finish():
            if not task.done():
                self.open_job = self.editor.root.after(75, finish)
                return
            self.open_job = None
            self.update_open_button()
            try:
                task.result()
            except (ValueError, OSError) as error:
                message = (str(error) if isinstance(error, ValueError) else
                           "Check folder access and that a file manager is available, then try again.")
                theme_dialogs.showerror("Could not open folder", message, parent=self.editor.root)

        self.open_job = self.editor.root.after(75, finish)

    def show(self, status, detail, role="information"):
        self.editor.appearance.configure_status(self.status, status, role)
        self.detail.configure(text=detail)
        enabled = self.watch is not None
        self.indicator.configure(text="●" if enabled else "○")
        self.toggle.configure(text="Stop watching" if enabled else "Start watching")
        for widget in self.controls:
            widget.state(["disabled" if enabled else "!disabled"])

    def toggle_watch(self):
        if not self.watch:
            self.start()
            return
        self.stop()
        self.update_startup_hint()

    def start(self, *, automatic=False):
        if self.watch:
            return
        self.automatic = automatic
        self.watch = Watcher(self.destination.get(), self.editor.player)
        self.show("Checking destination…", "")
        self.task = self.pool.submit(self.watch.start)
        self.wait(starting=True)

    def wait(self, starting=False):
        self.job = None
        if not self.task.done():
            self.job = self.editor.root.after(75, self.wait, starting)
            return
        try:
            detail = self.task.result()
            if starting:
                destination = str(self.watch.destination)
                self.editor.store.save_organizer(destination=destination)
                self.destination.set(destination)
                self.scan()
                return
        except Exception as error:
            self.stop()
            message = "Check the destination and settings access, then start watching again."
            if isinstance(error, RecoveryRequired) or (isinstance(error, ValueError) and starting):
                message = str(error)
            self.show("Watching paused", message, "error")
            return
        source = self.watch.source
        self.source.configure(text=str(source) if source else "Waiting for Plezy…")
        warning = detail.startswith(("Could not", "Stop watching"))
        status = f"Watching  ·  {self.watch.count} moved" if source else "Waiting for Plezy"
        self.show(status, detail, "warn" if warning else "success" if source else "information")
        self.job = self.editor.root.after(750, self.scan)

    def scan(self):
        self.job = None
        editor = self.editor
        self.task = self.pool.submit(self.watch.scan, frozenset(editor.pids), editor.playing_video,
                                     editor.video_sample)
        self.wait()

    def stop(self):
        self.automatic = False
        if self.watch:
            self.watch.stopped.set()
            self.pool.submit(self.watch.close)
            self.source.configure(text="Detected automatically while watching.")
            self.watch = None
        if self.job is not None:
            self.editor.root.after_cancel(self.job)
            self.job = None

    def close(self):
        if self.open_job is not None:
            self.editor.root.after_cancel(self.open_job)
        self.opener.shutdown(wait=False, cancel_futures=True)
        self.stop()
        self.pool.shutdown(wait=False)
