# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared layout and navigation for the Companion workbench."""
from math import hypot
import tkinter as tk
from tkinter import ttk

from appearance import blend, contrast
from desktop import WINDOWS


MODULES = {
    "Auto Shaders": "Choose shaders by video bitrate.",
    "Conf Control": "Edit and switch MPV presets.",
    "Screenshot Sorter": "Organize screenshots by show.",
    "Subtitle Control": "Adjust subtitle size and position.",
}


def split_page(page, editor, left, right):
    page.rowconfigure(0, weight=1)
    panes = []
    for column, weight in ((0, left), (2, right)):
        page.columnconfigure(column, weight=weight, uniform="panes")
        pane = editor.appearance.make(tk.Frame, page, bg=editor.colors.panel, padx=18, pady=16)
        pane.grid(row=0, column=column, sticky="nsew")
        panes.append(pane)
    editor.appearance.make(tk.Frame, page, bg=editor.colors.detail, width=1).grid(row=0, column=1, sticky="ns")
    return panes


def configure_styles(app):
    style = ttk.Style(app.root)
    c = app.colors
    # Preserve the focus element and keyboard bindings without a raised button rim.
    for name, bg, fg, focus in (("Flat.TButton", c.sidebar, c.sidebar_text, c.sidebar_focus),
                                ("Pane.TButton", c.panel, c.caption, c.focus)):
        style.configure(name, background=bg, foreground=fg, bordercolor=bg, lightcolor=bg,
                        darkcolor=bg, focuscolor=focus, padding=(10, 6), width=0)
        style.map(name, bordercolor=[("focus", focus), ("active", focus)],
                  foreground=[("disabled", c.sidebar_disabled if bg is c.sidebar else c.panel_disabled),
                              ("pressed", c.pressed_text), ("active", c.selected)],
                  background=[("disabled", bg), ("pressed", c.pressed), ("active", c.select)])
    style.configure("Appearance.Flat.TButton", padding=(5, 5), anchor="center")
    style.configure("Pane.TButton", anchor="w", font=app.typeface(11))
    selected = c.accent if contrast(c.accent, c.sidebar) >= 4.5 else c.sidebar_focus
    style.configure("Tab.Flat.TButton", padding=(7 if WINDOWS else 3, 6), font=app.typeface())
    style.configure("Current.Tab.Flat.TButton", foreground=selected, font=app.typeface(bold=True))
    style.configure("Presets.Treeview", background=c.panel, fieldbackground=c.panel,
                    foreground=c.caption, font=app.typeface(11), borderwidth=0,
                    rowheight=app.typeface(11).metrics("linespace") + 16)
    style.map("Presets.Treeview", bordercolor=[("focus", c.focus), ("!focus", c.panel)],
              lightcolor=[("focus", c.focus), ("!focus", c.panel)])


def fit_readout(editor):
    """Fit the single status line without widening the toolbar or losing the full message."""
    label = editor.connection
    font = editor.appearance.typeface()
    # The viewport can be narrower than the horizontally scrollable toolbar.
    width = min(label.winfo_width(), editor.viewport.canvas.winfo_width() - 16)
    available = max(0, width - label.icons.width() - 10)
    text = " ".join(editor.playback_status.split())
    if font.measure(text) > available:
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if font.measure(text[:mid] + "…") <= available:
                low = mid
            else:
                high = mid - 1
        text = text[:low].rstrip() + "…"
    label.configure(text=text)


