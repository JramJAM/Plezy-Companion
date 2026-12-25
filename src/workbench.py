# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared layout and navigation for the Companion workbench."""
from functools import lru_cache
from math import hypot
import tkinter as tk
from tkinter import ttk

from appearance import blend, contrast
from desktop import WINDOWS, shift_only
from theme_dialogs import show_license
from viewport import Viewport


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
        pane = editor.appearance.make(tk.Frame, page, bg=editor.colors.bg)
        pane.grid(row=0, column=column, sticky="nsew")
        panes.append(pane)
    editor.appearance.make(tk.Frame, page, bg=editor.colors.rule, width=1).grid(
        row=0, column=1, sticky="ns", padx=16)
    return panes


def configure_styles(app):
    style = ttk.Style(app.root)
    c = app.colors
    for name, bg, fg, focus, border in (
        ("Flat.TButton", c.navigation, c.sidebar_text, c.navigation_edge, c.navigation),
        ("Current.Tab.Flat.TButton", c.highlight, c.highlight_text, c.navigation_edge, c.highlight),
        ("Action.Flat.TButton", c.navigation, c.sidebar_text, c.navigation_edge, c.navigation_edge),
        ("Pane.TButton", c.bg, c.text, c.focus, c.input_border),
        ("Appearance.Flat.TButton", c.bg, c.text, c.focus, c.bg),
    ):
        disabled = c.sidebar_disabled if bg is c.navigation else c.panel_disabled
        style.configure(name, background=bg, foreground=fg, bordercolor=border, lightcolor=bg,
                        darkcolor=bg, focuscolor=focus, padding=(6, 5), width=0)
        style.map(name, bordercolor=[("disabled", disabled), ("focus", focus), ("active", focus)],
                  foreground=[("disabled", disabled), ("pressed", c.pressed_text), ("active", c.selected)],
                  background=[("disabled", bg), ("pressed", c.pressed), ("active", c.select)],
                  focuscolor=[("pressed", c.pressed_text), ("active", c.selected)])
    style.configure("Pane.TButton", anchor="w", padding=(12, 5), font=app.typeface(10))
    style.configure("Action.Flat.TButton", padding=(4, 5), font=app.typeface(10))
    style.configure("Toggle.Action.Flat.TButton", padding=2)
    style.configure("Tab.Flat.TButton", anchor="w", padding=(14, 10), font=app.typeface(12))
    style.configure("Current.Tab.Flat.TButton", padding=(14, 10), anchor="w", font=app.typeface(12, bold=True))
    style.configure("Presets.Treeview", background=c.bg, fieldbackground=c.bg,
                    foreground=c.text, font=app.typeface(), borderwidth=0,
                    rowheight=app.typeface().metrics("linespace") + 16)
    style.map("Presets.Treeview", bordercolor=[("focus", c.focus), ("!focus", c.bg)],
              lightcolor=[("focus", c.focus), ("!focus", c.bg)],
              background=[("selected", c.highlight)], foreground=[("selected", c.highlight_text)])
    style.configure("Save.TButton", padding=(9, 7), width=0, background=c.bg, foreground=c.text,
                    lightcolor=c.bg, darkcolor=c.bg, bordercolor=c.input_border, font=app.typeface(11))
    style.configure("Watch.Accent.TButton", font=app.typeface(14, bold=True))
    # Retain the native checkbox bindings, focus and accessible name. The
    # large Clam indicator otherwise looks like a close action when selected.
    style.layout("Heading.App.TCheckbutton", [
        ("Checkbutton.focus", {"sticky": "nswe", "children": [("Checkbutton.label", {"sticky": "nswe"})]})
    ])
    style.configure("Heading.App.TCheckbutton", font=app.typeface(15, bold=True), foreground=c.heading)
    style.configure("Use.Accent.TButton", padding=(10, 7), width=0, font=app.typeface(11, bold=True))
    style.configure("Deband.App.TCheckbutton", font=app.typeface(11, bold=True), foreground=c.heading)


