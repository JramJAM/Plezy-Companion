# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared layout and navigation for the Companion workbench."""
from functools import lru_cache
from math import hypot
import tkinter as tk
from tkinter import ttk

from appearance import blend, contrast
from desktop import WINDOWS, bind_close, native_wayland, shift_only, work_area
from theme_dialogs import show_license
from viewport import Viewport


MODULES = {
    "Conf Control": "Edit mpv.conf, manage picture presets and compare them on a paused scene.",
    "Auto Shaders": "Choose a shader for each bitrate range.",
    "Subtitle Control": "Set subtitle position and size for this show or all videos.",
    "Per-Show Settings": "Pair shows with their own picture and subtitle settings.",
    "Screenshot Sorter": "Move new screenshots to folders named for each show.",
}


def inspector_panes(editor, page, *, stack_at=0, fraction=.32):
    """Give the workspace the spare width and preserve the inspector's natural minimum."""
    app, colors = editor.appearance, editor.colors
    area = app.make(tk.Frame, page, bg=colors.bg)
    rule = app.make(tk.Frame, page, bg=colors.rule, width=1, height=1)
    form = app.make(tk.Frame, page, bg=colors.panel, padx=16, pady=16)
    page.columnconfigure(0, weight=1)
    page.rowconfigure(0, weight=1)
    area.grid(row=0, column=0, sticky="nsew")

    def layout(event=None):
        # Measure the viewport, not the scrolling page, so a large text setting
        # cannot force the inspector to grow with its own size request.
        width = editor.viewport.shell.winfo_width()
        stacked = width < stack_at * app.typeface().metrics("linespace")
        page.columnconfigure(2, minsize=0 if stacked else round(width * fraction))
        rule.grid(row=1 if stacked else 0, column=0 if stacked else 1, sticky="nsew")
        form.grid(row=2 if stacked else 0, column=0 if stacked else 2, sticky="nsew")

    editor.viewport.shell.bind("<Configure>", layout, add="+")
    app.root.bind("<<AppearanceChanged>>", layout, add="+")
    layout()
    return area, form


def configure_styles(app, colors=None):
    style = ttk.Style(app.root)
    c = colors or app.colors
    for name, bg, fg, focus in (
        ("Flat.TButton", c.navigation, c.sidebar_text, c.navigation_edge),
        ("Current.Tab.Flat.TButton", c.navigation, c.sidebar_text, c.navigation_edge),
        ("Pane.TButton", c.panel, c.panel_text, c.focus),
        ("Appearance.Flat.TButton", c.bg, c.text, c.focus),
        ("Readout.Flat.TButton", c.elevated, c.text, c.focus),
    ):
        disabled = c.sidebar_disabled if bg is c.navigation else c.panel_disabled
        style.configure(name, background=bg, foreground=fg, bordercolor=bg, lightcolor=bg,
                        darkcolor=bg, focuscolor=focus, padding=(6, 4), width=0)
        style.map(name, bordercolor=[("focus", focus), ("active", focus)],
                  lightcolor=[("active", c.select)], darkcolor=[("active", c.select)],
                  foreground=[("disabled", disabled), ("pressed", c.pressed_text), ("active", c.selected)],
                  background=[("disabled", bg), ("pressed", c.pressed), ("active", c.select)],
                  focuscolor=[("pressed", c.pressed_text), ("active", c.selected)])
    style.configure("Tab.Flat.TButton", padding=(12, 8))
    style.configure("Current.Tab.Flat.TButton", font=app.typeface(bold=True),
                    foreground=c.navigation_edge if contrast(c.navigation_edge, c.navigation) >= 4.5 else c.sidebar_text)
    style.configure("Brand.Appearance.Flat.TButton", font=app.typeface(bold=True), padding=(4, 2))
    style.configure("Status.Pane.TButton", font=app.typeface(9), padding=(2, 1))
    style.configure("Presets.Treeview", background=c.panel, fieldbackground=c.panel,
                    foreground=c.panel_text, font=app.typeface(), borderwidth=0,
                    rowheight=app.typeface().metrics("linespace") + 15)
    style.layout("Presets.Treeview.Item", [("Treeitem.image", {"sticky": ""})])
    style.map("Presets.Treeview", bordercolor=[("focus", c.focus), ("!focus", c.panel)],
              lightcolor=[("focus", c.focus), ("!focus", c.panel)],
              background=[("selected", c.highlight)], foreground=[("selected", c.highlight_text)])
    style.configure("Save.TButton", width=0, padding=(9, 4))
    style.configure("Use.Accent.TButton", padding=(10, 4), width=0, font=app.typeface(bold=True))
    style.configure("Watch.Accent.TButton", font=app.typeface(bold=True))
    # Use the native Checkbutton keyboard bindings and selection semantics.
    for name, bg, fg in (("Heading.App.TCheckbutton", c.bg, c.text),
                         ("Switch.Panel.TCheckbutton", c.panel, c.panel_text),
                         ("Nav.TCheckbutton", c.navigation, c.sidebar_text)):
        style.layout(name, [
            ("Checkbutton.focus", {"sticky": "nswe", "children": [("Checkbutton.label", {"sticky": "nswe"})]})
        ])
        style.configure(name, background=bg, foreground=fg, font=app.typeface(), padding=2)
        style.map(name, background=[("active", bg)])