def build_toolbar(editor, options):
    app, c = editor.appearance, editor.colors
    body = editor.viewport.body
    nav = app.make(tk.Frame, body, bg=c.sidebar, padx=6, pady=2)
    nav.pack(fill="x")
    app.make(tk.Frame, nav, width=1, bg=c.detail).grid(row=0, column=1, sticky="ns", padx=5, pady=6)
    gap = len(MODULES) + 2
    nav.columnconfigure(gap, weight=1, minsize=12)
    editor.navigation = {}
    editor.tab_marks = {}
    # Reserve a divider after Home and flexible space before Per-Show Settings.
    tabs = [(0, "Select Module"), *enumerate(MODULES, start=2), (gap + 1, "Per-Show Settings")]
    for column, name in tabs:
        button = ttk.Button(nav, text=name, style="Flat.TButton", command=lambda name=name: editor.open_page(name))
        button.grid(row=0, column=column, sticky="nsew", ipady=2)
        editor.navigation[name] = button
        mark = app.make(tk.Frame, nav, height=3, bg=c.sidebar)
        mark.grid(row=1, column=column, sticky="ew", padx=4)
        editor.tab_marks[name] = mark
    actions = gap + 2
    editor.reload_button = ttk.Button(nav, text="Reload", style="Flat.TButton", command=editor.reload)
    editor.reload_button.grid(row=0, column=actions)
    editor.live_button = ttk.Button(nav, style="Flat.TButton", command=editor.toggle_live)
    editor.live_button.grid(row=0, column=actions + 1)
    editor.theme_button = ttk.Button(nav, name="themes", text="Color themes", compound="image", takefocus=True,
                                     style="Appearance.Flat.TButton", command=editor.open_themes)
    editor.theme_button.grid(row=0, column=actions + 2, padx=(5, 6))
    icon(editor.navigation["Select Module"], app, "home", navigation=True)
    appearance_button(editor.theme_button, app, palette_mask)
    editor.mode_button = ttk.Button(nav, name="switch_mode", style="Appearance.Flat.TButton", compound="image",
                                    command=editor.toggle_mode)
    appearance_button(editor.mode_button, app, lambda size: mode_mask(size, not app.resources.dark))
    editor.mode_button.grid(row=0, column=actions + 3)
    for column in (actions + 2, actions + 3):
        nav.columnconfigure(column, uniform="appearance")
    editor.mode_button.grid_configure(padx=(0, 11))
    for event in ("<Enter>", "<FocusIn>", "<Leave>", "<FocusOut>"):
        editor.mode_button.bind(event, editor.describe_mode)
        editor.theme_button.bind(event, editor.describe_mode)

    app.make(tk.Frame, body, height=1, bg=c.detail).pack(fill="x")
    bar = app.make(tk.Frame, body, bg=c.sidebar, padx=6, pady=1)
    bar.pack(fill="x")
    bar.columnconfigure(0, weight=1)
    editor.playback_status = ""
    editor.connection = label = editor.label(bar, "", bg=c.sidebar, color=c.sidebar_text)
    label.configure(width=1, takefocus=False, highlightthickness=0)
    icon(label, app, "monitor", navigation=True)
    label.grid(row=0, column=0, sticky="ew", padx=10)
    label.bind("<Configure>", lambda _: fit_readout(editor))
    editor.viewport.canvas.bind("<Configure>", lambda _: fit_readout(editor), add="+")
    editor.root.bind("<<AppearanceChanged>>", lambda _: fit_readout(editor), add="+")
    editor.mode_hint = editor.label(editor.root, "", bg=c.panel, color=c.panel_text)
    editor.mode_hint.configure(padx=8, pady=4, relief="solid", borderwidth=1)
    editor.update_mode_button()
    switcher = ttk.Button(bar, text="Floating switcher", style="Flat.TButton", command=editor.open_switcher)
    editor.launch_button = ttk.Button(bar, style="Flat.TButton", text="Launch Plezy", command=editor.open_plezy)
    startup = ttk.Button(bar, text="Startup options  ▾", style="Flat.TButton", command=editor.open_startup)
    startup.bind("<Down>", editor.open_startup)
    for index, button in enumerate((switcher, editor.launch_button, startup)):
        app.make(tk.Frame, bar, width=1, bg=c.detail).grid(row=0, column=2 * index + 1, sticky="ns", pady=6)
        button.grid(row=0, column=2 * index + 2)
    app.make(tk.Frame, body, height=1, bg=c.detail).pack(fill="x")
    editor.startup_button = startup
    editor.startup_menu = app.make(tk.Menu, startup, tearoff=False, font=app.typeface(),
                                   background=c.panel, foreground=c.caption, selectcolor=c.panel_accent,
                                   activebackground=c.select, activeforeground=c.selected, borderwidth=1, relief="solid")
    editor.launch_vars = {}
    for option, label in options.items():
        value = tk.BooleanVar(editor.root, value=editor.store.launch_options.get(option, False))
        editor.launch_vars[option] = value
        if not WINDOWS:
            label = label.replace(editor.root.title(), "this app")
        editor.startup_menu.add_checkbutton(label=label, variable=value,
                                            command=lambda key=option: editor.save_launch_option(key))
    if not WINDOWS:
        # X11 menus otherwise show a blank space for every unchecked option.
        menu = editor.startup_menu
        menu_indicators(menu, app)
        app.root.bind("<<AppearanceChanged>>", lambda _: menu_indicators(menu, app), add="+")


