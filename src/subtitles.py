# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Subtitle placement and sizing controls for the editor and series inspector."""
from functools import lru_cache
import tkinter as tk
from tkinter import ttk

from appearance import blend, channels, contrast
import theme_dialogs as messagebox
from workbench import check_indicator, icon, inspector_panes, rounded


INSPECTOR_FRACTION = .36


class ScopeDivider:
    """Keep the user's preferred width separate from the space available now."""

    def __init__(self, editor, page):
        self.editor = editor
        self.page = page
        self.preferred = editor.store.scope_width
        self.drag = None
        app, colors = editor.appearance, editor.colors
        page.columnconfigure(0, weight=1)
        self.controls = app.make(tk.Frame, page, bg=colors.panel)
        self.scope = app.make(tk.Frame, page, bg=colors.panel)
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
        handle.create_line(x, 0, x, 2 * y + 1, fill=colors.rule)
        handle.create_line(x, y - 6, x, y + 6, fill=colors.muted, width=2, capstyle="round")

    def available(self):
        # The default inspector takes 36%. A dragged or restored divider can
        # borrow space from the preview up to half the viewport. Measuring the
        # form itself here would feed its own width back into the next resize.
        width = self.editor.viewport.shell.winfo_width() // 2
        return width - 2 * int(self.page.master.master["padx"]) - self.handle.winfo_reqwidth()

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
    face = app.make(tk.Canvas, button, bg=app.colors.panel, highlightthickness=0, takefocus=False)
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
        self.frame = editor.appearance.make(tk.Frame, parent, bg=editor.colors.panel)
        self.frame.pack(fill="x", pady=(0, 12))
        self.buttons = []
        self.faces = []
        self.frame.rowconfigure(0, weight=1)
        for index, name in enumerate(("Bottom", "Middle", "Top")):
            self.frame.columnconfigure(index, weight=1, uniform="position")
            button = ttk.Radiobutton(self.frame, text=name, value=name, variable=self.value,
                                     command=self.redraw)
            button.grid(row=0, column=index, sticky="nsew", padx=((0, 5), (3, 3), (5, 0))[index])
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
        self.frame.rowconfigure(0, minsize=max(78, 4 * line))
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
        font = app.typeface(10, bold=selected)
        line = font.metrics("linespace")
        width, height = face.winfo_width(), face.winfo_height()
        bottom = height - line - 14
        if bottom < line or width < 2 * line:
            return
        face.delete("all")
        face.configure(cursor="" if disabled else "hand2")
        background = c.highlight if selected else c.secondary_button
        ink = c.highlight_text if selected else c.secondary_button_text
        if selected and contrast(c.accent, background) >= 4.5:
            ink = c.accent
        edge = c.accent if selected or (hover and not disabled) else c.input_border
        if disabled:
            ink = c.panel_disabled
        focused = button.instate(["focus"])
        if focused:
            edge = c.focus
        emphasized = focused or (selected and app.resources.high_contrast)
        rounded(face, 1, 1, width - 1, height - 1, 4, fill=background, outline=edge,
                width=2 if emphasized else 1)
        inset = round(width * .09)
        rounded(face, inset, 8, width - inset, bottom, 2, fill=c.input, outline=c.input_border)
        y = 8 + {"Top": .18, "Middle": .5, "Bottom": .82}[name] * (bottom - 8)
        stroke = c.input_disabled if disabled else c.input_text
        if selected and not disabled and contrast(c.accent, c.input) >= 3:
            stroke = c.accent
        face.create_line(.28 * width, y, .72 * width, y, fill=stroke, width=max(2, line // 9))
        label = face.create_text(width / 2, bottom + 6, text=name, anchor="n", font=font, fill=ink)
        if button.instate(["focus"]):
            left, top, right, end = face.bbox(label)
            face.create_rectangle(left - 4, top - 2, right + 4, end, outline=ink, dash=(2, 2))


def dialogue_scale(editor, parent, *, compact=False):
    app, colors = editor.appearance, editor.colors
    if not compact:
        editor.label(parent, "Dialogue size", bg=colors.panel, size=11, bold=True).pack(anchor="w", pady=(0, 8))
    row = app.make(tk.Frame, parent, bg=colors.panel)
    row.pack(fill="x")
    row.columnconfigure(1, weight=1)
    readout = editor.label(row, "100%", bg=colors.panel, color=colors.accent, size=12, bold=True)
    readout.grid(row=0, column=3, sticky="e")
    value = tk.IntVar(parent, 100)
    scale = app.make(tk.Scale, row, variable=value, from_=50, to=250, resolution=5, orient="horizontal",
                     showvalue=False, bg=colors.panel, highlightbackground=colors.panel, fg=colors.panel_text,
                     length=110, relief="flat", borderwidth=0)
    scale.value = value
    scale.grid(row=0, column=1, sticky="ew", padx=6)
    for column, text in ((0, "50%"), (2, "250%")):
        editor.label(row, text, bg=colors.panel, color=colors.muted, size=9).grid(row=0, column=column)

    # The native scale owns the range, rounding, keyboard handling and focus ring.
    track = app.make(tk.Canvas, scale, bg=colors.panel, highlightthickness=0, takefocus=False)
    track.place(relwidth=1, relheight=1)

    def draw(*_):
        c = editor.colors
        ink = c.panel_accent if str(scale["state"]) != "disabled" else c.panel_disabled
        app.configure(readout, text=f"{value.get()}%", fg=ink)
        width, height = track.winfo_width(), track.winfo_height()
        if width < 2 or height < 2:
            return
        track.delete("all")
        x = scale.coords()[0] - track.winfo_x()
        y = height // 2
        radius = max(3, y - 2)
        stroke = max(4, round(radius * .85))
        track.create_line(stroke, y, width - stroke, y, width=stroke, capstyle="round", fill=c.input_border)
        track.create_line(stroke, y, x, y, width=stroke, capstyle="round", fill=ink)
        track.create_oval(x - radius, y - radius, x + radius, y + radius, outline="", fill=ink, tags="thumb")

    def choose(event):
        if str(scale["state"]) != "disabled":
            scale.focus_set()
            # Tk's coordinate form of "get" is absent from Tkinter's Scale.get().
            scale.set(scale.tk.call(scale, "get", event.x + track.winfo_x(), event.y + track.winfo_y()))

    def layout(event=None):
        line = app.typeface().metrics("linespace")
        # Keep the start of the track steady across two- and three-digit values.
        row.columnconfigure(3, minsize=app.typeface(12, bold=True).measure("250%") + 20)
        scale.configure(width=line + 2, sliderlength=line + 2)
        draw()

    value.trace_add("write", draw)
    track.bind("<Map>", draw)
    track.bind("<Configure>", draw)
    track.bind("<Button-1>", choose)
    track.bind("<B1-Motion>", choose)
    app.root.bind("<<AppearanceChanged>>", layout, add="+")
    layout()
    return scale


def set_dialogue_size(scale, size, enabled):
    # Set the state first and write through the variable. This updates both the
    # native scale and its artwork even on a disabled control or unchanged size.
    scale.configure(state="normal" if enabled else "disabled")
    scale.value.set(size)


# Source coordinates for the sample scene, shared by both subtitle editors.
# The illustration is entirely local and never uses a frame from the player.
_PINE = (0, 0, -3, 14, -2, 13, -6, 24, -4, 22, -10, 34, -8, 32, -13, 42, -7, 40, -15, 53,
         -11, 51, -18, 63, -13, 61, -22, 73, -4, 70, -4, 83, 3, 83, 3, 70, 21, 73, 13, 61,
         17, 64, 10, 50, 15, 53, 8, 40, 13, 42, 6, 31, 10, 34, 4, 22, 6, 24, 2, 13, 3, 14)
_TREES = ((8, 8, .96), (24, 25, .84), (42, -12, 1.4), (63, 22, 1), (81, 15, .89), (99, -5, 1.17))


@lru_cache(maxsize=381)
def _sky_row(y):
    """Look up the three color channels by distance from the sunset, once per source row."""
    stops = ((0, "#42417e"), (144, "#bd7797"), (243, "#ffa977"), (289, "#ed9d84"), (380, "#4b4e86"))
    for (a, first), (b, last) in zip(stops, stops[1:]):
        if y <= b:
            sky = channels(blend(first, last, (y - a) / (b - a)))
            break
    distance = [min(1, ((i / 255) ** 2 + ((y - 166) / 170) ** 2) ** .5) for i in range(256)]
    return tuple(bytes(round(base + .95 * (1 - d) * (warm + (edge - warm) * d - base)) for d in distance)
                 for base, warm, edge in zip(sky, (255, 206, 134), (255, 158, 120)))


def _landscape(canvas, width, height):
    """Center-crop an 800 by 380 scene. Only rebuild its background on resize."""
    scale = max(width / 800, height / 380)
    left, top = (width - 800 * scale) / 2, (height - 380 * scale) / 2
    # Assemble the smooth sky directly in Tk's in-memory PPM format. Using
    # byte translations avoids a Python loop over every pixel on each resize.
    distance = bytes(min(255, round(abs((x - left) / scale - 494) * 255 / 250)) for x in range(width))
    pixels = bytearray(width * height * 3)
    for y in range(height):
        for channel, table in enumerate(_sky_row(round((y - top) / scale))):
            pixels[3 * y * width + channel:3 * (y + 1) * width:3] = distance.translate(table)
    data = f"P6\n{width} {height}\n255\n".encode() + pixels
    canvas.sky = tk.PhotoImage(master=canvas, data=data, format="PPM")
    canvas.create_image(0, 0, anchor="nw", image=canvas.sky)

    def polygon(color, *points):
        canvas.create_polygon(*points, fill=color, outline="", tags="scene")

    for x, y, r in ((508, 149, 38), (188, 49, 1.8), (137, 91, 2), (362, 65, 1.4), (642, 63, 1.5)):
        canvas.create_oval(x - r, y - r, x + r, y + r, fill="#fff0d4", outline="", tags="scene")
    polygon("#ba8fa5", 0, 73, 138, 88, 232, 107, 98, 99, 0, 91)
    polygon("#c899a5", 232, 103, 330, 107, 386, 115, 317, 114)
    polygon("#b98ea4", 564, 96, 690, 66, 800, 49, 800, 64, 686, 82)
    polygon("#a66a88", 0, 120, 83, 148, 155, 126, 237, 180, 319, 160, 342, 164, 398, 186, 445, 180,
            516, 192, 578, 153, 620, 160, 665, 136, 710, 145, 800, 101, 800, 243, 0, 243)
    polygon("#74517c", 0, 105, 105, 163, 180, 170, 262, 199, 325, 182, 339, 191, 407, 207, 460, 201,
            517, 210, 585, 177, 663, 167, 713, 138, 800, 122, 800, 248, 0, 248)
    polygon("#49406a", 0, 127, 64, 154, 129, 162, 181, 191, 240, 192, 294, 217, 380, 234, 498, 242,
            528, 226, 611, 213, 657, 187, 715, 176, 800, 135, 800, 252, 0, 252)
    polygon("#39365e", 0, 158, 88, 174, 143, 195, 230, 225, 316, 246, 505, 251, 0, 254)
    polygon("#39365e", 800, 161, 669, 202, 597, 237, 539, 252, 800, 252)
    polygon("#ffcf9b", 460, 253, 557, 253, 512, 259, 460, 259, 502, 265, 445, 267, 521, 272,
            459, 278, 504, 280, 540, 287, 423, 291, 492, 296, 564, 301, 455, 303, 552, 309,
            503, 316, 483, 302, 431, 296, 502, 286, 474, 278, 505, 265)
    polygon("#946375", 0, 262, 321, 256, 117, 274, 343, 280, 82, 294, 0, 315)
    polygon("#946375", 800, 257, 604, 262, 713, 271, 570, 280, 717, 289, 572, 302, 800, 314)

    def forest(color, groups):
        for x, y, size in groups:
            for dx, dy, factor in _TREES:
                origin = x + dx * size, y + dy * size
                polygon(color, *(origin[i % 2] + value * factor * size for i, value in enumerate(_PINE)))

    far, near = "#262749", "#141b35"
    polygon(far, 0, 206, 137, 230, 222, 270, 346, 313, 0, 361)
    polygon(far, 800, 213, 661, 269, 576, 317, 800, 342)
    forest(far, ((52, 148, 1.3), (161, 198, .94), (244, 250, .63),
                 (596, 265, .62), (644, 200, .96), (724, 147, 1.28)))
    polygon(near, 0, 219, 118, 254, 266, 325, 455, 354, 615, 326, 800, 204, 800, 380, 0, 380)
    forest(near, ((-40, 103, 2.25), (125, 218, 1.48), (247, 284, .77),
                  (562, 281, .84), (631, 205, 1.52), (704, 87, 2.35)))
    canvas.scale("scene", 0, 0, scale, scale)
    canvas.move("scene", left, top)


class SubtitlePreview:
    """Show local edits immediately without changing the saved setting."""

    def __init__(self, editor, parent, position, size, *, compact=False):
        self.app, self.position, self.size, self.compact = editor.appearance, position, size, compact
        self.canvas = self.app.make(tk.Canvas, parent, bg=editor.colors.panel, width=1,
                                    height=100 if compact else 225, highlightthickness=0, takefocus=False)
        self.extent = None
        self.canvas.bind("<Configure>", self.resize)
        self.app.root.bind("<<AppearanceChanged>>", self.caption, add="+")
        self.position.trace_add("write", self.caption)
        self.size.trace_add("write", self.caption)

    def resize(self, event):
        if event.width < 2 or event.height < 2 or self.extent == (event.width, event.height):
            return
        self.extent = event.width, event.height
        self.canvas.delete("all")
        _landscape(self.canvas, event.width, event.height)
        self.caption()

    def caption(self, *_):
        canvas = self.canvas
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 2 or height < 2:
            return
        canvas.delete("caption")
        base = 14 if self.compact else max(14, min(24, self.app.root.winfo_width() * .0155))
        pixels = round(base * self.size.get() / 100)
        font = (self.app.typeface().actual("family"), -pixels, "bold")
        position = self.position.get()
        if self.compact:
            anchor, fraction = {"Top": ("n", .06), "Bottom": ("s", .94)}.get(position, ("center", .5))
        else:
            anchor, fraction = "center", {"Top": .16, "Bottom": .82}.get(position, .5)
        for x, y in ((0, 2), (-1, 0), (1, 0), (0, -1), (0, 0)):
            canvas.create_text(width / 2 + x, height * fraction + y, text="The light is fading.", anchor=anchor,
                               justify="center", width=round(width * .95), font=font, tags="caption",
                               fill="#171428" if x or y else "white")
        # Keep multi-line samples in view even at 250% and on very narrow screens.
        _, start, _, end = canvas.bbox("caption")
        canvas.move("caption", 0, max(2 - start, min(0, height - 2 - end)))


def wrapping(label):
    label.configure(width=1, justify="left", wraplength=300)
    label.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(100, e.width - 4)))
    return label