def fit_readout(editor):
    """Fit the single status line without widening the header or losing the full message."""
    label = editor.connection
    font = editor.appearance.typeface(12)
    # The viewport can be narrower than the horizontally scrollable header.
    width = min(label.winfo_width(), editor.viewport.canvas.winfo_width() - 2 * editor.margin)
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


class SidebarClick:
    """Route the client corner before a scrolled control can handle the press."""

    def __init__(self, sidebar):
        self.root = sidebar.editor.root
        self.capture = None
        tag = "CompanionCorner"
        widgets = [sidebar.viewport.shell]
        self.root.bindtags((tag, *self.root.bindtags()))
        while widgets:
            widget = widgets.pop()
            widget.bindtags((tag, *widget.bindtags()))
            widgets.extend(widget.winfo_children())
        for event, callback in (("<ButtonPress>", self.press), ("<ButtonRelease>", self.release),
                                ("<Motion>", self.motion), ("<Leave>", self.leave)):
            self.root.bind_class(tag, event, callback)
        self.root.bind("<KeyPress>", self.key_press, add="+")
        for event in ("<KeyRelease>", "<FocusOut>", "<Deactivate>", "<MouseWheel>"):
            self.root.bind(event, self.cancel, add="+")
        self.root.bind("<Unmap>", self.unmap, add="+")

    def bounds(self):
        root = self.root
        return root.winfo_rootx(), root.winfo_rooty(), round(root.winfo_fpixels("1i") / 12)

    def inside(self, event):
        x, y, size = self.bounds()
        return x <= event.x_root < x + size and y <= event.y_root < y + size

    def owns_grab(self):
        return str(self.root.tk.call("grab", "current", self.root)) == str(self.capture)

    def cancel(self, event=None):
        if self.capture is not None:
            if self.owns_grab():
                self.capture.grab_release()
            self.capture = None

    def key_press(self, event):
        if event.keysym not in ("Shift_L", "Shift_R"):
            self.cancel()

    def unmap(self, event):
        if event.widget in (self.root, self.capture):
            self.cancel()

    def leave(self, event):
        if self.capture is not None and (event.widget is self.root or not self.inside(event)):
            self.cancel()

    def press(self, event):
        self.cancel()
        if (event.num == 1 and shift_only(event.state) and not event.state & 0x100
                and self.inside(event) and not self.root.tk.call("grab", "current", self.root)):
            event.widget.grab_set()
            self.capture = event.widget
            self.start = event.x_root, event.y_root
            return "break"

    def valid(self, event):
        # A final motion can arrive with Button1 already clear. Allow normal
        # pointer jitter up to the drag threshold, even on that last motion.
        threshold = round(self.root.winfo_fpixels("1i") / 24)
        dx, dy = event.x_root - self.start[0], event.y_root - self.start[1]
        return (max(abs(dx), abs(dy)) < threshold and self.inside(event)
                and shift_only(event.state) and self.owns_grab())

    def motion(self, event):
        if self.capture is not None and not self.valid(event):
            self.cancel()

    def release(self, event):
        if self.capture is None:
            return
        valid = event.num == 1 and self.valid(event)
        self.cancel()
        if valid:
            show_license(self.root)
        return "break"


