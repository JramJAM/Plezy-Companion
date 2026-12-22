# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Global bitrate controls for Auto Shaders."""
import tkinter as tk
from tkinter import ttk

from auto_shaders import BANDS, CHOICES, CUTOFFS, valid_rules
from presets import Conflict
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
        body.pack(fill="both", expand=True, padx=36, pady=16)
        header = app.make(tk.Frame, body, bg=colors.bg)
        header.pack(fill="x")
        editor.label(header, "Auto Shaders", size=21, bold=True).pack(side="left")
        self.toggle = self.checkbox(header, "Enable Auto Shaders")
        self.toggle.pack(side="left", padx=24)

        def note(text):
            label = editor.label(body, text, color=colors.muted)
            label.configure(justify="left", width=1)
            label.pack(fill="x", pady=(3, 6))
            label.bind("<Configure>", lambda e: label.configure(wraplength=max(240, e.width - 6)))
            return label

        note("Companion chooses once per video, including autoplay episodes. Its choice overrides Plezy’s "
             "remembered shader for this playback. Later changes in Plezy take priority.")
        note("Auto Shaders applies presets directly to the video. Plezy’s in-player shader selector may still "
             "show a different preset or Off while the effect is active.")
        warning = app.make(tk.Frame, body, bg=colors.bg)
        warning.pack(fill="x", pady=(4, 0))
        editor.label(warning, "Warning — Plezy’s remembered shader can conflict with Auto Shaders",
                     bold=True).pack(side="left")
        self.stop_saving = ttk.Button(warning, text="Set Plezy to Don’t save", command=self.stop_remembering)
        self.stop_saving.pack(side="left", padx=16)
        note("In Plezy, go to Settings → Video Playback → Remember Player Changes → Shader Preset → Don’t save. "
             "Or close Plezy and use the button above. Enabling Auto Shaders alone leaves this setting unchanged.")
        form = app.make(tk.Frame, body, bg=colors.bg)
        form.pack(fill="x", pady=(5, 0))
        for column, heading in enumerate(("Low limit (Mbps)", "Medium limit (Mbps)", "High limit (Mbps)")):
            editor.label(form, heading, bold=True).grid(row=0, column=column, sticky="w", padx=(0, 20))
            field = ttk.Entry(form, name=CUTOFFS[column], width=16, textvariable=self.cutoffs[column])
            field.grid(row=1, column=column, sticky="ew", padx=(0, 20), pady=(5, 16))
            field.bind("<Return>", lambda _: self.save())
        self.save_button = ttk.Button(form, text="Save cutoffs", command=self.save)
        self.save_button.grid(row=1, column=3, sticky="w", pady=(5, 16))
        table = app.make(tk.Frame, body, bg=colors.strong, padx=1, pady=1)
        table.pack(fill="x", pady=(6, 8))
        table.columnconfigure(0, weight=1)
        self.labels = []
        for i, band in enumerate(BANDS):
            bg = colors.row_background(i)
            row = app.make(tk.Frame, table, bg=bg, padx=14, pady=7)
            row.grid(row=i, column=0, sticky="ew", pady=(int(i > 0), 0))
            row.columnconfigure(1, weight=1)
            title = editor.label(row, BANDS[band], bg=bg, bold=True)
            title.configure(width=9)
            title.grid(row=0, column=0, sticky="w")
            label = editor.label(row, "", bg=bg)
            label.grid(row=0, column=1, sticky="w", padx=(6, 18))
            self.labels.append(label)
            picker = ttk.Combobox(row, name=band, values=CHOICES, width=34, state="readonly")
            picker.set(saved[band])
            picker.grid(row=0, column=2, sticky="e")
            picker.bind("<<ComboboxSelected>>", lambda _, key=band: self.select(key))
            self.pickers[band] = picker
        note("Shader choices save automatically. Changes apply to the next video. "
             "Choose Off to remove processing or Keep Plezy setting to leave a range alone.")
        editor.label(body, "Current playback", bold=True).pack(anchor="w", pady=(10, 0))
        self.status = note("")
        self.ranges()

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
        for label, text in zip(self.labels, (f"Below {lower} Mbps", f"{lower} to {upper} Mbps, inclusive",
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
        if not self.enabled.get():
            text = "Auto Shaders is off."
        elif not live:
            text = "Enable live switching below and restart Plezy to connect."
        elif not self.editor.playing_video:
            text = "Waiting for playback."
        else:
            text = self.editor.player.shaders.status
        self.status.configure(text=text)
