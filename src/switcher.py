# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Floating preset controls and shortcut capture."""
import tkinter as tk
from tkinter import ttk

from presets import MAX_SWITCHER_OPACITY, MIN_SWITCHER_OPACITY
import theme_dialogs as messagebox
from viewport import Viewport
from workbench import check_indicator, icon, line_mask, put_mask
from desktop import (
    ALT_OR_SUPER, MODIFIER_KEYS, RESERVED_HOTKEYS, SHORTCUT_SCOPE, WINDOWS,
    KeyboardShortcut, bind_close, native_wayland, recorded_key,
)


class ComparisonKeyRecorder:
    @property
    def colors(self):
        return self.switcher.colors

    def __init__(self, switcher, current):
        self.switcher = switcher
        self.appearance = switcher.appearance
        self.candidate = None
        self.modifier = None
        self.listening = True
        self.window = window = self.appearance.make(tk.Toplevel, switcher.window, bg=self.colors.bg)
        window.withdraw()
        window.title(f"A/B {SHORTCUT_SCOPE.lower()} key · {switcher.editor.root.title()}")
        window.transient(switcher.window)
        window.resizable(False, False)
        bind_close(window, lambda: switcher.finish_key_recorder(False))
        self.viewport = Viewport(window, self.appearance, fit=True)
        area = self.appearance.make(tk.Frame, self.viewport.body, bg=self.colors.bg)
        area.pack(fill="both", padx=16, pady=12)
        label = switcher.editor.label
        label(area, "Press a key or shortcut", size=11, bold=True).pack(fill="x")
        self.field = self.appearance.make(tk.Frame, area, bg=self.colors.input, takefocus=True,
                                          highlightbackground=self.colors.input_border,
                                          highlightcolor=self.colors.focus, highlightthickness=2)
        self.field.pack(fill="x", pady=(8, 6))
        self.keys = self.appearance.make(tk.Frame, self.field, bg=self.colors.input)
        self.keys.pack(padx=8, pady=8)
        self.keys.bind("<Button-1>", self.restart)
        self.draw_keys()
        self.field.bind("<KeyPress>", self.press)
        window.bind("<Escape>", lambda _: switcher.finish_key_recorder(False))
        self.field.bind("<KeyRelease>", self.release)
        self.field.bind("<Button-1>", self.restart)
        self.hint = label(area, "", color=self.colors.muted, size=9)
        self.hint.configure(wraplength=360, justify="left")
        self.hint.pack(fill="x", pady=(0, 14))
        self.hint.configure(text=f"Current key  ·  {current.label if current else 'Off'}")

        self.record_navigation = tk.BooleanVar(window)
        ttk.Checkbutton(area, text="Record Tab or Esc as a shortcut", variable=self.record_navigation,
                        style="App.TCheckbutton", command=lambda: self.restart(None)).pack(anchor="w", pady=(0, 6))
        self.appearance.make(tk.Frame, area, height=1, bg=self.colors.border).pack(fill="x", pady=(4, 10))
        actions = self.appearance.make(tk.Frame, area, bg=self.colors.bg)
        actions.pack(fill="x")
        off = ttk.Button(actions, text="Turn off", command=lambda: switcher.finish_key_recorder(True),
                         style="Save.TButton")
        off.pack(side="left", padx=(0, 6))
        if current is None:
            off.state(["disabled"])
        self.save = ttk.Button(actions, text="Save key", style="Use.Accent.TButton", state="disabled",
                               command=lambda: switcher.finish_key_recorder(True, self.candidate))
        self.save.pack(side="right")
        ttk.Button(actions, text="Cancel", style="Save.TButton", command=lambda: switcher.finish_key_recorder(False)).pack(
            side="right", padx=(0, 6))

    def draw_keys(self):
        for child in self.keys.winfo_children():
            child.destroy()
        if self.candidate is None:
            parts = ["Listening…"]
        else:
            # Some desktop keys have a literal plus sign in their name.
            parts = self.candidate.label.split("+")
            if "" in parts:
                parts = [self.candidate.label]
        for index, part in enumerate(parts):
            if index:
                plus = self.appearance.make(tk.Label, self.keys, text="+", font=self.appearance.typeface(12),
                                            fg=self.colors.input_text, bg=self.colors.input)
                plus.pack(side="left", padx=5)
                plus.bind("<Button-1>", self.restart)
            cap = self.appearance.make(tk.Label, self.keys, text=part, font=self.appearance.typeface(13, bold=True),
                                       bg=self.colors.input, fg=self.colors.input_text, padx=9, pady=5,
                                       width=0 if self.candidate else 24,
                                       highlightthickness=1 if self.candidate else 0,
                                       highlightbackground=self.colors.input_border)
            cap.pack(side="left")
            cap.bind("<Button-1>", self.restart)

    def open(self):
        self.window.deiconify()
        self.window.wait_visibility()
        self.window.grab_set()
        self.field.focus_force()

    def restart(self, _event):
        self.candidate = self.modifier = None
        self.listening = True
        self.draw_keys()
        self.appearance.configure(self.hint, text="Press the key you want to use.", fg=self.colors.muted)
        self.save.state(["disabled"])
        self.field.focus_set()

    def press(self, event):
        if not self.listening:
            if event.keysym in ("space", "Return"):
                self.restart(event)
                return "break"
            return None
        if (event.keysym in ("Tab", "ISO_Left_Tab", "Escape") and not self.record_navigation.get()
                and not event.state & (0x4 | ALT_OR_SUPER)):
            self.modifier = None
            return None
        key, modifiers = recorded_key(event)
        if key is None:
            return "break"
        if modifier := MODIFIER_KEYS.get(key):
            self.modifier = KeyboardShortcut(key, modifier) if not modifiers & ~modifier else None
        else:
            self.modifier = None
            self.capture(KeyboardShortcut(key, modifiers))
        return "break"

    def release(self, event):
        if self.listening and self.modifier and self.modifier.key == recorded_key(event)[0]:
            self.capture(self.modifier)
            self.modifier = None
            return "break"
        return None

    def capture(self, key):
        if key.key in RESERVED_HOTKEYS:
            self.appearance.configure(self.hint, text=f"{key.label} is reserved. Press a different key.", fg=self.colors.warn)
            return
        self.candidate = key
        self.listening = False
        self.draw_keys()
        self.appearance.configure(self.hint, text="Click the key or press Space to record again.", fg=self.colors.muted)
        self.save.state(["!disabled"])


