# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Global bitrate controls for Auto Shaders."""
import tkinter as tk
from tkinter import ttk

from auto_shaders import BANDS, CHOICES, CUTOFFS, valid_rules
from presets import Conflict
from workbench import check_indicator, icon
import theme_dialogs


class ShaderView:
    def __init__(self, editor, page):
        self.editor = editor
        saved = editor.store.auto_shaders
        self.enabled = tk.BooleanVar(page, saved["enabled"])
        self.cutoffs = [tk.StringVar(page, str(saved[key])) for key in CUTOFFS]
        self.pickers = {}
        app, colors = editor.appearance, editor.colors
        body = app.make(tk.Frame, page, bg=colors.bg)
        body.pack(fill="both", expand=True)
        header = editor.page_tools["Auto Shaders"]
        self.toggle = self.checkbox(header, "Enable Auto Shaders")
        self.toggle.configure(style="Heading.App.TCheckbutton")
        check_indicator(self.toggle, app)
        self.toggle.pack(side="right")

        self.build_cutoffs(body)
        self.build_table(body, saved)
        note = editor.label(body, "Shader choices save automatically and apply to the next video. "
                            "Choose Off to remove processing or Keep Plezy setting to leave it alone.",
                            color=colors.muted)
        self.wrap(note)
        note.pack(fill="x", pady=10)

        app.make(tk.Frame, body, bg=colors.rule, height=1).pack(fill="x")
        playback = app.make(tk.Frame, body, bg=colors.bg)
        playback.pack(fill="x", pady=8)
        current = editor.label(playback, "Current playback", bold=True)
        icon(current, app, "monitor")
        current.pack(side="left")
        app.make(tk.Frame, playback, bg=colors.rule, width=1).pack(side="left", fill="y", padx=12, pady=2)
        self.status = editor.label(playback, "")
        self.wrap(self.status)
        self.status.pack(side="left", expand=True, fill="x")
        self.ranges()
        app.make(tk.Frame, body, bg=colors.rule, height=1).pack(fill="x")

        border = app.make(tk.Frame, body, bg=colors.rule, padx=1, pady=1)
        border.pack(fill="x", pady=(12, 0))
        panel = app.make(tk.Frame, border, bg=colors.panel, padx=12, pady=10)
        panel.pack(fill="x")
        warning = app.make(tk.Frame, panel, bg=colors.panel)
        warning.pack(fill="x")
        conflict = editor.label(warning, "Plezy’s remembered shader can conflict with Auto Shaders.",
                                bold=True, bg=colors.panel)
        icon(conflict, app, "warn")
        self.wrap(conflict)
        self.stop_saving = ttk.Button(warning, text="Set Plezy to Don’t save", style="Save.TButton",
                                      command=self.stop_remembering)
        self.stop_saving.pack(side="right", padx=(12, 0))
        conflict.pack(fill="x", expand=True, side="left")
        guidance = editor.label(panel, "In Plezy, choose Settings → Video Playback → Remember Player Changes → "
                                "Shader Preset → Don’t save. Close Plezy before changing that preference here.\n"
                                "Companion applies a shader once per video. The in-player shader selector may show a "
                                "different preset or Off. Later changes in Plezy take priority.",
                                bg=colors.panel, color=colors.muted)
        self.wrap(guidance)
        guidance.pack(fill="x", pady=(6, 0))

    @staticmethod
    def wrap(label):
        label.configure(justify="left", width=1)
        label.bind("<Configure>", lambda e: label.configure(
            wraplength=max(1, e.width - 6 - (label.icons.width() if hasattr(label, "icons") else 0))))

    def build_cutoffs(self, body):
        editor = self.editor
        form = editor.appearance.make(tk.Frame, body, bg=editor.colors.bg)
        form.pack(fill="x", pady=(0, 14))
        groups = []
        headings = ("Low limit", "Medium limit", "High limit")
        for key, variable, heading in zip(CUTOFFS, self.cutoffs, headings):
            group = editor.appearance.make(tk.Frame, form, bg=editor.colors.bg)
            group.pack(side="left", padx=(0, 24))
            label = editor.label(group, heading)
            label.grid(row=0, column=0, sticky="w", padx=(0, 8))
            field = ttk.Entry(group, name=key, width=7, textvariable=variable, justify="right",
                              font=editor.appearance.typeface(fixed=True))
            field.grid(row=0, column=1, sticky="w")
            field.bind("<Return>", lambda _: self.save())
            unit = editor.label(group, "Mbps", size=9, color=editor.colors.muted)
            unit.grid(row=0, column=2, padx=(8, 0))
            groups.append((label, field, unit))
        self.save_button = ttk.Button(form, text="Save cutoffs", style="Use.Accent.TButton", command=self.save)
        icon(self.save_button, editor.appearance, "save")
        self.save_button.pack(side="right")

        def fit(_):
            if not form.winfo_exists() or not form.winfo_ismapped():
                return
            # Use the viewport width so zoomed controls can shrink the page again.
            needed = sum(40 + sum(w.winfo_reqwidth() for w in group) for group in groups)
            available = editor.viewport.canvas.winfo_width() - 2 * editor.margin
            stacked = needed + self.save_button.winfo_reqwidth() > available
            if groups[0][1].grid_info()["row"] != int(stacked):
                for label, field, unit in groups:
                    label.grid_configure(columnspan=2 if stacked else 1)
                    field.grid_configure(row=int(stacked), column=int(not stacked))
                    unit.grid_configure(row=int(stacked), column=1 if stacked else 2)

        form.bind("<Configure>", fit)
        form.bind("<Map>", fit)
        editor.viewport.canvas.bind("<Configure>", fit, add="+")

    def build_table(self, body, saved):
        editor = self.editor
        app, c = editor.appearance, editor.colors
        table = app.make(tk.Frame, body, bg=c.rule, padx=1, pady=1)
        table.pack(fill="x")
        self.labels = []
        self.rows = {}
        self.active_band = None

        def add_row(bg, first=False):
            row = app.make(tk.Frame, table, bg=bg, padx=14, pady=8)
            row.pack(fill="x", pady=(0 if first else 1, 0))
            for i, weight in enumerate((23, 33, 44)):
                row.columnconfigure(i, weight=weight, uniform="bands")
            return row

        header = add_row(c.tint, first=True)
        for column, heading in enumerate(("Band", "Average bitrate", "Shader preset")):
            label = editor.label(header, heading, bg=c.tint, color=c.tint_text, size=9, bold=True)
            label.grid(row=0, column=column, sticky="w")
        for band, name in BANDS.items():
            row = add_row(c.bg)
            title = editor.label(row, name, bold=True)
            title.grid(row=0, column=0, sticky="w")
            label = editor.label(row, "")
            self.wrap(label)
            label.grid(row=0, column=1, sticky="ew", padx=(0, 6))
            self.labels.append(label)
            self.rows[band] = (row, title, label)
            picker = ttk.Combobox(row, name=band, values=CHOICES, width=14, font=app.typeface(), state="readonly")
            picker.set(saved[band])
            picker.grid(row=0, column=2, sticky="ew")
            picker.bind("<<ComboboxSelected>>", lambda _, key=band: self.select(key))
            self.pickers[band] = picker

    def highlight(self, band):
        if self.active_band == band:
            return
        app, c = self.editor.appearance, self.editor.colors
        self.active_band = band
        for key, (row, title, label) in self.rows.items():
            active = key == band
            bg, fg = (c.highlight, c.highlight_text) if active else (c.bg, c.text)
            app.configure(row, bg=bg)
            app.configure(title, bg=bg, fg=fg, text=BANDS[key] + ("   ✓" if active else ""))
            app.configure(label, bg=bg, fg=fg)

    def checkbox(self, parent, label):
        return ttk.Checkbutton(parent, text=label, style="App.TCheckbutton", variable=self.enabled,
                               command=lambda: self.switch(parent.winfo_toplevel()))

    def stop_remembering(self):
        try:
            changed = self.editor.store.stop_remembering_shaders()
        except Conflict as error:
            theme_dialogs.showerror("Plezy shader setting", str(error), parent=self.editor.root)
        except (ValueError, OSError):
            theme_dialogs.showerror("Plezy shader setting", "Could not confirm the change. Check Shader Preset "
                                    "in Plezy under Video Playback → Remember Player Changes.", parent=self.editor.root)
        else:
            message = ("Plezy’s Shader Preset is now set to Don’t save." if changed else
                       "Plezy’s Shader Preset is already set to Don’t save.")
            theme_dialogs.showinfo("Plezy shader setting", message, parent=self.editor.root)

    def ranges(self):
        rules = self.editor.store.auto_shaders
        lower, upper, gigas = (str(rules[k]).removesuffix(".0") for k in CUTOFFS)
        for label, text in zip(self.labels, (f"Below {lower} Mbps", f"{lower} to {upper} Mbps",
                                             f"Over {upper} through {gigas} Mbps", f"Above {gigas} Mbps")):
            label.configure(text=text)

    def persist(self, changes, owner=None):
        try:
            self.editor.store.save_auto_shaders(changes)
        except OSError:
            theme_dialogs.showerror("Auto Shaders", "Could not save. Your previous settings are unchanged.",
                                    parent=owner or self.editor.root)
            return False
        self.ranges()
        return True

    def select(self, band):
        picker = self.pickers[band]
        if not self.persist({band: picker.get()}):
            picker.set(self.editor.store.auto_shaders[band])

    def switch(self, owner):
        ok = self.save(owner) if self.enabled.get() else self.persist({"enabled": False}, owner)
        if not ok:
            self.enabled.set(self.editor.store.auto_shaders["enabled"])
        else:
            self.editor.poll_live()
            self.editor.update_status()

    def save(self, owner=None):
        rules = self.editor.store.auto_shaders
        try:
            rules["enabled"] = self.enabled.get()
            for key, field in zip(CUTOFFS, self.cutoffs):
                if field.get() != str(rules[key]):
                    rules[key] = float(field.get())
        except ValueError:
            return self.invalid(owner)
        return self.persist(rules, owner) if valid_rules(rules) else self.invalid(owner)

    def invalid(self, owner):
        theme_dialogs.showerror("Check bitrate cutoffs",
                                "Enter three positive numbers in increasing order from left to right.",
                                parent=owner or self.editor.root)
        return False

    def refresh(self, live):
        band = None
        if not self.enabled.get():
            text = "Auto Shaders is off."
        elif not live:
            text = "Enable live switching and restart Plezy to connect."
        elif not self.editor.playing_video:
            text = "Waiting for playback."
        else:
            text, band = self.editor.shader_readout
        self.highlight(band)
        self.status.configure(text=text)
