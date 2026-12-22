# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Subtitle placement and sizing controls for the editor and series inspector."""
import tkinter as tk
from tkinter import ttk

from appearance import contrast
import theme_dialogs as messagebox
from workbench import rounded


class ScopeDivider:
    """Keep the user's preferred width separate from the space available now."""

    def __init__(self, editor, page):
        self.editor = editor
        self.page = page
        self.preferred = editor.store.scope_width
        self.drag = None
        app, colors = editor.appearance, editor.colors
        page.columnconfigure(0, weight=1)
        self.controls = app.make(tk.Frame, page, bg=colors.bg)
        self.scope = app.make(tk.Frame, page, bg=colors.bg, padx=22)
        self.controls.grid(row=0, column=0, sticky="nsew")
        self.scope.grid(row=0, column=2, sticky="nsew")
        self.handle = handle = app.make(tk.Canvas, page, name="scope_divider", width=9, height=1,
                                         takefocus=True, cursor="sb_h_double_arrow", bg=colors.bg,
                                         highlightthickness=1, highlightcolor=colors.focus,
                                         highlightbackground=colors.bg)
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
        handle.create_line(x, 0, x, 2 * y + 1, fill=colors.rule)
        handle.create_line(x, y - 6, x, y + 6, fill=colors.muted, width=2, capstyle="round")

    def available(self):
        # Reserve scrollbar space even while hidden. Otherwise changing the
        # previews' height can repeatedly show and hide the scrollbar.
        view = self.editor.viewport
        margins = view.body.winfo_width() - self.page.winfo_width()
        return view.shell.winfo_width() - margins - view.vertical.winfo_reqwidth() - self.handle.winfo_reqwidth()

    def fit(self, event=None):
        if not self.page.winfo_ismapped():
            return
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


def button_face(app, button):
    """Keep the native control's name, focus, shortcuts and state behind the artwork."""
    face = app.make(tk.Canvas, button, bg=app.colors.bg, highlightthickness=0, takefocus=False)
    face.place(relwidth=1, relheight=1, bordermode="outside")

    def press(event):
        if not button.instate(["disabled"]):
            button.focus_set()

    def release(event):
        if 0 <= event.x < face.winfo_width() and 0 <= event.y < face.winfo_height():
            button.invoke()

    face.bind("<ButtonPress-1>", press)
    face.bind("<ButtonRelease-1>", release)
    return face


class PositionSelector:
    """One radio group with a full-width, resizable preview for each choice."""

    def __init__(self, editor, parent):
        self.editor = editor
        self.value = tk.StringVar(parent, "Bottom")
        self.frame = editor.appearance.make(tk.Frame, parent, bg=editor.colors.bg)
        self.frame.pack(fill="both", expand=True, pady=(14, 21))
        self.buttons = []
        self.faces = []
        self.frame.rowconfigure(0, weight=1)
        for index, name in enumerate(("Bottom", "Middle", "Top")):
            self.frame.columnconfigure(index, weight=1, uniform="position")
            button = ttk.Radiobutton(self.frame, text=name, value=name, variable=self.value,
                                     command=self.redraw)
            button.grid(row=0, column=index, sticky="nsew", padx=((0, 10), (5, 5), (10, 0))[index])
            button.bind("<Return>", lambda event: event.widget.invoke())
            for key, step in (("Left", -1), ("Right", 1), ("Up", -1), ("Down", 1)):
                button.bind(f"<{key}>", lambda _, i=index + step: self.move(i))
            face = button_face(editor.appearance, button)
            face.bind("<Configure>", lambda e: self.draw(e.widget))
            face.bind("<Enter>", lambda e: self.draw(e.widget, hover=True))
            face.bind("<Leave>", lambda e: self.draw(e.widget))
            for event in ("<FocusIn>", "<FocusOut>"):
                button.bind(event, lambda _, f=face: self.draw(f))
            self.buttons.append(button)
            self.faces.append(face)
        editor.root.bind("<<AppearanceChanged>>", self.layout, add="+")
        self.layout()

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
        self.redraw()

    def configure(self, *, state):
        for button in self.buttons:
            button.state(["disabled" if state == "disabled" else "!disabled"])
        self.redraw()

    def layout(self, event=None):
        line = self.editor.appearance.typeface().metrics("linespace")
        self.frame.rowconfigure(0, minsize=7 * line)
        self.redraw()

    def redraw(self, event=None):
        for face in self.faces:
            self.draw(face)

    def draw(self, face, hover=False):
        app = self.editor.appearance
        c, button = app.colors, face.master
        name = str(button["value"])
        selected = self.get() == name
        disabled = button.instate(["disabled"])
        font = app.typeface(11, bold=selected)
        line = font.metrics("linespace")
        width, height = face.winfo_width(), face.winfo_height()
        bottom = height - line - 8
        if bottom < line or width < 2 * line:
            return
        face.delete("all")
        face.configure(cursor="" if disabled else "hand2")
        edge = c.accent if contrast(c.accent, c.tint) >= 3 else c.tint_text
        ink = c.muted if disabled else c.heading
        if contrast(ink, c.tint) < 3:
            ink = c.tint_text
        hover = hover and not disabled
        rounded(face, 2, 2, width - 2, bottom, 6, fill=c.tint,
                outline=edge if selected or hover else c.strong, width=3 if selected else 2 if hover else 1)
        y = {"Top": .18, "Middle": .5, "Bottom": .82}[name] * bottom
        stroke = max(2, round(min(line / 4, bottom / 22)))
        for offset in (-stroke, stroke):
            face.create_line(.22 * width, y + offset, .78 * width, y + offset, fill=ink,
                             width=stroke, capstyle="round")
        if selected:
            # On narrow cards with large text leave space after the Top preview.
            radius = max(7, min(round(line * .55), int((width * .22 - 10 - stroke) / 2)))
            x, y = width - 10 - radius, 10 + radius
            face.create_oval(x - radius, y - radius, x + radius, y + radius, outline="", fill=edge)
            face.create_line(x - .5 * radius, y, x - .15 * radius, y + .35 * radius,
                             x + .52 * radius, y - .35 * radius, width=max(2, radius / 6),
                             fill=c.tint, capstyle="round")
        label = face.create_text(width / 2, bottom + 6, text=name, anchor="n", font=font,
                                 fill=c.muted if disabled else c.accent if selected else c.text)
        if button.instate(["focus"]):
            left, top, right, end = face.bbox(label)
            face.create_rectangle(left - 4, top - 2, right + 4, end, outline=c.focus, dash=(2, 2))


