# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Subtitle placement and sizing controls for the editor and series inspector."""
import tkinter as tk
from tkinter import ttk

import theme_dialogs as messagebox


class ScopeDivider:
    """Keep the user's preferred width separate from the space available now."""

    def __init__(self, editor, page):
        self.editor = editor
        self.page = page
        self.preferred = editor.store.scope_width
        self.drag = None
        app, colors = editor.appearance, editor.colors
        page.rowconfigure(0, weight=1)
        page.columnconfigure(0, weight=1)
        self.controls = app.make(tk.Frame, page, bg=colors.panel, padx=18, pady=16)
        self.scope = app.make(tk.Frame, page, bg=colors.panel, padx=18, pady=16)
        self.controls.grid(row=0, column=0, sticky="nsew")
        self.scope.grid(row=0, column=2, sticky="nsew")
        self.handle = handle = app.make(tk.Canvas, page, name="scope_divider", width=9, height=1,
                                         takefocus=True, cursor="sb_h_double_arrow", bg=colors.panel,
                                         highlightthickness=1, highlightcolor=colors.focus,
                                         highlightbackground=colors.panel)
        handle.grid(row=0, column=1, sticky="ns")
        handle.bind("<Configure>", self.draw)
        editor.root.bind("<<AppearanceChanged>>", self.draw, add="+")
        handle.bind("<ButtonPress-1>", self.press)
        handle.bind("<B1-Motion>", self.motion)
        handle.bind("<ButtonRelease-1>", self.release)
        for key in ("Left", "Right", "Home", "End"):
            handle.bind(f"<{key}>", self.key)
        for widget in (editor.viewport.shell, self.controls, self.scope, page):
            widget.bind("<Configure>", self.fit, add="+")
        page.bind("<Map>", self.fit, add="+")

    def draw(self, event):
        handle, colors = self.handle, self.editor.colors
        x, y = handle.winfo_width() // 2, handle.winfo_height() // 2
        handle.delete("all")
        handle.create_line(x, 0, x, 2 * y + 1, fill=colors.detail)
        handle.create_line(x, y - 16, x, y + 16, fill=colors.muted, width=3, capstyle="round")

    def available(self):
        # Reserve scrollbar space even while hidden. Otherwise changing the
        # previews' height can repeatedly show and hide the scrollbar.
        view = self.editor.viewport
        return view.shell.winfo_width() - view.vertical.winfo_reqwidth() - self.handle.winfo_reqwidth()

    def target(self):
        return max(self.scope.winfo_reqwidth(), self.preferred or 0)

    def fit(self, event=None):
        if not self.page.winfo_ismapped():
            return
        self.editor.subtitle_position.redraw()
        # The natural requested widths win on small screens. Viewport then
        # scrolls rather than cutting off a checkbox, action or position.
        room = self.available() - self.controls.winfo_reqwidth()
        width = max(0, min(self.preferred or 0, room))
        if self.page.columnconfigure(2, "minsize") != width:
            self.page.columnconfigure(2, minsize=width)

    def press(self, event):
        self.handle.focus_set()
        self.drag = event.x_root, self.scope.winfo_width()

    def motion(self, event):
        if self.drag:
            start, width = self.drag
            self.preferred = width + start - event.x_root
            self.fit()

    def release(self, event):
        if self.drag and (event.x_root != self.drag[0] or self.preferred != self.editor.store.scope_width):
            self.motion(event)
            self.save()
        self.drag = None

    def key(self, event):
        current = self.scope.winfo_width()
        self.preferred = {"Left": current + 16, "Right": current - 16,
                          "Home": self.available(), "End": None}[event.keysym]
        self.fit()
        self.save()
        return "break"

    def save(self):
        self.page.update_idletasks()
        width = self.scope.winfo_width()
        self.preferred = width if width > self.scope.winfo_reqwidth() else None
        try:
            self.editor.store.save_scope_width(self.preferred)
        except OSError as error:
            self.preferred = self.editor.store.scope_width
            messagebox.showerror("Could not save Scope width", str(error), parent=self.editor.root)
        self.fit()