class Sidebar:
    """Use the same focusable buttons and commands at both widths."""

    def __init__(self, editor, options):
        self.editor = editor
        self.collapsed = self.manual_collapse = self.narrow = False
        app, c = editor.appearance, editor.colors
        self.viewport = Viewport(editor.root, app, sidebar=True)
        nav = self.viewport.body
        app.configure(nav, bg=c.navigation)
        nav.columnconfigure(1, weight=1)
        editor.navigation = {}
        editor.tab_marks = {}
        names = ("Select Module", *MODULES, "Per-Show Settings")
        for row, name in enumerate(names):
            button = ttk.Button(nav, text=name, style="Tab.Flat.TButton", takefocus=True,
                                command=lambda name=name: editor.open_page(name))
            editor.navigation[name] = button
            icon(button, app, "home" if not row else name, navigation=True)
            editor.tab_marks[name] = app.make(tk.Frame, nav, width=6, bg=c.navigation)
            if not row:
                self.toggle = ttk.Button(nav, style="Toggle.Action.Flat.TButton", takefocus=True,
                                         compound="image", command=self.toggle_width)
                icon(self.toggle, app, "collapse", navigation=True)

        nav.rowconfigure(len(names) + 1, weight=1)
        actions = self.actions = app.make(tk.Frame, nav, bg=c.navigation)
        actions.grid(row=len(names) + 2, column=0, columnspan=3, sticky="ew")
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        app.make(tk.Frame, actions, height=1, bg=c.rule).grid(row=0, column=0, columnspan=2, sticky="ew", pady=8)

        def action(text, symbol, command, row, column=0, span=2):
            button = ttk.Button(actions, text=text, style="Action.Flat.TButton", command=command)
            button.grid(row=row, column=column, columnspan=span, sticky="ew", padx=3, pady=4)
            icon(button, app, symbol, navigation=True)
            return button

        editor.switcher_button = action("Floating switcher", "switcher", editor.open_switcher, 1)
        editor.reload_button = action("Reload", "reload", editor.reload, 2, 0, 1)
        editor.launch_button = action("Launch Plezy", "play", editor.open_plezy, 2, 1, 1)
        editor.startup_button = action("Startup options  ▾", "power", editor.open_startup, 4)
        editor.live_button = action("Enable live switching", "live", editor.toggle_live, 5)
        editor.live_button.grid_configure(pady=(10, 4), ipady=2)
        self.buttons = (*editor.navigation.values(), editor.switcher_button, editor.reload_button,
                        editor.launch_button, editor.startup_button, editor.live_button)
        for button in (*self.buttons, self.toggle):
            for event in ("<Enter>", "<FocusIn>", "<Leave>", "<FocusOut>"):
                button.bind(event, self.hint)
        self.layout()
        self.click = SidebarClick(self)
        app.root.bind("<<AppearanceChanged>>", self.layout, add="+")
        app.root.bind("<Configure>", self.resize, add="+")
        startup_menu(editor, options)

    def hint(self, event):
        e = self.editor
        e.mode_hint.place_forget()
        if event.type in (tk.EventType.Leave, tk.EventType.FocusOut):
            return
        if self.collapsed or event.widget is self.toggle:
            button = event.widget
            x = self.viewport.shell.winfo_width() + 4
            y = button.winfo_rooty() - e.root.winfo_rooty() + button.winfo_height() // 2
            y = min(max(20, y), e.root.winfo_height() - 20)
            e.mode_hint.configure(text=button["text"], wraplength=0)
            e.mode_hint.place(x=x, y=y, anchor="w")
            e.mode_hint.lift()

    def resize(self, event):
        if event.widget is self.editor.root and self.narrow != (event.width < self.breakpoint):
            self.layout()

    def toggle_width(self):
        self.manual_collapse = self.collapsed = not self.collapsed
        self.editor.mode_hint.place_forget()
        self.layout()
        self.viewport.home()
        self.editor.viewport.home()

    def layout(self, event=None):
        e = self.editor
        font = e.appearance.typeface(12, bold=True)
        reserve = max(font.measure(n) for n in e.navigation) + font.metrics("linespace") + 66
        # Large text can otherwise consume the entire minimum-size window.
        # Restore a temporarily folded sidebar when room returns.
        self.breakpoint = reserve + 240
        width = e.root.winfo_width()
        narrow = 1 < width < self.breakpoint
        if narrow != self.narrow:
            self.narrow = narrow
            self.collapsed = narrow or self.manual_collapse
        compact = self.collapsed
        for button in self.buttons:
            button.configure(compound="image" if compact else "left")
        self.toggle.configure(text="Expand sidebar" if compact else "Collapse sidebar")
        self.toggle.state(["selected" if compact else "!selected"])
        self.toggle.grid(row=0, column=0 if compact else 2, columnspan=3 if compact else 1,
                         padx=0 if compact else (0, 10), pady=(14, 0))
        for row, (name, button) in enumerate(e.navigation.items()):
            top = (14, 0) if not row and not compact else 0
            button.grid(row=row + compact, column=1, columnspan=2 if row or compact else 1, sticky="nsew", pady=top)
            e.tab_marks[name].grid(row=row + compact, column=0, sticky="ns", pady=top)
        self.actions.grid_configure(padx=4 if compact else 15, pady=(0, 16))
        e.reload_button.grid_configure(columnspan=2 if compact else 1)
        e.launch_button.grid_configure(row=3 if compact else 2, column=0 if compact else 1,
                                      columnspan=2 if compact else 1)
        self.viewport.body.columnconfigure(1, minsize=0 if compact else reserve - self.toggle.winfo_reqwidth() - 10)
        self.viewport.schedule()