def fit_readout(editor):
    """Fit the single status line without widening the header or losing the full message."""
    label = editor.connection
    font = editor.appearance.typeface(10)
    # Narrow windows and long titles use the same plain, single-line fallback as errors.
    width = min(label.master.winfo_width(), editor.viewport.canvas.winfo_width() - 2 * editor.margin)
    summary = editor.playback_summary
    separate = bool(editor.playback_parts) and summary.winfo_reqwidth() <= width
    if separate:
        label.place_forget()
        summary.place(x=0, rely=.5, anchor="w")
    else:
        summary.place_forget()
        label.place(x=0, rely=.5, anchor="w", relwidth=1)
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


class CornerClick:
    """Route the client corner before a scrolled control can handle the press."""

    def __init__(self, editor):
        self.root = editor.root
        self.capture = None
        tag = "CompanionCorner"
        widgets = [editor.viewport.shell]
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


class Toolbar:
    """Compact application commands and module tabs share the editor viewport."""

    def __init__(self, e, options):
        self.editor = e
        self.manual = tk.BooleanVar(e.root)
        self.collapsed = False
        app, c = e.appearance, e.colors
        body = e.viewport.body
        bar = self.bar = app.make(tk.Frame, body, bg=c.bg)
        bar.pack(fill="x")
        e.navigation = {}
        e.tab_marks = {}
        e.mode_hint = e.label(e.root, "", bg=c.panel, color=c.panel_text)
        e.mode_hint.configure(padx=8, pady=4, relief="solid", borderwidth=1)
        self.brand = ttk.Button(bar, text=e.root.title(), style="Brand.Appearance.Flat.TButton",
                                command=lambda: e.open_page("Select Module"), compound="left")
        self.brand.pack(side="left", padx=(12, 10), pady=5)
        e.navigation["Select Module"] = self.brand
        self.tip(self.brand, "Select Module")
        self.divider(bar)
        self.preset = self.menu_button(bar, "Preset", [
            ("New preset", e.add), ("Duplicate", e.duplicate),
            ("Toggle favorite", e.toggle_favorite), ("Save", e.save),
            ("Use preset", lambda: e.save(activate=True)), ("Delete…", self.confirm_delete)])
        self.view = self.menu_button(bar, "View", [
            ("Select Module", lambda: e.open_page("Select Module")),
            ("Expand or restore editor", e.toggle_editor),
            ("Floating switcher", e.open_switcher), ("Color themes", e.open_themes)])
        self.view.menu.add_checkbutton(label="Compact navigation", variable=self.manual, command=self.layout)
        self.tools = self.menu_button(bar, "Tools", [("Startup options…", e.open_startup),
                                      ("A/B shortcut…", e.open_comparison_key), ("Reload", e.reload)])
        self.help = self.menu_button(bar, "Help", [
            ("Keyboard shortcuts", e.show_shortcuts), ("License", lambda: show_license(e.root))])
        e.switcher_button = ttk.Button(bar, text="Floating switcher", style="Appearance.Flat.TButton",
                                       command=e.open_switcher)
        e.launch_button = ttk.Button(bar, text="Launch Plezy", style="Appearance.Flat.TButton",
                                     command=e.open_plezy)
        for button, name in ((e.switcher_button, "switcher"), (e.launch_button, "play")):
            icon(button, app, name)
            self.tip(button)
        e.theme_button = ttk.Button(bar, name="themes", text="Color themes", compound="image", takefocus=True,
                                    style="Appearance.Flat.TButton", command=e.open_themes)
        appearance_button(e.theme_button, app, palette_mask)
        e.mode_button = ttk.Button(bar, name="switch_mode", style="Appearance.Flat.TButton",
                                   compound="image", command=e.toggle_mode)
        appearance_button(e.mode_button, app, lambda size: mode_mask(size, not app.resources.dark))
        e.mode_button.pack(side="right", padx=(0, 8))
        e.theme_button.pack(side="right", padx=(2, 6))
        self.divider(bar, "right")
        e.launch_button.pack(side="right")
        e.switcher_button.pack(side="right")
        for event in ("<Enter>", "<FocusIn>", "<Leave>", "<FocusOut>", "<ButtonPress-1>"):
            e.mode_button.bind(event, e.describe_mode)
            e.theme_button.bind(event, e.describe_mode)
        for event in ("<Button-3>", "<Shift-ButtonPress-1>", "<Shift-Return>", "<Shift-space>"):
            e.mode_button.bind(event, e.reset_mode)
        e.update_mode_button()
        self.line(body)
        tabs = app.make(tk.Frame, body, bg=c.navigation)
        tabs.pack(fill="x")
        for i, name in enumerate(MODULES):
            box = app.make(tk.Frame, tabs, bg=c.navigation)
            box.pack(side="left", padx=(10 if i == 0 else 1, 0))
            button = ttk.Button(box, text=name, style="Tab.Flat.TButton", takefocus=True,
                                command=lambda name=name: e.open_page(name))
            button.pack(fill="x")
            icon(button, app, name, navigation=True)
            self.tip(button)
            e.navigation[name] = button
            mark = e.tab_marks[name] = app.make(tk.Frame, box, bg=c.navigation, height=3)
            mark.pack(fill="x", padx=10)
        e.live_enabled = tk.BooleanVar(e.root)
        e.live_button = ttk.Checkbutton(tabs, text="Live switching", variable=e.live_enabled,
                                       command=e.toggle_live, style="Nav.TCheckbutton")
        check_indicator(e.live_button, app)
        e.live_button.pack(side="right", padx=14)
        self.line(body)
        self.readout(body)
        startup_menu(e, options)
        self.tools.menu.add_cascade(label="Quick startup settings", menu=e.startup_menu)
        self.layout()
        self.click = CornerClick(e)
        e.viewport.canvas.bind("<Configure>", self.layout, add="+")
        e.root.bind("<<AppearanceChanged>>", self.layout, add="+")

    def menu_button(self, parent, label, items):
        app, c = self.editor.appearance, self.editor.colors
        button = ttk.Button(parent, text=label, style="Appearance.Flat.TButton")
        button.pack(side="left", padx=1)
        menu = button.menu = app.make(tk.Menu, button, tearoff=False, font=app.typeface(),
                                      bg=c.panel, fg=c.panel_text, activebackground=c.select,
                                      activeforeground=c.selected)
        for text, command in items:
            menu.add_command(label=text, command=command)

        def post(event=None):
            if label == "Preset":
                for i in range(len(items)):
                    enabled = self.editor.page == "Conf Control"
                    if i in (2, 5):
                        enabled = enabled and isinstance(self.editor.row, int)
                    menu.entryconfigure(i, state="normal" if enabled else "disabled")
            menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height(),
                          0 if event else None)
            return "break"

        button.configure(command=post)
        button.bind("<Down>", post)
        return button

    def confirm_delete(self):
        if isinstance(self.editor.row, int):
            self.editor.delete()

    def line(self, parent):
        app = self.editor.appearance
        app.make(tk.Frame, parent, height=1, bg=app.colors.rule).pack(fill="x")

    def divider(self, parent, side="left"):
        app = self.editor.appearance
        app.make(tk.Frame, parent, width=1, height=16, bg=app.colors.rule).pack(side=side, padx=6)

    def readout(self, body):
        e, app, c = self.editor, self.editor.appearance, self.editor.colors
        bar = app.make(tk.Frame, body, bg=c.elevated)
        bar.pack(fill="x")
        e.playback_status = ""
        e.playback_parts = ()
        well = app.make(tk.Frame, bar, bg=c.elevated)
        well.pack(side="left", fill="both", expand=True, padx=(18, 8))
        e.connection = label = e.label(well, "", bg=c.elevated)
        label.configure(width=1, takefocus=False, highlightthickness=0)
        icon(label, app, "monitor")
        self.tip(label, lambda: e.playback_status if label["text"].endswith("…") else "")
        summary = e.playback_summary = app.make(tk.Frame, well, bg=c.elevated)
        self.segments = []
        self.readout_job = None
        for i, key in enumerate(("", "Active preset", "Shader", "Subtitles")):
            group = app.make(tk.Frame, summary, bg=c.elevated)
            if i:
                app.make(tk.Frame, group, bg=c.rule, width=1).pack(side="left", fill="y", pady=3, padx=16)
                e.label(group, key, bg=c.elevated, color=c.muted, size=9).pack(side="left", padx=(0, 5))
            value = e.label(group, "", bg=c.elevated, bold=True)
            if not i:
                icon(value, app, "monitor")
            value.pack(side="left")
            self.segments.append(value)
        for widget in (well, summary):
            widget.bind("<Configure>", lambda _: fit_readout(e))
        e.reload_button = ttk.Button(bar, text="Reload", style="Readout.Flat.TButton", command=e.reload)
        icon(e.reload_button, app, "reload")
        e.reload_button.configure(compound="image")
        e.reload_button.pack(side="right", padx=(8, 12), pady=5)
        self.tip(e.reload_button)
        self.line(body)

    def layout(self, event=None):
        e = self.editor
        width = e.viewport.canvas.winfo_width()
        unit = max(1, e.appearance.typeface().metrics("linespace") / 18)
        compact = e.root.winfo_height() <= 740 * unit
        self.brand.pack_configure(pady=3 if compact else 6)
        e.reload_button.pack_configure(pady=3 if compact else 5)
        ttk.Style(e.root).configure("Tab.Flat.TButton", padding=(8, 5) if compact else (12, 8))
        self.collapsed = self.manual.get() or width < 875 * unit
        for name in MODULES:
            e.navigation[name].configure(compound="image" if self.collapsed else "left")
        for button in (self.brand, e.switcher_button, e.launch_button):
            button.configure(compound="image" if width < 900 * unit else "left")
        fit_readout(e)

    def set_segments(self, parts):
        for label in self.segments:
            label.master.pack_forget()
        for label, part in zip(self.segments, parts):
            if part:
                label.configure(text=" ".join(part.split()))
                label.master.pack(side="left")
        if parts and self.readout_job is None:
            # A hidden summary can become short enough to fit after the next poll.
            self.readout_job = self.editor.root.after_idle(self.remeasure)

    def remeasure(self):
        self.readout_job = None
        fit_readout(self.editor)

    def tip(self, button, title=None):
        e = self.editor

        def describe(event):
            tip = e.mode_hint
            tip.place_forget()
            if event.type in (tk.EventType.Leave, tk.EventType.FocusOut, tk.EventType.ButtonPress):
                return
            if not title and str(button["compound"]) != "image":
                return
            text = title() if callable(title) else title or button["text"]
            if not text:
                return
            tip.configure(text=text, wraplength=max(180, e.root.winfo_width() - 40), justify="left")
            x = button.winfo_rootx() - e.root.winfo_rootx()
            y = button.winfo_rooty() - e.root.winfo_rooty()
            y = y + button.winfo_height() + 3 if y + 60 < e.root.winfo_height() else y - tip.winfo_reqheight() - 4
            tip.place(x=max(0, min(x, e.root.winfo_width() - tip.winfo_reqwidth() - 6)), y=max(0, y))
            tip.lift()
        for event in ("<Enter>", "<FocusIn>", "<Leave>", "<FocusOut>", "<ButtonPress-1>"):
            if event != "<ButtonPress-1>" or isinstance(button, ttk.Button):
                button.bind(event, describe, add="+")