class PositionSelector:
    """A single radio group with a miniature screen above each position label."""

    def __init__(self, editor, parent):
        self.editor = editor
        self.value = tk.StringVar(parent, "Bottom")
        self.frame = editor.appearance.make(tk.Frame, parent, bg=editor.colors.panel)
        self.frame.pack(fill="x", pady=(16, 22))
        self.buttons = []
        self.preview_key = None
        for index, name in enumerate(("Bottom", "Middle", "Top")):
            self.frame.columnconfigure(index, weight=1, uniform="position")
            button = ttk.Radiobutton(self.frame, text=name, compound="top", value=name, variable=self.value,
                                     command=self.refresh_selection)
            button.grid(row=0, column=index, sticky="ew", padx=(10 if index else 0, 0))
            button.bind("<Return>", lambda event: event.widget.invoke())
            for key, step in (("Left", -1), ("Right", 1), ("Up", -1), ("Down", 1)):
                button.bind(f"<{key}>", lambda _, i=index + step: self.move(i))
            self.buttons.append(button)
        self.frame.bind("<Configure>", self.redraw)
        editor.root.bind("<<AppearanceChanged>>", self.redraw, add="+")
        self.refresh_selection()

    def move(self, index):
        button = self.buttons[index % len(self.buttons)]
        if not button.instate(["disabled"]):
            button.focus_set()
            button.invoke()
        return "break"

    def get(self):
        return self.value.get()

    def set(self, position):
        self.value.set(position)
        self.refresh_selection()

    def configure(self, *, state):
        for button in self.buttons:
            button.state(["disabled" if state == "disabled" else "!disabled"])

    def refresh_selection(self):
        for button in self.buttons:
            name = str(button["value"])
            selected = self.get() == name
            button.configure(text=("✓  " if selected else "") + name,
                             style="Selected.Accent.TButton" if selected else "TButton")

    def redraw(self, event=None):
        colors = self.editor.colors
        # Don't let the old previews hold the page open after a window shrink.
        divider = self.editor.scope_divider
        available = divider.available() - divider.target() - 2 * int(self.frame.master["padx"])
        width = min(240, max(100, available // 3 - 56))
        if self.preview_key == (colors, width):
            return
        self.preview_key = colors, width
        height = round(width * 9 / 16)
        for button, y in zip(self.buttons, (height * 4 // 5, height // 2, height // 5)):
            image = tk.PhotoImage(master=button, width=width, height=height)
            image.put(colors.sidebar, to=(0, 0, width, height))
            size = max(2, height // 32)
            for offset, inset in ((-2 * size, width // 4), (size, width // 5)):
                image.put(colors.sidebar_text, to=(inset, y + offset, width - inset, y + offset + size))
            button.configure(image=image)
            button.preview = image


def dialogue_scale(editor, parent, *, limits=False):
    app, colors = editor.appearance, editor.colors
    heading = app.make(tk.Frame, parent, bg=colors.panel)
    heading.pack(fill="x", pady=(16, 8))
    editor.label(heading, "Dialogue size", bg=colors.panel, size=11, bold=True).pack(side="left")
    readout = editor.label(heading, "100%", bg=colors.panel, size=12, bold=True)
    readout.pack(side="right")
    value = tk.IntVar(parent, 100)
    value.trace_add("write", lambda *_: readout.configure(text=f"{value.get()}%"))
    scale = app.make(tk.Scale, parent, variable=value, from_=50, to=250, resolution=5, orient="horizontal",
                     showvalue=False, bg=colors.panel, fg=colors.caption, highlightbackground=colors.panel,
                     length=260, width=12, sliderlength=26, relief="flat")
    scale.value = value
    scale.pack(fill="x")
    if limits:
        ends = app.make(tk.Frame, parent, bg=colors.panel)
        ends.pack(fill="x")
        for side, text in (("left", "50%"), ("right", "250%")):
            editor.label(ends, text, bg=colors.panel, color=colors.muted).pack(side=side)
    return scale


def build_subtitles(editor, page):
    editor.scope_divider = divider = ScopeDivider(editor, page)
    left, right = divider.controls, divider.scope
    app, colors = editor.appearance, editor.colors
    editor.label(left, "Subtitle Control", size=15, bold=True, bg=colors.panel).pack(anchor="w")
    app.make(tk.Frame, left, bg=colors.detail, height=1).pack(fill="x", pady=16)
    editor.label(left, "Primary dialogue position", size=12, bold=True, bg=colors.panel).pack(anchor="w")
    editor.subtitle_position = PositionSelector(editor, left)
    app.make(tk.Frame, left, bg=colors.detail, height=1).pack(fill="x")
    editor.subtitle_size = dialogue_scale(editor, left, limits=True)
    actions = app.make(tk.Frame, left, bg=colors.panel)
    actions.pack(side="bottom", anchor="e", pady=(20, 0))
    editor.subtitle_reset = ttk.Button(actions, text="Use player settings", command=lambda: editor.save_subtitles(True))
    editor.subtitle_reset.pack(side="left", padx=(0, 10))
    editor.subtitle_save = ttk.Button(actions, text="Apply to this show", style="Accent.TButton",
                                      command=editor.save_subtitles)
    editor.subtitle_save.pack(side="left")

    editor.label(right, "Scope", size=15, bold=True, bg=colors.panel).pack(anchor="w")
    editor.global_override = tk.BooleanVar(page, value=editor.store.global_subtitles.get("enabled", False))
    override = editor.global_override_checkbox(right)
    override.configure(style="Panel.TCheckbutton")
    override.pack(anchor="w", pady=(16, 4))
    editor.subtitle_status = editor.label(right, "", color=colors.muted, bg=colors.panel)
    editor.subtitle_status.pack(fill="x")
    app.make(tk.Frame, right, bg=colors.detail, height=1).pack(fill="x", pady=16)
    editor.subtitle_hint = editor.label(right, "", bg=colors.panel)
    editor.subtitle_hint.pack(fill="x")
    for label in (editor.subtitle_status, editor.subtitle_hint):
        label.configure(width=1, justify="left", wraplength=220)
        label.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(100, e.width - 6)))
    editor.subtitle_context = None
