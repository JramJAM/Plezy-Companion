# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Global bitrate controls for Auto Shaders."""
import tkinter as tk
from tkinter import ttk

from auto_shaders import BANDS, CHOICES, CUTOFFS, valid_rules
from presets import Conflict
from workbench import check_indicator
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
        header = app.make(tk.Frame, body, bg=colors.bg)
        header.pack(fill="x")
        self.toggle = self.checkbox(header, "Enable Auto Shaders")
        self.toggle.configure(style="Heading.App.TCheckbutton")
        check_indicator(self.toggle, app)
        self.toggle.pack(side="left")

        def note(text, *, indent=0, gap=6):
            label = editor.label(body, text, color=colors.muted)
            self.wrap(label)
            label.pack(fill="x", padx=(indent, 0), pady=(gap, 0))

        note("Choose a shader once per video based on bitrate.", indent=31, gap=1)
        self.build_cutoffs(body)
        self.build_table(body, saved)
        note("Shader choices save automatically and apply to the next video.", gap=12)
        playback = app.make(tk.Frame, body, bg=colors.bg)
        playback.pack(fill="x", pady=(16, 0))
        editor.label(playback, "Current playback", size=13, bold=True, color=colors.heading).pack(side="left")
        self.status = editor.label(playback, "", size=12)
        self.wrap(self.status)
        self.status.pack(side="left", expand=True, fill="x", padx=(18, 0))
        self.ranges()

        app.make(tk.Frame, body, bg=colors.rule, height=1).pack(fill="x", pady=(22, 12))
        warning = app.make(tk.Frame, body, bg=colors.bg)
        warning.pack(fill="x")
        conflict = editor.label(warning, "Warning — Plezy’s remembered shader can conflict with Auto Shaders",
                                bold=True, color=colors.warn)
        self.wrap(conflict)
        self.stop_saving = ttk.Button(warning, text="Set Plezy to Don’t save", command=self.stop_remembering)
        self.stop_saving.pack(side="right", padx=(12, 0))
        conflict.pack(fill="x", expand=True, side="left")
        note("In Plezy, go to Settings → Video Playback → Remember Player Changes → Shader Preset → Don’t save. "
             "Or close Plezy and use the button above. Enabling Auto Shaders alone leaves this setting unchanged.")
        note("Companion chooses once per video, including autoplay episodes. Its choice overrides Plezy’s "
             "remembered shader for this playback. Later changes in Plezy take priority.")
        note("Auto Shaders applies presets directly to the video. Plezy’s in-player shader selector may still "
             "show a different preset or Off while the effect is active.")
        note("Choose Off to remove processing or Keep Plezy setting to leave a range alone.")

    @staticmethod
    def wrap(label):
        label.configure(justify="left", width=1)
        label.bind("<Configure>", lambda e: label.configure(wraplength=max(1, e.width - 6)))

    def build_cutoffs(self, body):
        editor = self.editor
        form = editor.appearance.make(tk.Frame, body, bg=editor.colors.bg)
        form.pack(fill="x", pady=21)
        pairs = []
        for column, heading in enumerate(("Low limit (Mbps)", "Medium limit (Mbps)", "High limit (Mbps)")):
            form.columnconfigure(column, weight=1)
            group = editor.appearance.make(tk.Frame, form, bg=editor.colors.bg)
            group.grid(row=0, column=column, sticky="w", padx=(0, 10))
            label = editor.label(group, heading, size=11, bold=True, color=editor.colors.heading)
            label.grid(row=0, column=0, sticky="w", padx=(0, 6))
            field = ttk.Entry(group, name=CUTOFFS[column], width=5, textvariable=self.cutoffs[column])
            field.grid(row=1, column=0, sticky="ew")
            field.bind("<Return>", lambda _: self.save())
            pairs.append((label, field))
        self.save_button = ttk.Button(form, text="Save cutoffs", style="Use.Accent.TButton", command=self.save)
        self.save_button.grid(row=0, column=3, sticky="s")

        def fit(_):
            if not form.winfo_exists() or not form.winfo_ismapped():
                return
            view = editor.viewport
            # Use the symmetric page inset, independent of the form's requested width.
            inset = form.winfo_rootx() - view.body.winfo_rootx()
            available = view.canvas.winfo_width() - 2 * inset
            needed = sum(label.winfo_reqwidth() + field.winfo_reqwidth() + 16 for label, field in pairs)
            stacked = needed + self.save_button.winfo_reqwidth() > available
            if pairs[0][1].grid_info()["row"] != int(stacked):
                for _, field in pairs:
                    field.grid_configure(row=int(stacked), column=int(not stacked))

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
            row = app.make(tk.Frame, table, bg=bg, padx=14, pady=9)
            row.pack(fill="x", pady=(0 if first else 1, 0))
            for i, weight in enumerate((18, 34, 48)):
                row.columnconfigure(i, weight=weight, uniform="bands")
            return row

        header = add_row(c.tint, first=True)
        for column, heading in enumerate(("Band", "Bitrate", "Shader preset")):
            label = editor.label(header, heading, bg=c.tint, color=c.tint_text, size=12, bold=True)
            label.grid(row=0, column=column, sticky="w")
        for band, name in BANDS.items():
            row = add_row(c.bg)
            title = editor.label(row, name, size=11, bold=True)
            title.grid(row=0, column=0, sticky="w")
            label = editor.label(row, "", size=11)
            self.wrap(label)
            label.grid(row=0, column=1, sticky="ew", padx=(0, 6))
            self.labels.append(label)
            self.rows[band] = (row, title, label)
            picker = ttk.Combobox(row, name=band, values=CHOICES, width=14, font=app.typeface(11), state="readonly")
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
            app.configure(title, bg=bg, fg=fg, text=BANDS[key] + (" ✓" if active else ""))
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