def build_header(editor):
    app, c = editor.appearance, editor.colors
    bar = app.make(tk.Frame, editor.viewport.body, bg=c.bg)
    bar.pack(fill="x", padx=editor.margin, pady=(18, 20))
    bar.columnconfigure(0, weight=1)
    editor.heading = editor.label(bar, "", size=30, bold=True, color=c.heading)
    editor.heading.grid(row=0, column=0, sticky="w")
    editor.theme_button = ttk.Button(bar, name="themes", text="Color themes", compound="image", takefocus=True,
                                     style="Appearance.Flat.TButton", command=editor.open_themes)
    editor.theme_button.grid(row=0, column=1, padx=(0, 6))
    appearance_button(editor.theme_button, app, palette_mask)
    editor.mode_button = ttk.Button(bar, name="switch_mode", style="Appearance.Flat.TButton", compound="image",
                                    command=editor.toggle_mode)
    appearance_button(editor.mode_button, app, lambda size: mode_mask(size, not app.resources.dark))
    editor.mode_button.grid(row=0, column=2)
    for event in ("<Enter>", "<FocusIn>", "<Leave>", "<FocusOut>"):
        editor.mode_button.bind(event, editor.describe_mode)
        editor.theme_button.bind(event, editor.describe_mode)

    editor.playback_status = ""
    editor.connection = label = editor.label(bar, "", size=12)
    label.configure(width=1, takefocus=False, highlightthickness=0)
    icon(label, app, "monitor")
    label.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 18))
    app.make(tk.Frame, bar, height=1, bg=c.rule).grid(row=2, column=0, columnspan=3, sticky="ew")
    label.bind("<Configure>", lambda _: fit_readout(editor))

    def details(event):
        tip = editor.mode_hint
        tip.place_forget()
        if event.type == tk.EventType.Enter and label["text"].endswith("…"):
            x = label.winfo_rootx() - editor.root.winfo_rootx()
            y = label.winfo_rooty() - editor.root.winfo_rooty() + label.winfo_height() + 3
            tip.configure(text=editor.playback_status, justify="left",
                          wraplength=max(160, editor.root.winfo_width() - max(0, x) - 40))
            tip.place(x=max(0, x), y=y)
            tip.lift()

    label.bind("<Enter>", details)
    label.bind("<Leave>", details)

    def resize(event=None):
        width = editor.viewport.canvas.winfo_width() - 2 * editor.margin
        size = 30 if width > 32 * app.typeface().metrics("linespace") else 18
        editor.heading.configure(font=app.typeface(size, bold=True), wraplength=max(170, width - 110))
        fit_readout(editor)

    editor.viewport.canvas.bind("<Configure>", resize, add="+")
    editor.root.bind("<<AppearanceChanged>>", resize, add="+")
    editor.mode_hint = editor.label(editor.root, "", bg=c.panel, color=c.panel_text)
    editor.mode_hint.configure(padx=8, pady=4, relief="solid", borderwidth=1)
    editor.update_mode_button()


