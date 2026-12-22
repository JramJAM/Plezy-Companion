# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared layout and navigation for the Companion workbench."""
from math import hypot
import tkinter as tk
from tkinter import ttk

from appearance import blend, contrast
from desktop import WINDOWS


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
    """Share the second line with the detail, wrapping both without losing messages."""
    # The module below may scroll horizontally. Keep the text readable at
    # the left edge even when the canvas is narrower than the toolbar.
    width = min(editor.active_label.master.winfo_width(), editor.viewport.shell.winfo_width() - 54)
    icon_space = editor.appearance.typeface().metrics("linespace") + 12
    editor.active_label.configure(wraplength=max(120, width - icon_space))
    detail = editor.status["text"]
    reserve = min(width // 2, editor.appearance.typeface().measure(detail) + 18) if detail else 16
    editor.connection.configure(wraplength=max(120, width - reserve - 4))
    editor.status.configure(wraplength=max(80, width - editor.connection.winfo_reqwidth() - 16))


def build_toolbar(editor, options):
    app, c = editor.appearance, editor.colors
    body = editor.viewport.body
    nav = app.make(tk.Frame, body, bg=c.sidebar, padx=6, pady=2)
    nav.pack(fill="x")
    nav.columnconfigure(len(editor.pages), weight=1)
    editor.navigation = {}
    editor.tab_marks = {}
    for column, name in enumerate(editor.pages):
        button = ttk.Button(nav, text=name, style="Flat.TButton", command=lambda name=name: editor.open_page(name))
        button.grid(row=0, column=column, sticky="nsew", ipady=2)
        editor.navigation[name] = button
        mark = app.make(tk.Frame, nav, height=3, bg=c.sidebar)
        mark.grid(row=1, column=column, sticky="ew", padx=4)
        editor.tab_marks[name] = mark
    actions = len(editor.pages) + 1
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
    readout = app.make(tk.Frame, bar, bg=c.sidebar, takefocus=True, highlightthickness=1,
                       highlightbackground=c.sidebar, highlightcolor=c.sidebar_focus)
    readout.grid(row=0, column=0, sticky="ew", padx=10)
    readout.columnconfigure(1, weight=1)
    editor.active_label = editor.label(readout, "", bg=c.sidebar, color=c.sidebar_text)
    editor.active_label.grid(row=0, column=0, columnspan=2, sticky="ew")
    editor.active_label.configure(width=1, justify="left", pady=0)
    icon(editor.active_label, app, "monitor", navigation=True)
    editor.connection = editor.label(readout, "", bg=c.sidebar, color=c.sidebar_text, bold=True)
    editor.connection.configure(justify="left", pady=0, wraplength=180)
    editor.connection.grid(row=1, column=0, sticky="w")
    editor.status = editor.label(readout, "", bg=c.sidebar, color=c.sidebar_text)
    editor.status.configure(width=1, justify="left", pady=0)
    editor.status.grid(row=1, column=1, sticky="ew", padx=(8, 0))
    readout.bind("<Configure>", lambda _: fit_readout(editor))
    editor.viewport.shell.bind("<Configure>", lambda _: fit_readout(editor), add="+")
    readout.bind("<Return>", editor.show_status)
    readout.bind("<space>", editor.show_status)
    for label in (editor.active_label, editor.connection, editor.status):
        label.configure(cursor="hand2")
        label.bind("<Button-1>", editor.show_status)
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
    editor.label(page, "Select Module", size=21, bold=True).pack(anchor="w", padx=36, pady=(30, 20))
    modules = (("Conf Control", "Edit MPV presets and switch them during playback."),
               ("Subtitle Control", "Set dialogue position and size for a video or show."),
               ("Screenshot Sorter", "Automatically sort new screenshots into folders by show."),
               ("Auto Shaders", "Choose a shader for each video based on its average bitrate."))
    app, colors = editor.appearance, editor.colors
    # Expose the same border around the list and between its rows.
    module_list = app.make(tk.Frame, page, name="module_list", bg=colors.strong, padx=1, pady=1)
    module_list.pack(fill="x", padx=36, pady=(0, 24))
    for i, (name, description) in enumerate(modules):
        bg = colors.row_background(i)
        card = app.make(tk.Frame, module_list, bg=bg, pady=4)
        card.pack(fill="x", pady=(1 if i else 0, 0))
        icon = app.make(tk.Canvas, card, bg=bg, width=56, height=56, highlightthickness=0)
        icon.pack(side="left", padx=20)
        draw_icon(icon, i, app)
        action = ttk.Button(card, text=f"Open {name}", command=lambda name=name: editor.open_page(name),
                            style="TButton" if i else "Accent.TButton", width=-23)
        action.pack(side="right", padx=20)
        title = editor.label(card, name, bg=bg, size=14, bold=True)
        title.pack(anchor="w", pady=(22, 1))
        note = editor.label(card, description, bg=bg, color=colors.muted)
        note.pack(anchor="w", pady=(0, 22), padx=(0, 12))
        for widget in (icon, title, note, card):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _, button=action: button.invoke())


def draw_icon(canvas, index, app):
    """Keep the module pictograms tied to the active theme and text scale."""
    def draw(event=None):
        size = app.typeface().metrics("linespace") * 3
        canvas.configure(width=size, height=size)
        canvas.delete("all")
        ink = app.colors.panel_accent
        if contrast(ink, canvas["bg"]) < 3:
            ink = app.colors.panel_text
        module_icon(canvas, index, size, ink, canvas["bg"], app.typeface(13, bold=True))
    app.root.bind("<<AppearanceChanged>>", draw, add="+")
    draw()


def module_icon(canvas, index, size, ink, bg, font, left=0, top=0):
    """Draw the same pictogram on the home screen and in a theme preview."""
    stroke = max(1, size / 22)
    if index == 0:
        for x, y in ((16, 12), (33, 24), (21, 36)):
            canvas.create_line(4, y, 44, y, width=stroke, fill=ink, tags="module_icon")
            canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=bg, outline=ink, width=stroke, tags="module_icon")
    elif index == 1:
        canvas.create_rectangle(3, 9, 45, 39, width=stroke, outline=ink, tags="module_icon")
        canvas.create_text(24, 24, text="CC", font=font, fill=ink, tags="module_icon")
    elif index == 2:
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