def menu_indicators(menu, app):
    size = max(12, app.typeface().metrics("linespace"))
    if getattr(menu, "indicator_key", None) == (app.colors, size):
        return
    menu.indicator_key = (app.colors, size)
    menu.images = []
    for selected in (False, True):
        image = tk.PhotoImage(master=menu, width=size + 12, height=size + 10)
        image.put(app.colors.strong, to=(3, 6, size + 1, size + 4))
        image.put(app.colors.panel, to=(4, 7, size, size + 3))
        if selected:
            image.put(app.colors.panel_accent, to=(6, 9, size - 2, size + 1))
        menu.images.append(image)
    for index in range(menu.index("end") + 1):
        menu.entryconfigure(index, indicatoron=False, image=menu.images[0],
                            selectimage=menu.images[1], compound="left")


def build_home(editor, page):
    ModuleCards(editor, page)


class ModuleCards:
    """Size the home grid to the visible viewport, even when the toolbar scrolls."""

    def __init__(self, editor, page):
        self.app = app = editor.appearance
        self.viewport = editor.viewport.canvas
        self.heading = editor.label(page, "Select Module", size=16, bold=True)
        self.heading.pack(anchor="w")
        self.group = app.make(tk.Frame, page, name="module_list", bg=app.colors.bg)
        self.group.pack(anchor="w")
        self.cards = []
        self.hover = None
        self.width = None
        # Keep native Tab, Space and Return handling under the drawn card face.
        for name in MODULES:
            button = ttk.Button(self.group, text=name, takefocus=True, command=lambda n=name: editor.open_page(n))
            face = app.make(tk.Canvas, button, bg=app.colors.bg, highlightthickness=0, cursor="hand2")
            face.place(relwidth=1, relheight=1, bordermode="outside")
            self.cards.append(face)
            face.bind("<Enter>", self.enter)
            face.bind("<Leave>", self.leave)
            face.bind("<ButtonPress-1>", lambda event: event.widget.master.focus_set())
            face.bind("<ButtonRelease-1>", self.release)
            for event in ("<FocusIn>", "<FocusOut>"):
                button.bind(event, lambda _, card=face: self.outline(card))
        self.viewport.bind("<Configure>", self.resize, add="+")
        app.root.bind("<<AppearanceChanged>>", self.layout, add="+")
        self.layout()

    def enter(self, event):
        self.hover = event.widget
        self.outline(event.widget)

    def leave(self, event):
        self.hover = None
        self.outline(event.widget)

    @staticmethod
    def release(event):
        face = event.widget
        if 0 <= event.x < face.winfo_width() and 0 <= event.y < face.winfo_height():
            face.master.invoke()

    def outline(self, face):
        c = self.app.colors
        focused = self.app.root.focus_get() == face.master
        color = c.focus if focused else c.panel_accent if self.hover == face else c.strong
        if (focused or self.hover == face) and contrast(color, c.panel) < 3:
            color = c.panel_text
        face.itemconfigure("edge", outline=color, width=3 if focused else 2 if self.hover == face else 1)

    def resize(self, event):
        if event.width != self.width:
            self.layout()

    def layout(self, event=None):
        self.width = self.viewport.winfo_width()
        if self.width <= 1:
            return
        unit = self.app.typeface().metrics("linespace")
        title = self.app.typeface(13, bold=True)
        gap = round(unit * .7)
        margin = min(round(unit * 1.8), self.width // 30)
        self.heading.pack_configure(padx=margin, pady=(margin, unit))
        width = max(1, self.width - 2 * margin)
        # Keep the longest title intact before switching to a single column.
        minimum = max(title.measure(name) for name in MODULES) + 5 * unit
        columns = 2 if width >= 2 * minimum + gap else 1
        cell = (width - gap * (columns - 1)) // columns
        height = max(self.draw(face, cell, unit, title) for face in self.cards)
        for index, face in enumerate(self.cards):
            row, column = divmod(index, columns)
            face.master.place(x=column * (cell + gap), y=row * (height + gap), width=cell, height=height)
            face.move("content", 0, height // 2)
            edge = rounded(face, 2, 2, cell - 2, height - 2, gap, fill=self.app.colors.panel, tags="edge")
            face.tag_lower(edge)
            self.outline(face)
        rows = len(self.cards) // columns
        self.group.configure(width=width, height=rows * height + (rows - 1) * gap)
        self.group.pack_configure(padx=margin, pady=(0, margin))

    def draw(self, face, width, unit, title):
        app, c = self.app, self.app.colors
        name = face.master["text"]
        face.delete("all")
        compact = width < 21 * unit
        pad = unit // 2 if compact else round(1.4 * unit)
        size = 2 * unit if compact else 3 * unit
        x = size + 2 * pad
        right = width - pad
        wrap = max(1, right - unit - x)
        face.create_text(x, 0, anchor="nw", text=name, font=title, width=wrap, fill=c.panel_text, tags="title")
        y = face.bbox("title")[3] + unit // 3
        face.create_text(x, y, anchor="nw", text=MODULES[name], font=app.typeface(), width=wrap,
                         fill=c.panel_muted, tags="description")
        text_height = face.bbox("description")[3]
        face.move("all", 0, -text_height // 2)
        ink = c.panel_accent if contrast(c.panel_accent, c.panel) >= 3 else c.panel_text
        module_icon(face, name, size, ink, c.panel, app.typeface(9 if compact else 13, bold=True), pad, -size // 2)
        r = unit // 3
        face.create_line(right - r, -r, right, 0, right - r, r, fill=c.panel_text, width=max(2, unit / 9))
        face.addtag_all("content")
        return max(size, text_height) + 2 * unit


def rounded(canvas, x, y, right, bottom, radius, **options):
    r = radius
    return canvas.create_polygon(
        x + r, y, x + r, y, right - r, y, right - r, y, right, y,
        right, y + r, right, y + r, right, bottom - r, right, bottom - r, right, bottom,
        right - r, bottom, right - r, bottom, x + r, bottom, x + r, bottom, x, bottom,
        x, bottom - r, x, bottom - r, x, y + r, x, y + r, x, y, smooth=True, **options)


def module_icon(canvas, name, size, ink, bg, font, left=0, top=0):
    """Draw the same pictogram on the home screen and in a theme preview."""
    stroke = max(1, size / 22)
    if name == "Conf Control":
        for x, y in ((16, 12), (33, 24), (21, 36)):
            canvas.create_line(4, y, 44, y, width=stroke, fill=ink, tags="module_icon")
            canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=bg, outline=ink, width=stroke, tags="module_icon")
    elif name == "Subtitle Control":
        canvas.create_rectangle(3, 9, 45, 39, width=stroke, outline=ink, tags="module_icon")
        canvas.create_text(24, 24, text="CC", font=font, fill=ink, tags="module_icon")
    elif name == "Screenshot Sorter":
        canvas.create_rectangle(3, 7, 45, 41, width=stroke, outline=ink, tags="module_icon")
        canvas.create_oval(29, 13, 36, 20, width=stroke, outline=ink, tags="module_icon")
        canvas.create_line(4, 34, 16, 20, 28, 33, 35, 26, 44, 35, width=stroke, fill=ink, tags="module_icon")
    else:
        canvas.create_polygon(3, 16, 24, 6, 45, 16, 24, 26, fill="", outline=ink, width=stroke, tags="module_icon")
        for y in (24, 32):
            canvas.create_line(3, y, 24, y + 10, 45, y, fill=ink, width=stroke, tags="module_icon")
    canvas.scale("module_icon", 0, 0, size / 48, size / 48)
    canvas.move("module_icon", left, top)
    canvas.dtag("module_icon")


def appearance_button(button, app, mask_for):
    def activate(event):
        button.invoke()
        return "break"

    button.bind("<Return>", activate)

    def refresh(event=None):
        c = app.colors
        size = max(19, round(app.typeface().metrics("linespace") * 19 / 17))
        mask = mask_for(size)

        def render(ink, background):
            shades = [blend(background, ink, i / 16) for i in range(17)]
            image = tk.PhotoImage(master=button, width=size, height=size)
            image.put(" ".join("{" + " ".join(shades[i] for i in row) + "}" for row in mask))
            return image

        button.icons = (render(c.sidebar_text, c.sidebar), "disabled", render(c.sidebar_disabled, c.sidebar),
                        "pressed", render(c.pressed_text, c.pressed), "active", render(c.selected, c.select))
        button.configure(image=button.icons)

    app.root.bind("<<AppearanceChanged>>", refresh, add="+")
    refresh()


def mode_mask(size, sun):
    """Rasterize the shared 24-unit, two-unit stroke icons with rounded tips."""
    scale = size / 24

    def coverage(x, y):
        if sun:
            x, y = sorted((abs(x - 12), abs(y - 12)))
            diagonal = min(7.07, max(6, (x + y) / 2))
            distance = min(abs(hypot(x, y) - 4), hypot(x, y - min(10, max(8, y))),
                           hypot(x - diagonal, y - diagonal))
        else:
            # Both circular arcs join at (11.2, 3) and (21, 12.8).
            distance = min(hypot(x - 11.2, y - 3), hypot(x - 21, y - 12.8))
            for radius, center in ((9, 11.964), (7, 16.8)):
                dx, dy = x - center, y - (24 - center)
                length = hypot(dx, dy)
                if dx - dy <= (8.2 - 2 * (center - 12)) * length / radius:
                    distance = min(distance, abs(length - radius))
        return round(16 * min(1, max(0, .5 + scale * (1 - distance))))

    return [[coverage((x + .5) / scale, (y + .5) / scale) for x in range(size)] for y in range(size)]


def palette_mask(size):
    """Antialias the rounded palette, thumb cutout and four paint wells at the current text size."""
    scale = size / 20
    wells = ((4.5, 10.5), (6.6, 5.8), (11.8, 4.8), (15.5, 8.5))

    def coverage(x, y):
        edge = 9.25 - hypot(x - 10, y - 10)
        thumb = hypot(x - 14, y - 14.6) - 3.8
        # Round the two corners where the thumb cutout meets the rim.
        distance = min(edge, thumb) - max(0, 4 - abs(edge - thumb)) ** 2 / 16
        distance = min(distance, 1.5 - distance)
        for cx, cy in wells:
            distance = max(distance, 1.3 - hypot(x - cx, y - cy))
        return round(16 * min(1, max(0, .5 + scale * distance)))

    return [[coverage((x + .5) / scale, (y + .5) / scale) for x in range(size)] for y in range(size)]


# Small line icons in a 16-unit grid. Text remains the accessible control name.
PATHS = {
    "home": ((1, 8, 8, 1, 15, 8), (3, 6, 3, 14, 6, 14, 6, 10, 10, 10, 10, 14, 13, 14, 13, 6)),
    "monitor": ((1, 2, 15, 2, 15, 11, 1, 11, 1, 2), (8, 11, 8, 14), (5, 14, 11, 14)),
    "file": ((3, 1, 9, 1, 13, 5, 13, 15, 3, 15, 3, 1), (9, 1, 9, 5, 13, 5)),
    "copy": ((6, 1, 14, 1, 14, 11, 6, 11, 6, 1), (3, 5, 2, 5, 2, 15, 10, 15, 10, 14)),
    "star": ((8, 1, 10, 6, 15, 6, 11, 9, 12, 14, 8, 11, 4, 14, 5, 9, 1, 6, 6, 6, 8, 1),),
    "delete": ((2, 4, 14, 4), (4, 4, 5, 14, 11, 14, 12, 4), (6, 4, 6, 1, 10, 1, 10, 4), (8, 7, 8, 11)),
}


def icon(widget, app, name, navigation=False):
    def refresh(event=None):
        c = app.colors
        scale = app.typeface().metrics("linespace") / 16
        size = round(16 * scale)
        stroke = max(1, round(scale))

        def render(ink):
            image = tk.PhotoImage(master=widget, width=size + 6, height=size + stroke)
            for path in PATHS[name]:
                points = [(round(x * scale), round(y * scale)) for x, y in zip(path[::2], path[1::2])]
                for (x, y), (end_x, end_y) in zip(points, points[1:]):
                    steps = max(abs(end_x - x), abs(end_y - y), 1)
                    for i in range(steps + 1):
                        a = x + round(i * (end_x - x) / steps)
                        b = y + round(i * (end_y - y) / steps)
                        image.put(ink, to=(a, b, a + stroke, b + stroke))
            return image

        normal = render(c.sidebar_text if navigation else c.caption)
        if isinstance(widget, ttk.Button):
            widget.icons = (normal, "disabled", render(c.panel_disabled), "pressed", render(c.pressed_text),
                            "active", render(c.selected))
        else:
            widget.icons = normal
        widget.configure(image=widget.icons, compound="left")

    app.root.bind("<<AppearanceChanged>>", refresh, add="+")
    refresh()