def startup_menu(editor, options):
    app, c = editor.appearance, editor.colors
    startup = editor.startup_button
    startup.bind("<Down>", editor.open_startup)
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
    """Size the home grid to the visible viewport, even when the header scrolls."""

    def __init__(self, editor, page):
        self.app = app = editor.appearance
        self.viewport = editor.viewport.canvas
        self.margin = editor.margin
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
        margin = self.margin
        width = max(9 * unit, self.width - 2 * margin)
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
        module_icon(face, name, size, ink, c.panel, pad, -size // 2)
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


def module_icon(canvas, name, size, ink, bg, left, top):
    """Share icon geometry between navigation, home and the theme picker."""
    scale = size / 16
    stroke = max(1, scale)
    for path in PATHS[name]:
        points = [n * scale + (left if i % 2 == 0 else top) for i, n in enumerate(path)]
        canvas.create_line(*points, fill=ink, width=stroke, joinstyle="round", capstyle="round")
    for x, y, r in RINGS.get(name, ()):
        canvas.create_oval(left + (x - r) * scale, top + (y - r) * scale,
                           left + (x + r) * scale, top + (y + r) * scale,
                           fill=bg, outline=ink, width=stroke)


def appearance_button(button, app, mask_for):
    def activate(event):
        button.invoke()
        return "break"

    button.bind("<Return>", activate)

    def refresh(event=None):
        c = app.colors
        size = max(19, round(app.typeface().metrics("linespace") * 1.5))
        mask = mask_for(size)

        def render(ink, background):
            image = tk.PhotoImage(master=button, width=size, height=size)
            put_mask(image, mask, ink, background)
            return image

        button.icons = (render(c.heading, c.bg), "disabled", render(c.disabled, c.bg),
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
    "check": ((3, 8, 7, 12, 13, 5),),
    "copy": ((6, 1, 14, 1, 14, 11, 6, 11, 6, 1), (3, 5, 2, 5, 2, 15, 10, 15, 10, 14)),
    "star": ((8, 1, 10, 6, 15, 6, 11, 9, 12, 14, 8, 11, 4, 14, 5, 9, 1, 6, 6, 6, 8, 1),),
    "delete": ((2, 4, 14, 4), (4, 4, 5, 14, 11, 14, 12, 4), (6, 4, 6, 1, 10, 1, 10, 4), (8, 7, 8, 11)),
    "Auto Shaders": ((1, 3, 9, 3), (12, 3, 15, 3), (1, 8, 4, 8), (7, 8, 15, 8), (1, 13, 7, 13), (10, 13, 15, 13)),
    "Conf Control": ((6, 1, 10, 1, 10, 3, 12, 4, 14, 3, 15, 6, 13, 7, 13, 9, 15, 10,
                      14, 13, 12, 12, 10, 13, 10, 15, 6, 15, 6, 13, 4, 12, 2, 13, 1, 10,
                      3, 9, 3, 7, 1, 6, 2, 3, 4, 4, 6, 3, 6, 1),),
    "Screenshot Sorter": ((2, 2, 14, 2, 15, 3, 15, 13, 14, 14, 2, 14, 1, 13, 1, 3, 2, 2),
                          (3, 12, 5, 10, 7, 11, 11, 7, 15, 11)),
    "Subtitle Control": ((2, 2, 14, 2, 15, 3, 15, 11, 14, 12, 7, 12, 4, 15, 4, 12, 2, 12, 1, 11, 1, 3, 2, 2),),
    "Per-Show Settings": ((1, 2, 15, 2), (1, 8, 3, 8), (6, 8, 15, 8), (1, 13, 10, 13), (13, 13, 15, 13)),
    "collapse": ((10, 4, 6, 8, 10, 12),),
    "expand": ((6, 4, 10, 8, 6, 12),),
    "switcher": ((6, 5, 6, 1, 15, 1, 15, 10, 11, 10), (1, 5, 11, 5, 11, 15, 1, 15, 1, 5)),
    "reload": ((12, 4, 9, 2, 5, 2, 2, 5, 2, 10, 5, 14, 10, 14, 14, 10), (12, 1, 12, 5, 8, 5)),
    "play": ((3, 1, 14, 8, 3, 15, 3, 1),),
    "power": ((8, 1, 8, 7), (4, 3, 2, 6, 2, 10, 4, 13, 8, 15, 12, 13, 14, 10, 14, 6, 12, 3)),
    "live": ((1, 5, 14, 5, 10, 1), (15, 11, 2, 11, 6, 15)),
    "plus": ((8, 1, 8, 15), (1, 8, 15, 8)),
}

RINGS = {
    "Auto Shaders": ((10.5, 3, 1.5), (5.5, 8, 1.5), (8.5, 13, 1.5)),
    "Per-Show Settings": ((4.5, 8, 1.5), (11.5, 13, 1.5)),
    "Conf Control": ((8, 8, 2.4),),
    "Screenshot Sorter": ((5, 6, 1.2),),
}


@lru_cache(maxsize=64)
def line_mask(name, size):
    """Rasterize strokes once per size, independently of the active theme."""
    scale = size / 16
    rows = [[0] * size for _ in range(size)]
    radius = max(.7, .68 * scale)
    pad = int(radius) + 2
    for path in PATHS[name]:
        points = [(x * scale, y * scale) for x, y in zip(path[::2], path[1::2])]
        for (a, b), (x, y) in zip(points, points[1:]):
            dx, dy = x - a, y - b
            length = dx * dx + dy * dy
            for j in range(max(0, int(min(b, y)) - pad), min(size, int(max(b, y)) + pad)):
                for i in range(max(0, int(min(a, x)) - pad), min(size, int(max(a, x)) + pad)):
                    u, v = i + .5 - a, j + .5 - b
                    t = max(0, min(1, (u * dx + v * dy) / length))
                    rows[j][i] = max(rows[j][i], radius + .5 - hypot(u - t * dx, v - t * dy))
    for x, y, r in RINGS.get(name, ()):
        for j, row in enumerate(rows):
            for i, value in enumerate(row):
                distance = abs(hypot(i + .5 - x * scale, j + .5 - y * scale) - r * scale)
                row[i] = max(value, radius + .5 - distance)
    return [[round(min(1, v) * 16) for v in row] for row in rows]


def check_indicator(widget, app):
    def refresh(event=None):
        c = app.colors
        size = app.typeface(14).metrics("linespace")
        empty = tk.PhotoImage(master=widget, width=size + 8, height=size)
        empty.put(c.input_border, to=(0, 0, size, size))
        empty.put(c.input, to=(2, 2, size - 2, size - 2))
        checked = tk.PhotoImage(master=widget, width=size + 8, height=size)
        put_mask(checked, line_mask("check", size), c.selected, c.select)
        widget.icons = (empty, "selected", checked)
        widget.configure(image=widget.icons, compound="left")

    app.root.bind("<<AppearanceChanged>>", refresh, add="+")
    refresh()


def put_mask(image, mask, ink, background):
    shades = [blend(background, ink, i / 16) for i in range(17)]
    image.put(" ".join("{" + " ".join(shades[i] for i in row) + "}" for row in mask))


def icon(widget, app, name, navigation=False):
    def refresh(event=None):
        c = app.colors
        unit = app.typeface().metrics("linespace")
        large = name in MODULES or name in ("home", "Per-Show Settings", "monitor")
        size = round(unit * 1.2) if large else unit

        def render(ink, bg, symbol=name):
            gap = (12 if large else 6) if symbol not in ("collapse", "expand") else 0
            image = tk.PhotoImage(master=widget, width=size + gap, height=size)
            put_mask(image, line_mask(symbol, size), ink, bg)
            return image

        ink = c.navigation_edge if navigation else c.heading
        bg = c.navigation if navigation else c.bg
        if contrast(ink, bg) < 3:
            ink = c.sidebar_text if navigation else c.text
        normal = render(ink, bg)
        if isinstance(widget, ttk.Button):
            disabled = c.sidebar_disabled if navigation else c.panel_disabled
            states = []
            if name == "collapse":
                states = ["selected pressed", render(c.pressed_text, c.pressed, "expand"),
                          "selected active", render(c.selected, c.select, "expand"),
                          "selected", render(ink, bg, "expand")]
            widget.icons = (normal, *states, "disabled", render(disabled, bg), "pressed", render(c.pressed_text, c.pressed),
                            "active", render(c.selected, c.select), "selected", render(c.highlight_text, c.highlight))
        else:
            widget.icons = normal
        widget.configure(image=widget.icons)

    if not navigation:
        widget.configure(compound="left")
    app.root.bind("<<AppearanceChanged>>", refresh, add="+")
    refresh()
