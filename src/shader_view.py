# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Global bitrate controls for Auto Shaders."""
from fractions import Fraction
import tkinter as tk
from tkinter import ttk

from auto_shaders import BANDS, CHOICES, CUTOFFS, band_for
from module_settings import shader_ranges, shader_rules, shader_status
from presets import Conflict
from workbench import check_indicator, icon, inspector_panes
import theme_dialogs


class ShaderView:
    def __init__(self, editor, page):
        self.editor = editor
        saved = editor.store.auto_shaders
        self.enabled = tk.BooleanVar(page, saved["enabled"])
        self.cutoffs = [tk.StringVar(page, str(saved[key])) for key in CUTOFFS]
        self.pickers = {}
        app, colors = editor.appearance, editor.colors
        body, panel = inspector_panes(editor, page, stack_at=50)
        header = app.make(tk.Frame, body, bg=colors.bg, padx=16, pady=12)
        header.pack(fill="x")
        editor.label(header, "Shader rules", bold=True, size=12).pack(side="left")
        self.toggle = self.checkbox(header, "Enable Auto Shaders")
        self.toggle.configure(style="Heading.App.TCheckbutton")
        check_indicator(self.toggle, app)
        self.toggle.pack(side="right")
        self.build_table(body, saved)

        playback = app.make(tk.Frame, body, bg=colors.bg)
        playback.pack(fill="x", padx=16, pady=16)
        current = editor.label(playback, "Current playback", bold=True)
        icon(current, app, "monitor")
        current.pack(side="left")
        self.status = editor.label(playback, "")
        self.wrap(self.status)
        self.status.configure(anchor="e", justify="right")
        self.status.pack(side="left", expand=True, fill="x", padx=(12, 0))
        self.rate = None
        self.chart = app.make(tk.Canvas, body, bg=colors.bg, width=1, height=1,
                              highlightthickness=0, takefocus=False)
        self.chart.pack(fill="x", padx=16)
        self.chart.bind("<Configure>", self.draw_bitrate)
        editor.root.bind("<<AppearanceChanged>>", self.draw_bitrate, add="+")
        self.ranges()
        note = editor.label(body, "Shader choices save automatically and apply to the next video. "
                            "Choose Off to remove processing or Keep Plezy setting to leave it alone.",
                            color=colors.muted)
        self.wrap(note)
        note.pack(side="bottom", fill="x", padx=16, pady=16)

        self.build_cutoffs(panel)
        app.make(tk.Frame, panel, bg=colors.rule, height=1).pack(fill="x", pady=18)
        warning = app.make(tk.Frame, panel, bg=colors.panel)
        warning.pack(fill="x")
        conflict = editor.label(warning, "Possible shader conflict", bold=True, bg=colors.panel)
        icon(conflict, app, "warn")
        conflict.pack(anchor="w")
        guidance = editor.label(warning, "Plezy can override automatic rules. In Plezy, choose Settings → "
                                "Video Playback → Remember Player Changes → Shader Preset → Don’t save. "
                                "Close Plezy before changing that preference here.",
                                bg=colors.panel, color=colors.muted)
        self.wrap(guidance)
        guidance.pack(fill="x", pady=12)
        self.stop_saving = ttk.Button(warning, text="Set Plezy to Don’t save", style="Save.TButton",
                                      command=self.stop_remembering)
        self.stop_saving.pack(fill="x")
        reminder = editor.label(panel, "Companion applies a shader once per video. The in-player shader selector "
                                "may show a different preset or Off. Later changes in Plezy take priority.",
                                bg=colors.panel, color=colors.muted)
        self.wrap(reminder)
        reminder.pack(fill="x", pady=(12, 0))

    def wrap(self, label):
        label.configure(justify="left", width=1)

        def resize(event):
            width = max(1, event.width - 6)
            if width != int(label["wraplength"]):
                label.configure(wraplength=width)
                # A constrained label can gain lines without resizing its parent.
                label.update_idletasks()
                self.editor.viewport.schedule()

        label.bind("<Configure>", resize)

    def build_cutoffs(self, panel):
        editor = self.editor
        app, c = editor.appearance, editor.colors
        editor.label(panel, "Bitrate cutoffs", bold=True, bg=c.panel, size=11).pack(anchor="w")
        form = app.make(tk.Frame, panel, bg=c.panel)
        form.pack(fill="x", pady=10)
        form.columnconfigure(0, weight=1)
        for i, (key, variable, heading) in enumerate(zip(CUTOFFS, self.cutoffs, ("Low", "Medium", "High"))):
            label = editor.label(form, heading + " limit", bg=c.panel)
            label.grid(row=i, column=0, sticky="w", padx=(0, 8))
            field = ttk.Entry(form, name=key, width=7, textvariable=variable, justify="right",
                              font=app.typeface(fixed=True))
            field.grid(row=i, column=1, pady=6)
            field.bind("<Return>", lambda _: self.save())
            unit = editor.label(form, "Mbps", size=9, color=c.muted, bg=c.panel)
            unit.grid(row=i, column=2, padx=(8, 0))
        self.save_button = ttk.Button(panel, text="Save cutoffs", style="Use.Accent.TButton", command=self.save)
        icon(self.save_button, app, "save")
        self.save_button.pack(anchor="e")

    def draw_bitrate(self, event=None):
        """Show the measured rate against saved thresholds, independent of unsaved edits."""
        chart, c = self.chart, self.editor.colors
        font = self.editor.appearance.typeface(9)
        height = font.metrics("linespace")
        chart.configure(height=height * 3)
        chart.delete("all")
        width = chart.winfo_width()
        if width < 2 * height:
            return
        rules = self.editor.store.auto_shaders
        limits = [rules[key] for key in CUTOFFS]
        # Leave a quarter of the track for Gigas unless playback needs more.
        maximum = max(Fraction(limits[-1]) * 4 / 3, Fraction(self.rate or 0))
        left, right = height // 2, width - height // 2

        def position(rate):
            return left + round((right - left) * Fraction(rate) / maximum)

        ticks = [position(limit) for limit in limits]
        y = height
        chart.fade_fills = {role: role for role in ("strong", "muted", "accent", "success")}
        chart.create_line(left, y, right, y, fill=c.strong, width=4, tags="strong")
        if self.rate is not None:
            # A cutoff may have changed since the current video's one-time decision.
            index = list(BANDS).index(band_for(self.rate, rules))
            bounds = [left, *ticks, right]
            chart.create_line(bounds[index], y, bounds[index + 1], y, fill=c.accent, width=4, tags="accent")
        end = 0
        for tick, value in zip(ticks, limits):
            chart.create_line(tick, y - 6, tick, y + 6, fill=c.accent, width=2, tags="accent")
            label = str(value).removesuffix(".0") + " Mbps"
            half = font.measure(label) // 2 + 5
            if tick - half >= end and tick + half < width:
                chart.create_text(tick, y + 10, text=label, font=font, anchor="n", fill=c.muted, tags="muted")
                end = tick + half
        if self.rate is not None:
            x = position(self.rate)
            chart.create_oval(x - 6, y - 6, x + 6, y + 6, fill=c.success, outline=c.bg,
                              width=2, tags=("success", "rate"))

    def build_table(self, body, saved):
        editor = self.editor
        app, c = editor.appearance, editor.colors
        table = app.make(tk.Frame, body, bg=c.rule, padx=1, pady=1)
        table.pack(fill="x")
        self.labels = []
        self.rows = {}
        self.active_band = None

        def add_row(bg, first=False):
            row = app.make(tk.Frame, table, bg=bg, padx=16, pady=8 if first else 15)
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
        for label, text in zip(self.labels, shader_ranges(self.editor.store.auto_shaders)):
            label.configure(text=text)
        self.draw_bitrate()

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
        try:
            rules = shader_rules(self.editor.store.auto_shaders, self.enabled.get(),
                                 (field.get() for field in self.cutoffs))
        except ValueError:
            return self.invalid(owner)
        return self.persist(rules, owner)

    def invalid(self, owner):
        theme_dialogs.showerror("Check bitrate cutoffs",
                                "Enter three positive numbers in increasing order from low to high.",
                                parent=owner or self.editor.root)
        return False

    def refresh(self, live):
        text, band = shader_status(self.editor, self.enabled.get(), live)
        self.highlight(band)
        rate = self.editor.shader_rate if band else None
        if self.rate != rate:
            self.rate = rate
            self.draw_bitrate()
        self.status.configure(text=text)