class FloatingSwitcher:
    @property
    def colors(self):
        return self.editor.colors

    def __init__(self, editor):
        self.editor = editor
        self.appearance = editor.appearance
        self.key_recorder = None
        self.opacity_job = None
        self.window = window = self.appearance.make(tk.Toplevel, editor.root, bg=self.colors.bg)
        window.withdraw()
        window.title(f"Floating switcher · {editor.root.title()}")
        if WINDOWS:
            window.attributes("-topmost", True)
            window.attributes("-toolwindow", True)
        else:
            from linux_desktop import manage_switcher
            manage_switcher(editor.root, window)
        window.resizable(False, False)
        bind_close(window, self.hide)
        inner_width = window.winfo_pixels("3.7i")
        self.viewport = Viewport(window, self.appearance, fit=True)
        self.full = container = self.appearance.make(tk.Frame, self.viewport.body, bg=self.colors.bg)
        container.grid(row=0, column=0, padx=12, pady=8)
        container.columnconfigure(0, minsize=inner_width, weight=1)

        self.collapse = self.header(container, compact=False)
        self.subtitle_source = tk.StringVar(window)
        self.selection, self.status = self.readout(container)
        self.rule(container)
        self.build_comparison(container, inner_width)
        self.rule(container)
        editor.label(container, "Favorites", bold=True).grid(sticky="w", pady=(0, 5))

        self.favorites = self.appearance.make(tk.Frame, container, bg=self.colors.bg)
        self.favorites.grid(sticky="ew")
        self.favorites.columnconfigure((0, 1), weight=1, uniform="favorite")
        self.empty = editor.label(self.favorites, "Select a preset in the editor and choose Add favorite.",
                                  color=self.colors.muted, size=9)
        self.empty.configure(wraplength=inner_width, justify="left")
        self.buttons = {}
        self.visible_slots = None

        self.shortcut_note = editor.label(container, "", color=self.colors.warn, size=9)
        self.shortcut_note.configure(wraplength=inner_width, justify="left")
        self.shortcut_note.grid(sticky="ew", pady=(2, 0))

        self.rule(container)
        self.shader_toggle = self.overrides(container)
        self.rule(container)
        footer = self.appearance.make(tk.Frame, container, bg=self.colors.bg)
        footer.grid(sticky="ew")
        self.shortcut_var = tk.BooleanVar(window)
        self.shortcuts = ttk.Checkbutton(footer, text=f"{SHORTCUT_SCOPE} shortcuts", variable=self.shortcut_var,
                                         command=lambda: editor.set_shortcuts(self.shortcut_var.get()),
                                         style="Heading.App.TCheckbutton")
        self.shortcuts.pack(side="left")
        slider = self.appearance.make(tk.Frame, container, bg=self.colors.bg)
        slider.grid(sticky="ew", pady=(6, 2))
        editor.label(slider, "Opacity").pack(side="left", padx=(0, 6))
        self.opacity_percent = editor.label(slider, "", color=self.colors.muted, size=9)
        self.opacity_percent.configure(width=5, anchor="e")
        self.opacity_percent.pack(side="right")
        self.opacity = tk.IntVar(window, value=editor.store.switcher_opacity)
        self.opacity_slider = self.appearance.make(tk.Scale, slider, from_=MIN_SWITCHER_OPACITY, to=MAX_SWITCHER_OPACITY,
                                       orient="horizontal", variable=self.opacity, showvalue=False,
                                       length=80, width=10, sliderlength=14, borderwidth=0,
                                       bg=self.colors.button, troughcolor=self.colors.input_border, sliderrelief="flat")
        self.opacity_slider.pack(side="left", fill="x", expand=True)
        actions = self.appearance.make(tk.Frame, container, bg=self.colors.bg)
        actions.grid(sticky="ew", pady=(4, 0))
        self.launch_button = ttk.Button(actions, text="Launch Plezy", style="Appearance.Flat.TButton",
                                        command=lambda: editor.open_plezy(window))
        self.launch_button.pack(side="left")
        icon(self.launch_button, self.appearance, "play")
        self.key_button = ttk.Button(actions, text=f"{SHORTCUT_SCOPE} key…", style="Appearance.Flat.TButton",
                                     command=self.open_key_recorder)
        self.key_button.pack(side="right")
        icon(self.key_button, self.appearance, "keyboard")
        if not WINDOWS:
            help_text = editor.label(container, "Click Companion to use in-app keys. The checkbox above "
                                     "controls favorite shortcuts only.",
                                     color=self.colors.muted, size=9)
            help_text.configure(wraplength=inner_width, justify="left")
            help_text.grid(sticky="ew", pady=(4, 0))
        self.apply_opacity()
        self.opacity.trace_add("write", self.opacity_changed)
        self.shortcut_note.grid_remove()
        self.build_compact()
        self.configure_styles()
        window.bind("<<AppearanceChanged>>", self.configure_styles, add="+")
        self.show_layout(editor.store.compact_mode)

    def configure_styles(self, event=None):
        style = ttk.Style(self.window)
        c = self.colors
        line = self.appearance.typeface().metrics("linespace")
        hint = self.appearance.typeface(8, fixed=True).metrics("linespace")
        size = max(14, line - 2)
        empty = tk.PhotoImage(master=self.shortcuts, width=size + 6, height=size)
        empty.put(c.muted, to=(0, 0, size, size))
        empty.put(c.input, to=(1, 1, size - 1, size - 1))
        checked = tk.PhotoImage(master=self.shortcuts, width=size + 6, height=size)
        put_mask(checked, line_mask("check", size), c.button_text, c.button)
        self.shortcuts.icons = (empty, "selected", checked)
        self.shortcuts.configure(image=self.shortcuts.icons, compound="left")
        for panel, name, status, inches in ((self.full, self.selection, self.status, "3.7i"),
                                             (self.compact, self.compact_name, self.compact_status, "3.1i")):
            width = max(self.window.winfo_pixels(inches), round(line * (20 if panel is self.full else 17)))
            panel.columnconfigure(0, minsize=width)
            name.configure(wraplength=round(width * .56))
            status.configure(wraplength=round(width * .36))
            name.subtitles.configure(wraplength=width)
            prefix = "Full." if panel is self.full else "Compact."
            for active in (False, True):
                bg, fg = (c.highlight, c.highlight_text) if active else (c.secondary_button, c.secondary_button_text)
                suffix = "Active.Favorite.TButton" if active else "Favorite.TButton"
                style.configure(prefix + suffix, anchor="w", width=0, wraplength=width // 2 - 24,
                                padding=(5, 2), background=bg, foreground=fg, lightcolor=bg, darkcolor=bg,
                                bordercolor=c.selected_border if active else c.input_border, focuscolor=fg)
                style.map(prefix + suffix, background=[("pressed", c.pressed), ("active", bg)],
                          foreground=[("pressed", c.pressed_text), ("active", fg)],
                          lightcolor=[("active", bg)], darkcolor=[("active", bg)],
                          bordercolor=[("focus", c.focus), ("active", c.focus)])
                if panel is self.full:
                    style.configure("Hint." + prefix + suffix, padding=(5, 1, 5, hint + 2))

    def rule(self, parent):
        self.appearance.make(tk.Frame, parent, height=1, bg=self.colors.border).grid(sticky="ew", pady=8)

    def header(self, parent, compact):
        area = self.appearance.make(tk.Frame, parent, bg=self.colors.bg)
        area.grid(sticky="ew")
        button = ttk.Button(area, text="Full switcher" if compact else "Compact mode",
                            style="Appearance.Flat.TButton", command=lambda: self.set_compact(not compact))
        button.pack(side="left")
        icon(button, self.appearance, "switcher")
        ttk.Button(area, text="Open editor", command=self.editor.show_editor,
                   style="Appearance.Flat.TButton").pack(side="right")
        return button

    def overrides(self, parent):
        group = self.appearance.make(tk.Frame, parent, bg=self.colors.bg)
        group.grid(sticky="ew")
        preset = self.editor.preset_override_checkbox(group, "Preset Global Override")
        subtitles = self.editor.global_override_checkbox(group, "Subtitle Global Override")
        toggle = self.editor.shader_view.checkbox(group, "Auto Shaders")
        for widget in (preset, subtitles, toggle):
            widget.configure(style="Heading.App.TCheckbutton")
            check_indicator(widget, self.appearance)
            widget.pack(anchor="w", pady=5)
        return toggle

    def readout(self, parent):
        area = self.appearance.make(tk.Frame, parent, bg=self.colors.bg)
        area.grid(sticky="ew", pady=(5, 0))
        area.columnconfigure(0, weight=1)
        name = self.editor.label(area, "", color=self.colors.success)
        name.configure(justify="left")
        name.grid(row=0, column=0, sticky="w")
        icon(name, self.appearance, "live")
        status = self.editor.label(area, "", size=9, color=self.colors.muted)
        status.configure(justify="right")
        status.grid(row=0, column=1, sticky="e")
        name.subtitles = self.editor.label(area, "", size=9, color=self.colors.muted)
        name.subtitles.configure(textvariable=self.subtitle_source, justify="left")
        name.subtitles.grid(row=1, columnspan=2, sticky="w", pady=(4, 0))
        return name, status

    def build_compact(self):
        self.compact = self.appearance.make(tk.Frame, self.viewport.body, bg=self.colors.bg)
        self.compact.grid(row=0, column=0, padx=12, pady=8)
        self.compact.columnconfigure(0, weight=1)
        self.expand = self.header(self.compact, compact=True)
        self.compact_name, self.compact_status = self.readout(self.compact)
        self.rule(self.compact)
        self.compact_compare = ttk.Button(self.compact, style="Save.TButton", command=self.editor.toggle_comparison)
        self.compact_compare.grid(sticky="ew")
        icon(self.compact_compare, self.appearance, "compare")
        self.rule(self.compact)
        self.compact_favorites = self.appearance.make(tk.Frame, self.compact, bg=self.colors.bg)
        self.compact_favorites.grid(sticky="ew")
        self.compact_favorites.columnconfigure((0, 1), weight=1, uniform="favorite")
        self.compact_empty = self.editor.label(self.compact_favorites, "Add favorites in the editor.",
                                               color=self.colors.muted, size=9)
        self.compact_buttons = {}
        self.rule(self.compact)
        self.compact_shader_toggle = self.overrides(self.compact)

    def show_layout(self, compact):
        visible, hidden = (self.compact, self.full) if compact else (self.full, self.compact)
        hidden.grid_remove()
        visible.grid()
        self.viewport.home()

    def set_compact(self, compact):
        try:
            self.editor.store.configure_switcher(compact_mode=compact)
        except OSError as error:
            messagebox.showerror("Could not save switcher mode", str(error), parent=self.window)
            return
        self.show_layout(compact)
        (self.expand if compact else self.collapse).focus_set()

    def apply_opacity(self):
        opacity = self.opacity.get()
        res = self.appearance.resources
        # Tk's Wayland backend stores -alpha but cannot apply it to the
        # surface. Keep the saved value for desktops that support it.
        wayland = native_wayland(self.window)
        available = not wayland and res.transparent and not res.high_contrast
        self.opacity_slider.configure(state="normal" if available else "disabled")
        if not available:
            opacity = 100
        if not wayland:
            self.window.attributes("-alpha", opacity / 100)
        self.opacity_percent.configure(text=f"{opacity}%")

    def opacity_changed(self, *_):
        self.apply_opacity()
        if self.opacity_job is not None:
            self.window.after_cancel(self.opacity_job)
        self.opacity_job = self.window.after(250, self.save_opacity)

    def save_opacity(self):
        self.opacity_job = None
        opacity = self.opacity.get()
        if opacity != self.editor.store.switcher_opacity:
            try:
                self.editor.store.configure_switcher(opacity=opacity)
            except OSError as error:
                messagebox.showerror("Could not save switcher opacity", str(error), parent=self.window)

    def flush_opacity(self):
        if self.opacity_job is not None:
            self.window.after_cancel(self.opacity_job)
        self.save_opacity()

    def hide(self):
        self.flush_opacity()
        self.window.withdraw()

    def build_comparison(self, container, width):
        editor = self.editor
        body = self.appearance.make(tk.Frame, container, bg=self.colors.bg)
        body.grid(sticky="ew")
        body.columnconfigure(1, weight=1)
        heading = self.appearance.make(tk.Frame, body, bg=self.colors.bg)
        heading.grid(row=0, columnspan=2, sticky="ew")
        editor.label(heading, "A/B Toggle", bold=True).pack(side="left")
        self.key_label = ttk.Button(heading, style="Appearance.Flat.TButton", command=self.open_key_recorder)
        self.key_label.pack(side="right")
        icon(self.key_label, self.appearance, "keyboard")

        self.preset_names = None
        self.comparison_inputs = {}
        self.sides = {}
        for row, side in enumerate(("A", "B"), 1):
            self.sides[side] = editor.label(body, side, size=9, bold=True)
            self.sides[side].grid(row=row, column=0, padx=(4, 10))
            picker = ttk.Combobox(body, width=16, state="readonly", style="Switcher.TCombobox", font=self.appearance.typeface())
            picker.grid(row=row, column=1, sticky="ew", pady=3)
            picker.bind("<<ComboboxSelected>>",
                        lambda _, side=side, picker=picker: editor.set_comparison_preset(side, picker.current() - 1))
            self.comparison_inputs[side] = picker

        self.compare_button = ttk.Button(body, style="Save.TButton", command=editor.toggle_comparison)
        self.compare_button.grid(row=3, columnspan=2, sticky="ew", pady=(4, 0))
        icon(self.compare_button, self.appearance, "compare")
        self.comparison_note = editor.label(body, "", color=self.colors.muted, size=9)
        self.comparison_note.configure(wraplength=width - 20, justify="left")
        self.desktop_key = None
        if not WINDOWS and not editor.fixture:
            from linux_shortcuts import desktop_shortcut
            self.desktop_key = desktop_shortcut()
            if self.desktop_key:
                self.desktop_button = ttk.Button(body, command=self.change_desktop_key, style="Save.TButton")
                self.desktop_button.grid(row=6, columnspan=2, sticky="ew", pady=(5, 0))

    def change_desktop_key(self):
        enable = not self.desktop_key.enabled()
        if enable and not self.editor.comparison_shortcut:
            messagebox.showinfo("Set an A/B key", "Choose an in-app key first to enable A/B shortcuts.",
                                parent=self.window)
            return
        question = ("Add Ctrl+Alt+B to Keyboard Settings so you can switch presets from Plezy?\n\n"
                    "This reserves the keys across all apps, even when Companion is closed. "
                    "To switch presets, keep Companion open with an in-app A/B key set." if enable else
                    "Remove Ctrl+Alt+B from Keyboard Settings? Your in-app A/B key will stay the same.")
        if messagebox.askyesno("Desktop A/B shortcut", question, parent=self.window):
            try:
                self.desktop_key.set_enabled(enable)
            except (OSError, ValueError) as error:
                messagebox.showerror("Desktop shortcut unchanged", str(error), parent=self.window)
            self.editor.update_status()

    def update_comparison(self, names, choices, target, key, unavailable, *, active_side=None):
        if names != self.preset_names:
            self.preset_names = names
            values = ["Choose a preset"]
            used = set(values)
            for name in names:
                label, suffix = name, 2
                while label in used:
                    label = f"{name} ({suffix})"
                    suffix += 1
                values.append(label)
                used.add(label)
            for picker in self.comparison_inputs.values():
                picker.configure(values=values)
        for side, picker in self.comparison_inputs.items():
            index = choices.get(side, -1) + 1
            if picker.current() != index:
                picker.current(index)
            current = target and active_side == side
            self.appearance.configure(self.sides[side], fg=self.colors.success if current else self.colors.text)
        self.key_label.configure(text=key.label if key else f"{SHORTCUT_SCOPE} key…")
        self.compare_button.configure(text=f"Switch to {target}" if target else "Switch A/B",
                                      state="normal" if target else "disabled")
        self.compact_compare.configure(text=f"Switch to {target}" if target else "Switch A/B",
                                       state="normal" if target else "disabled")
        note = f"{key.label} is unavailable. Choose another key." if key and unavailable else ""
        if self.desktop_key:
            enabled = self.desktop_key.enabled()
            self.desktop_button.configure(text="Remove desktop Ctrl+Alt+B…" if enabled else "Set Ctrl+Alt+B for Plezy…")
            if enabled and not key:
                note = "Set an in-app key to use desktop Ctrl+Alt+B."
        if not target:
            note = "Choose two different presets."
        if note:
            self.appearance.configure(self.comparison_note, text=note, fg=self.colors.warn if unavailable else self.colors.muted)
            self.comparison_note.grid(row=5, columnspan=2, sticky="ew", pady=(4, 0))
        else:
            self.comparison_note.grid_remove()

    def open_key_recorder(self):
        if self.key_recorder:
            self.key_recorder.window.lift()
            return
        self.key_recorder = ComparisonKeyRecorder(self, self.editor.comparison_shortcut)
        self.editor.sync_shortcuts()
        self.key_recorder.open()

    def finish_key_recorder(self, save, key=None):
        recorder, self.key_recorder = self.key_recorder, None
        if recorder is None:
            return
        recorder.window.destroy()
        if not WINDOWS:
            (self.expand if self.editor.store.compact_mode else self.key_button).focus_set()
        if save:
            self.editor.set_comparison_key(key)
        else:
            self.editor.sync_shortcuts()
            self.editor.update_status()

    def update(self, slots, active, name, status, warning, shortcuts, unavailable):
        self.selection.configure(text=name)
        self.compact_name.configure(text=name)
        for label in (self.status, self.compact_status):
            self.appearance.configure(label, text=status, fg=self.colors.warn if warning else self.colors.muted)
            if status and not label.winfo_manager():
                label.grid()
            elif not status and label.winfo_manager():
                label.grid_remove()
        self.shortcut_var.set(shortcuts)
        if unavailable:
            keys = ", ".join(f"F{slot}" for slot in sorted(unavailable))
            self.shortcut_note.configure(text="Ctrl+Shift unavailable for " + keys)
            self.shortcut_note.grid(sticky="ew", pady=(2, 0))
        else:
            self.shortcut_note.grid_remove()
        if slots != self.visible_slots:
            for button, _ in self.buttons.values():
                button.destroy()
            self.buttons.clear()
            for button in self.compact_buttons.values():
                button.destroy()
            self.compact_buttons.clear()
            self.visible_slots = slots
            for label in (self.empty, self.compact_empty):
                if slots:
                    label.grid_remove()
                else:
                    label.grid(sticky="ew", columnspan=2)
            for index, (slot, label) in enumerate(slots.items()):
                compact_button = ttk.Button(self.compact_favorites, text=label,
                                            command=lambda slot=slot: self.editor.use_favorite(slot))
                compact_button.grid(row=index // 2, column=index % 2, sticky="nsew", padx=2, pady=2)
                self.compact_buttons[slot] = compact_button
                button = ttk.Button(self.favorites, text=label,
                                    command=lambda slot=slot: self.editor.use_favorite(slot))
                button.grid(row=index // 2, column=index % 2, sticky="nsew", padx=2, pady=2)
                hint = self.appearance.make(tk.Label, button, text=f"Ctrl+Shift+F{slot}", padx=0, pady=0,
                                            font=self.appearance.typeface(8, fixed=True))
                hint.bind("<ButtonRelease-1>", lambda event, b=button: self.use_hint(event, b))
                self.buttons[slot] = button, hint
            if not WINDOWS and self.editor.hotkeys:
                self.editor.hotkeys.attach(self.window)
        for slot, (button, hint) in self.buttons.items():
            text = ("✓  " if slot == active else "") + slots[slot]
            style = "Active.Favorite.TButton" if slot == active else "Favorite.TButton"
            button.configure(text=text, style=("Hint.Full." if shortcuts else "Full.") + style)
            self.compact_buttons[slot].configure(text=text, style="Compact." + style)
            if shortcuts and slot not in unavailable:
                c = self.colors
                self.appearance.configure(hint, bg=c.highlight if slot == active else c.secondary_button,
                                          fg=c.highlight_text if slot == active else c.secondary_button_text)
                hint.place(x=8, rely=1, y=-4, anchor="sw")
            else:
                hint.place_forget()

    @staticmethod
    def use_hint(event, button):
        # The shortcut caption occupies part of the same button. Like a native
        # button, only act if the pointer is still inside at release.
        if event.widget.winfo_containing(event.x_root, event.y_root) in (event.widget, button):
            button.focus_set()
            button.invoke()