def show_options(editor, *, shortcuts):
    """Open a keyboard-accessible reference or the four independent launch choices."""
    root, app, c = editor.root, editor.appearance, editor.colors
    name = "shortcuts" if shortcuts else "startup"
    if name in root.children:
        root.children[name].lift()
        return
    title = "Keyboard shortcuts" if shortcuts else "Startup options"
    window = app.make(tk.Toplevel, root, name=name, bg=c.panel)
    window.withdraw()
    window.title(title)
    window.transient(root)
    area = Viewport(window, app, fit=True)
    frame = app.make(tk.Frame, area.body, bg=c.panel, padx=16, pady=14)
    frame.pack(fill="both", expand=True)
    label = editor.label(frame, title, bg=c.panel, size=11, bold=True)
    icon(label, app, "keyboard" if shortcuts else "power")
    label.pack(anchor="w", pady=(0, 12))
    if shortcuts:
        key = editor.comparison_shortcut
        for command, keys in (("Save preset", "Ctrl+S"), ("Use preset", "Ctrl+Enter"),
                              ("Undo text edit", "Ctrl+Z"), ("Leave mpv.conf", "Ctrl+Tab"),
                              ("Use selected preset", "Enter"),
                              ("Global favorites" if WINDOWS else "In-app favorites", "Ctrl+Shift+F1–F6"),
                              ("A/B Toggle", key.label if key else "Off"), ("Close dialog", "Esc")):
            row = app.make(tk.Frame, frame, bg=c.panel)
            row.pack(fill="x", pady=4)
            editor.label(row, command, bg=c.panel).pack(side="left", padx=(0, 70))
            editor.label(row, keys, bg=c.panel, color=c.panel_muted).pack(side="right")
    else:
        for i, value in enumerate(editor.launch_vars.values()):
            item = ttk.Checkbutton(frame, text=editor.startup_menu.entrycget(i, "label"),
                                   variable=value, style="Panel.TCheckbutton",
                                   command=lambda option=list(editor.launch_vars)[i]: editor.save_launch_option(option))
            item.pack(anchor="w", pady=5)
    app.make(tk.Frame, frame, bg=c.rule, height=1).pack(fill="x", pady=12)
    actions = app.make(tk.Frame, frame, bg=c.panel)
    actions.pack(fill="x")

    def dismiss(event=None):
        window.tk.call("tk::RestoreFocusGrab", window, done, "withdraw")
        window.destroy()
        return "break"

    def follow(command):
        dismiss()
        command()

    if shortcuts:
        button = ttk.Button(actions, text="Set A/B key…", style="Pane.TButton",
                            command=lambda: follow(editor.open_comparison_key))
    else:
        button = ttk.Button(actions, text="Keyboard shortcuts", style="Pane.TButton",
                            command=lambda: follow(editor.show_shortcuts))
    icon(button, app, "keyboard")
    button.pack(side="left")
    done = ttk.Button(actions, text="Done", style="Use.Accent.TButton", command=dismiss)
    done.pack(side="right")
    window.bind("<Escape>", dismiss)
    bind_close(window, dismiss)
    window.update_idletasks()
    if not native_wayland(window):
        left, top, right, bottom = work_area(root)
        w, h = window.winfo_reqwidth(), window.winfo_reqheight()
        x = max(left, min(right - w - 16, root.winfo_rootx() + (root.winfo_width() - w) // 2))
        y = max(top, min(bottom - h - 48, root.winfo_rooty() + (root.winfo_height() - h) // 2))
        window.geometry(f"+{x}+{y}")
    window.deiconify()
    window.update_idletasks()
    window.tk.call("tk::SetFocusGrab", window, done)


def startup_menu(editor, options):
    app, c = editor.appearance, editor.colors
    startup = editor.root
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
            face.fade_fills = {"edge": "panel", "title": "panel_text", "description": "panel_muted"}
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
        title = self.app.typeface(11, bold=True)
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
            edge = rounded(face, 2, 2, cell - 2, height - 2, 5, fill=self.app.colors.panel, tags="edge")
            face.tag_lower(edge)
            self.outline(face)
        rows = (len(self.cards) + columns - 1) // columns
        self.group.configure(width=width, height=rows * height + (rows - 1) * gap)

    def draw(self, face, width, unit, title):
        app, c = self.app, self.app.colors
        name = face.master["text"]
        face.delete("all")
        compact = width < 21 * unit
        pad = unit // 2 if compact else 14
        size = round(1.4 * unit)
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
    """Share icon geometry between navigation and home."""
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
        size = max(18, app.typeface().metrics("linespace"))
        mask = mask_for(size)

        def render(ink, background):
            image = tk.PhotoImage(master=button, width=size, height=size)
            put_mask(image, mask, ink, background)
            return image

        button.icons = (render(c.heading, c.bg), "disabled", render(c.disabled, c.bg),
                        "pressed", render(c.pressed_text, c.pressed), "active", render(c.selected, c.select))
        button.configure(image=button.icons)

    button.winfo_toplevel().bind("<<AppearanceChanged>>", refresh, add="+")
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
    "Conf Control": ((1, 3, 9, 3), (12, 3, 15, 3), (1, 8, 4, 8), (7, 8, 15, 8), (1, 13, 7, 13), (10, 13, 15, 13)),
    "Auto Shaders": ((1, 5, 8, 1, 15, 5, 8, 9, 1, 5), (1, 8, 8, 12, 15, 8), (1, 11, 8, 15, 15, 11)),
    "Screenshot Sorter": ((2, 2, 14, 2, 15, 3, 15, 13, 14, 14, 2, 14, 1, 13, 1, 3, 2, 2),
                          (3, 12, 5, 10, 7, 11, 11, 7, 15, 11)),
    "Subtitle Control": ((1, 3, 15, 3, 15, 13, 1, 13, 1, 3), (7, 6, 4, 6, 4, 10, 7, 10),
                         (12, 6, 9, 6, 9, 10, 12, 10)),
    "Per-Show Settings": ((1, 5, 15, 5, 15, 14, 1, 14, 1, 5), (5, 2, 8, 5, 11, 2), (7, 8, 10, 10, 7, 11, 7, 8)),
    "keyboard": ((1, 3, 15, 3, 15, 13, 1, 13, 1, 3), (4, 6, 5, 6), (8, 6, 9, 6), (11, 6, 12, 6),
                 (4, 8, 5, 8), (8, 8, 9, 8), (11, 8, 12, 8), (5, 10, 11, 10)),
    "file": ((3, 1, 10, 1, 14, 5, 14, 15, 3, 15, 3, 1), (10, 1, 10, 5, 14, 5), (6, 8, 11, 8), (6, 11, 10, 11)),
    "folder": ((1, 3, 6, 3, 8, 5, 15, 5, 15, 14, 1, 14, 1, 3),),
    "warn": ((1, 14, 8, 2, 15, 14, 1, 14), (8, 6, 8, 9), (8, 11, 8, 11.3)),
    "save": ((2, 2, 11, 2, 14, 5, 14, 14, 2, 14, 2, 2), (5, 2, 5, 7, 11, 7, 11, 2), (5, 14, 5, 10, 11, 10, 11, 14)),
    "search": ((11, 11, 15, 15),),
    "compare": ((2, 5, 14, 5, 11, 2), (14, 11, 2, 11, 5, 14)),
    "focus": ((2, 6, 2, 2, 6, 2), (10, 2, 14, 2, 14, 6), (2, 10, 2, 14, 6, 14), (10, 14, 14, 14, 14, 10)),
    "ok": ((5, 8, 7, 10, 11, 6),),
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
    "Conf Control": ((10.5, 3, 1.5), (5.5, 8, 1.5), (8.5, 13, 1.5)),
    "search": ((6.5, 6.5, 5),),
    "ok": ((8, 8, 6.5),),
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


def check_indicator(widget, app, *, image_only=False):
    """Render both switch states without taking over native checkbutton input."""
    def refresh(event=None):
        c = app.colors
        size = max(16, app.typeface().metrics("linespace") - 1)
        width = round(1.875 * size)
        radius = size / 2
        images = []
        for active in (False, True):
            image = tk.PhotoImage(master=widget, width=width + (0 if image_only else 6), height=size)
            track, ink = (c.button, c.button_text) if active else (c.input, c.muted)
            center = width - radius if active else radius
            for y in range(size):
                row = []
                for x in range(width):
                    dx = max(radius - x - .5, 0, x + .5 - width + radius)
                    dy = y + .5 - radius
                    edge = hypot(dx, dy)
                    if edge < radius:
                        thumb = hypot(x + .5 - center, dy) <= radius * .64
                        color = ink if thumb or (not active and edge > radius - 1.2) else track
                        row.append(color)
                if row:
                    image.put("{" + " ".join(row) + "}", ((width - len(row)) // 2, y))
            images.append(image)
        widget.icons = (images[0], "selected", images[1])
        widget.configure(image=widget.icons, compound="image" if image_only else "left")

    widget.winfo_toplevel().bind("<<AppearanceChanged>>", refresh, add="+")
    refresh()


def put_mask(image, mask, ink, background):
    shades = [blend(background, ink, i / 16) for i in range(17)]
    image.put(" ".join("{" + " ".join(shades[i] for i in row) + "}" for row in mask))


def symbol(master, name, size, ink, background, gap=0):
    image = tk.PhotoImage(master=master, width=size + gap, height=size)
    put_mask(image, line_mask(name, size), ink, background)
    return image


def icon(widget, app, name, navigation=False):
    def refresh(event=None):
        c = app.colors
        size = max(15, app.typeface().metrics("linespace") - 1)

        def render(ink, bg):
            gap = 0 if name in ("focus", "reload", "keyboard", "star", "delete") else 6
            return symbol(widget, name, size, ink, bg, gap)

        if isinstance(widget, tk.Label):
            bg = widget["bg"]
            ink = {"warn": c.panel_warn, "ok": c.success}.get(name, c.accent)
        else:
            style = ttk.Style(widget)
            key = widget["style"] or "TButton"
            bg = style.lookup(key, "background")
            ink = style.lookup(key, "foreground")
        if contrast(ink, bg) < 3:
            ink = c.sidebar_text if navigation else c.text
        normal = render(ink, bg)
        if isinstance(widget, ttk.Button):
            disabled = c.sidebar_disabled if navigation else c.panel_disabled
            selected_ink = c.favorite if name == "star" else c.navigation_edge
            widget.icons = (normal, "disabled", render(disabled, bg),
                            "pressed", render(c.pressed_text, c.pressed),
                            "active", render(c.selected, c.select), "selected", render(selected_ink, bg))
        else:
            widget.icons = normal
        widget.configure(image=widget.icons)

    if not navigation:
        widget.configure(compound="left")
    widget.winfo_toplevel().bind("<<AppearanceChanged>>", refresh, add="+")
    refresh()