def build_subtitles(editor, page):
    app, colors = editor.appearance, editor.colors
    # Keep room for the adjustable scope divider and the three position choices.
    preview, settings = inspector_panes(editor, page, fraction=INSPECTOR_FRACTION)
    header = app.make(tk.Frame, preview, bg=colors.bg)
    header.pack(fill="x", padx=16, pady=16)
    editor.label(header, "Subtitle preview", size=11, bold=True).pack(side="left")
    editor.label(header, "Sample scene", color=colors.muted, size=9).pack(side="right")
    app.make(tk.Frame, preview, bg=colors.rule, height=1).pack(fill="x")

    form = app.make(tk.Frame, settings, bg=colors.panel)
    form.pack(fill="both", expand=True)
    editor.label(form, "Dialogue position", bg=colors.panel, size=11, bold=True).pack(
        anchor="w", pady=(0, 12))
    editor.subtitle_position = PositionSelector(editor, form)
    editor.subtitle_size = dialogue_scale(editor, form)
    stage = app.make(tk.Frame, preview, bg=colors.bg, width=240, height=200)
    stage.pack(fill="both", expand=True, padx=12, pady=12)
    position, size = editor.subtitle_position.value, editor.subtitle_size.value
    editor.subtitle_preview = SubtitlePreview(editor, stage, position, size)

    def fit_scene(event):
        width = min(event.width, round(event.height * 16 / 9))
        editor.subtitle_preview.canvas.place(relx=.5, rely=.5, anchor="center",
                                             width=width, height=round(width * 9 / 16))

    stage.bind("<Configure>", fit_scene)
    app.make(tk.Frame, preview, bg=colors.rule, height=1).pack(fill="x")
    readout = editor.label(preview, "", bold=True)
    icon(readout, app, "Subtitle Control")
    readout.pack(anchor="w", padx=16, pady=14)

    def update_readout(*_):
        readout.configure(text=f"{position.get()} · {size.get()}%")

    position.trace_add("write", update_readout)
    size.trace_add("write", update_readout)
    update_readout()
    app.make(tk.Frame, form, bg=colors.rule, height=1).pack(fill="x", pady=12)

    row = app.make(tk.Frame, form, bg=colors.panel)
    row.pack(fill="x")
    editor.scope_divider = divider = ScopeDivider(editor, row)
    editor.label(divider.controls, "Scope", bg=colors.panel, size=11, bold=True).pack(side="left")
    editor.global_override = tk.BooleanVar(page, value=editor.store.global_subtitles.get("enabled", False))
    override = editor.global_override_checkbox(divider.scope)
    override.configure(style="Switch.Panel.TCheckbutton")
    check_indicator(override, app)
    override.pack(anchor="w", expand=True)
    editor.subtitle_status = wrapping(editor.label(form, "", bg=colors.panel, bold=True))
    editor.subtitle_saved = wrapping(editor.label(form, "", bg=colors.panel, color=colors.muted))
    editor.subtitle_hint = wrapping(editor.label(form, "", bg=colors.panel, color=colors.muted))
    for label in (editor.subtitle_status, editor.subtitle_saved, editor.subtitle_hint):
        label.pack(fill="x", pady=(12, 0))
    editor.subtitle_context = None

    actions = app.make(tk.Frame, settings, bg=colors.panel)
    actions.pack(fill="x", pady=(14, 0))
    editor.subtitle_save = ttk.Button(actions, text="Apply to this show", style="Use.Accent.TButton",
                                      command=editor.save_subtitles)
    icon(editor.subtitle_save, app, "check")
    editor.subtitle_save.pack(fill="x", pady=(0, 8))
    editor.subtitle_reset = ttk.Button(actions, text="Use player settings", style="Save.TButton",
                                       command=lambda: editor.save_subtitles(True))
    editor.subtitle_reset.pack(fill="x")