def style_override(editor, checkbox, variable):
    """Show the live override state, including changes made in the floating switcher."""
    app = editor.appearance
    title = str(checkbox["text"])
    face = button_face(app, checkbox)
    face.configure(cursor="hand2")

    def draw(*_, hover=False):
        c = app.colors
        font = app.typeface(11, bold=True)
        line = font.metrics("linespace")
        on = variable.get()
        y = face.winfo_height() // 2
        if y < 2:
            return
        face.delete("all")
        face.create_text(5, y, anchor="w", text=title + ":", font=font, fill=c.heading)
        x = font.measure(title + ":") + 16
        radius = line // 2
        ink = c.accent if on or hover else c.strong
        for offset in (radius, 3 * radius):
            face.create_oval(x + offset - radius, y - radius, x + offset + radius, y + radius,
                             fill=ink, outline="")
        face.create_rectangle(x + radius, y - radius, x + 3 * radius, y + radius, fill=ink, outline="")
        center = x + (3 if on else 1) * radius
        face.create_oval(center - radius + 2, y - radius + 2, center + radius - 2, y + radius - 2,
                         fill=c.bg, outline="")
        face.create_text(x + 4 * radius + 10, y, anchor="w", text="On" if on else "Off",
                         font=app.typeface(11), fill=c.text)
        if checkbox.instate(["focus"]):
            face.create_rectangle(1, 1, face.winfo_width() - 2, face.winfo_height() - 2,
                                  outline=c.focus, dash=(2, 2))

    def layout(event=None):
        font = app.typeface(11, bold=True)
        ttk.Style(checkbox).configure("Override.App.TCheckbutton", padding=(4, 6), font=font)
        checkbox.configure(style="Override.App.TCheckbutton",
                           width=(font.measure(title + ":  Off") + 2 * font.metrics("linespace") + 30)
                           // font.measure("0") + 1)
        draw()

    face.bind("<Configure>", draw)
    face.bind("<Enter>", lambda _: draw(hover=True))
    face.bind("<Leave>", draw)
    for event in ("<FocusIn>", "<FocusOut>"):
        checkbox.bind(event, draw)
    variable.trace_add("write", draw)
    app.root.bind("<<AppearanceChanged>>", layout, add="+")
    layout()


def dialogue_scale(editor, parent, *, compact=False):
    app, colors = editor.appearance, editor.colors
    editor.label(parent, "Dialogue size", color=colors.heading, size=12 if compact else 14, bold=True).pack(
        anchor="w", pady=(12 if compact else 0, 6))
    row = app.make(tk.Frame, parent, bg=colors.bg)
    row.pack(fill="x")
    row.columnconfigure(1, weight=1)
    size = 19 if compact else 26
    readout = editor.label(row, "100%", color=colors.accent, size=size, bold=True)
    readout.grid(row=0, column=0, rowspan=2, sticky="nw")
    value = tk.IntVar(parent, 100)
    scale = app.make(tk.Scale, row, variable=value, from_=50, to=250, resolution=5, orient="horizontal",
                     showvalue=False, bg=colors.bg, fg=colors.text, length=110, relief="flat")
    scale.value = value
    scale.grid(row=0, column=1, sticky="ew")
    ends = app.make(tk.Frame, row, bg=colors.bg)
    ends.grid(row=1, column=1, sticky="ew")
    for side, text in (("left", "50%"), ("right", "250%")):
        editor.label(ends, text, color=colors.muted).pack(side=side)

    # The native scale owns the range, rounding, keyboard handling and focus ring.
    track = app.make(tk.Canvas, scale, bg=colors.bg, highlightthickness=0, takefocus=False)
    track.place(relwidth=1, relheight=1)

    def draw(*_):
        c = editor.colors
        readout.configure(text=f"{value.get()}%")
        width, height = track.winfo_width(), track.winfo_height()
        if width < 2 or height < 2:
            return
        track.delete("all")
        x = scale.coords()[0] - track.winfo_x()
        y = height // 2
        radius = y - 2
        stroke = max(4, round(radius * .75))
        track.create_line(stroke, y, width - stroke, y, width=stroke, capstyle="round", fill=c.rule)
        track.create_line(stroke, y, x, y, width=stroke, capstyle="round", fill=c.accent)
        track.create_oval(x - radius, y - radius, x + radius, y + radius, outline=c.accent,
                          width=max(2, radius / 4), fill=c.bg)

    def choose(event):
        if str(scale["state"]) != "disabled":
            scale.focus_set()
            # Tk's coordinate form of "get" is absent from Tkinter's Scale.get().
            scale.set(scale.tk.call(scale, "get", event.x + track.winfo_x(), event.y + track.winfo_y()))

    def layout(event=None):
        line = app.typeface().metrics("linespace")
        # Keep the start of the track steady across two- and three-digit values.
        row.columnconfigure(0, minsize=app.typeface(size, bold=True).measure("250%") + (16 if compact else 30))
        scale.configure(width=line + 4, sliderlength=line + 6)
        draw()

    value.trace_add("write", draw)
    track.bind("<Configure>", draw)
    track.bind("<Button-1>", choose)
    track.bind("<B1-Motion>", choose)
    app.root.bind("<<AppearanceChanged>>", layout, add="+")
    layout()
    return scale


def build_subtitles(editor, page):
    app, colors = editor.appearance, editor.colors
    editor.label(page, "Primary dialogue position", color=colors.heading, size=14, bold=True).pack(anchor="w")
    editor.subtitle_position = PositionSelector(editor, page)
    editor.subtitle_size = dialogue_scale(editor, page)
    app.make(tk.Frame, page, bg=colors.rule, height=1).pack(fill="x", pady=(18, 16))

    row = app.make(tk.Frame, page, bg=colors.bg)
    row.pack(fill="x")
    editor.scope_divider = divider = ScopeDivider(editor, row)
    left, right = divider.controls, divider.scope
    editor.label(left, "Scope:", color=colors.heading, size=11, bold=True).pack(side="left", padx=(0, 10))
    editor.subtitle_status = editor.label(left, "", size=11)
    editor.subtitle_status.pack(side="left", fill="x", expand=True, padx=(0, 8))
    editor.global_override = tk.BooleanVar(page, value=editor.store.global_subtitles.get("enabled", False))
    override = editor.global_override_checkbox(right)
    style_override(editor, override, editor.global_override)
    override.pack(anchor="w", expand=True)
    editor.subtitle_hint = editor.label(page, "", color=colors.muted)
    editor.subtitle_hint.pack(fill="x", pady=(5, 16))
    for label in (editor.subtitle_status, editor.subtitle_hint):
        label.configure(width=12, justify="left", wraplength=220)
        label.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(100, e.width - 6)))
    editor.subtitle_context = None

    actions = app.make(tk.Frame, page, bg=colors.bg)
    actions.pack(anchor="e")
    actions.columnconfigure((0, 2), weight=1, uniform="subtitle_actions")
    actions.columnconfigure(1, minsize=16)
    editor.subtitle_reset = ttk.Button(actions, text="Use player settings", command=lambda: editor.save_subtitles(True))
    editor.subtitle_reset.grid(row=0, column=0, sticky="ew", ipadx=34, ipady=2)
    editor.subtitle_save = ttk.Button(actions, text="Apply to this show", style="Use.Accent.TButton",
                                      command=editor.save_subtitles)
    editor.subtitle_save.grid(row=0, column=2, sticky="ew", ipadx=34, ipady=2)
