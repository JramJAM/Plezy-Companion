# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Apply desktop resources or a personal theme to Tk widgets."""
from copy import copy
from time import monotonic
from dataclasses import dataclass, replace
import sys
import weakref
import tkinter as tk
from tkinter import font, ttk

from desktop import ALT_OR_SUPER, native_wayland
from theme_library import TOKENS, load_themes

if sys.platform == "win32":
    import windows_appearance as desktop_style
else:
    import linux_appearance as desktop_style

AppearanceNotifications = desktop_style.AppearanceNotifications
read_resources = desktop_style.read_resources


def rgb(value):
    return "#%02x%02x%02x" % tuple(value)


def channels(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def blend(a, b, amount):
    return rgb(round(x + (y - x) * amount) for x, y in zip(channels(a), channels(b)))


def luminance(color):
    def linear(v):
        n = v / 255
        return n / 12.92 if n <= .04045 else ((n + .055) / 1.055) ** 2.4
    return sum(weight * linear(v) for v, weight in zip(channels(color), (.2126, .7152, .0722)))


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + .05) / (lo + .05)


@dataclass(frozen=True)
class Resources:
    dark: bool
    high_contrast: bool
    transparent: bool
    scale: int
    background: str
    foreground: str
    accents: tuple
    system: tuple
    family: str = ""
    fixed_family: str = ""
    fixed_ratio: float = 1


class Color(str):
    """Keep the resource role even when contrast themes assign identical RGB values."""
    def __new__(cls, role, value):
        obj = super().__new__(cls, value)
        obj.role = role
        return obj


class Colors:
    def __init__(self, resources, theme=None):
        custom = theme is not None and not resources.high_contrast
        if custom:
            values = {role: theme.roles[token] for role, token in TOKENS.items()}
            values.update(caption=values["text"], row=values["panel"])
        else:
            values = self.system_values(resources)
        self.overlay_opacity = theme.scrim_opacity if custom and resources.transparent else 0
        for role in ("text", "muted", "accent", "warn", "error", "success", "information"):
            values["panel_" + role] = values["caption"] if resources.high_contrast else values[role]
        for role in ("warn", "error", "success", "information"):
            if not custom:
                values[role + "_bg"] = values["bg"]
            values["panel_" + role + "_bg"] = values[role + "_bg"] if custom else values["panel"]
        values["alternate_text"] = values["panel_text"]

        def readable(foreground, surface, fallback, minimum=4.5):
            if contrast(values[foreground], values[surface]) >= minimum:
                return values[foreground]
            return values[fallback]

        # Controls must stay distinguishable even when Windows supplies a very
        # light accent or a contrast theme gives borders and backgrounds the same color.
        values["slider_hover"] = readable("alternate_row" if custom else "accent", "strong", "bg", 3)
        values["opacity_hover"] = readable("select", "bg", "text", 3)
        values["scroll_hover"] = readable("select", "input", "input_text", 3)
        values["scroll_pressed"] = readable("pressed", "input", "input_text", 3)
        values["sidebar_disabled"] = readable("disabled", "sidebar", "sidebar_text")
        values["input_disabled"] = readable("disabled", "input", "input_text")
        values["panel_disabled"] = readable("disabled", "panel", "caption")
        # Imported themes and contrast mode supply exact selection and surface
        # pairs. Only mix tints for the standard desktop palette.
        values.update(navigation=values["sidebar"], navigation_edge=values["sidebar_focus"],
                      highlight=values["select"], highlight_text=values["selected"],
                      tint=values["panel"], tint_text=values["caption"], rule=values["detail"],
                      heading=readable("accent", "bg", "text"))
        values.update(number=values["input_text"], favorite=values["panel_accent"])
        if not custom and not resources.high_contrast:
            values.update(navigation=values["panel"], navigation_edge=values["accent"],
                          highlight=values["select"], highlight_text=values["selected"],
                          heading=values["text"], rule=values["border"],
                          number="#eac291" if resources.dark else "#8a4126",
                          favorite="#f6cb7a" if resources.dark else "#81510a")
        # Some schemes deliberately give adjacent surfaces the same swatch.
        values["alternate_border"] = (values["strong"] if values["alternate_row"] == values["row"]
                                      else values["border"])
        for role, value in values.items():
            setattr(self, role, Color(role, value))

    @staticmethod
    def system_values(resources):
        bg, text = resources.background, resources.foreground
        window, ink, face, caption, highlight, selected, gray, border = resources.system
        if resources.high_contrast:
            values = dict(bg=window, sidebar=face, panel=face, alternate_row=face, input=window, text=ink, muted=ink, accent=ink,
                          button=highlight, button_text=selected, select=highlight, selected=selected,
                          border=border, warn=ink, disabled=gray, hover=highlight, caption=caption)
        else:
            # Neutral layers keep the system accent reserved for interactive states.
            dark = resources.dark
            if dark:
                bg, text = "#202226", "#eff1f5"
                panel, field, raised, bar = "#26282d", "#191b1e", "#35383e", "#2e3035"
                muted, border, edge = "#b0b7c1", "#3c4046", "#50555e"
            else:
                bg, text = "#f7f8fb", "#1d232d"
                panel, field, raised, bar = "#ffffff", "#fcfdff", "#f2f4f8", "#edf0f5"
                muted, border, edge = "#535f70", "#ced4dd", "#a8b0bd"
            fallback = "#80caff" if dark else "#195997"
            accent = next((a for a in resources.accents
                           if all(contrast(a, surface) >= 4.5 for surface in (bg, panel, field, bar))), fallback)
            # Keep the user's accent hue, lifting the action fill in dark mode.
            button = blend(accent, text, .19) if dark else accent
            button_text = max((field, text), key=lambda x: contrast(x, button))
            selection = blend(panel, accent, .24 if dark else .14)
            values = dict(bg=bg, sidebar=panel, panel=panel, alternate_row=blend(panel, text, .018),
                          input=field, text=text, muted=muted, accent=accent, select=selection,
                          selected=text, button=button, button_text=button_text, border=border,
                          warn="#ffca7e" if dark else "#835300", disabled=blend(panel, text, .61),
                          hover=blend(button, button_text, .07), caption=text)
        strong = values["border"] if contrast(values["border"], values["input"]) >= 3 else values["text"]
        if not resources.high_contrast:
            strong = "#6c737e" if resources.dark else "#767f8b"
        values.update(focus=values["accent"], strong=strong, pressed=values["button"],
                      success=values["accent"], error=values["warn"], information=values["accent"])
        values.update(sidebar_text=values["caption"], sidebar_focus=values["focus"],
                      input_text=values["text"], input_border=values["strong"],
                      hover_text=values["button_text"], pressed_text=values["button_text"],
                      secondary_button=values["panel"], secondary_button_text=values["caption"])
        values.update(row=values["bg"], elevated=values["panel"], selected_border=values["focus"],
                      overlay=values["bg"], detail=values["accent"], placeholder=values["muted"],
                      link_hover=values["accent"])
        if not resources.high_contrast:
            values.update(elevated=bar, input_border=edge, row=panel, secondary_button=raised,
                          pressed=blend(button, button_text, .13),
                          success="#8cdeb5" if dark else "#177045", error="#ff9a9a" if dark else "#a12229")
        return values

    def row_background(self, index):
        return self.alternate_row if index % 2 else self.row


class AppearanceFade:
    """Fade the last Windows frame or interpolate Linux roles on Tk's UI thread."""
    duration = .200

    def __init__(self, app):
        self.app = app
        self.job = None
        self.layers = {}
        self.origin = self.current = self.started = None

    def enabled(self):
        return (not self.app.resources.high_contrast
                and desktop_style.animations_enabled(self.app.source))

    def prepare(self):
        # A new Windows layer sits below any fading layers. Never capture an
        # unchanged, fully opaque frame twice during repeated key events.
        if hasattr(desktop_style, "capture_fade"):
            covered = {window for window, start in self.layers.values() if start is None}
            for window in self.windows(self.app.root):
                if window not in covered:
                    layer = desktop_style.capture_fade(window)
                    if layer:
                        self.layers[layer] = (window, None)
        elif self.app.root.winfo_viewable():
            self.origin = self.current or self.app.colors
            self.started = None

    def windows(self, parent):
        if isinstance(parent, (tk.Tk, tk.Toplevel)):
            yield parent
        for child in parent.winfo_children():
            yield from self.windows(child)

    def play(self, paint):
        if self.layers or self.origin:
            if self.job:
                self.app.root.after_cancel(self.job)
            self.paint = paint
            if self.origin:
                self.paint(self.origin)
            self.job = self.app.root.after_idle(self.step)

    def stop(self, *, restore=True):
        if self.job:
            self.app.root.after_cancel(self.job)
            self.job = None
        for layer in self.layers:
            layer.close()
        self.layers.clear()
        if restore and self.origin:
            self.paint(self.app.colors)
        self.origin = self.current = self.started = None

    def step(self):
        self.job = None
        if not self.enabled():
            self.stop()
            return
        now = monotonic()
        for layer, (window, start) in list(self.layers.items()):
            if start is None:
                start = now
                self.layers[layer] = window, start
            if now - start >= self.duration or not window.winfo_exists() or not window.winfo_viewable():
                layer.close()
                del self.layers[layer]
            else:
                layer.paint(desktop_style.ease_out((now - start) / self.duration))
        if self.origin:
            if self.started is None:
                # play() painted the initial colors before the first layout.
                self.started = now
                self.current = self.origin
                self.job = self.app.root.after(16, self.step)
                return
            elapsed = now - self.started
            if elapsed >= self.duration or not self.app.root.winfo_viewable():
                self.stop()
                return
            amount = desktop_style.ease_out(elapsed / self.duration)
            self.current = copy(self.app.colors)
            for role, value in vars(self.current).items():
                if isinstance(value, Color):
                    color = blend(getattr(self.origin, role), value, amount)
                    setattr(self.current, role, Color(role, color))
            self.paint(self.current)
        if self.layers or self.origin:
            # Count rendering time towards each frame and the final deadline.
            start = self.started if self.origin else min(start for _, start in self.layers.values())
            deadline = min(now + .016, start + self.duration)
            delay = max(1, round((deadline - monotonic()) * 1000))
            self.job = self.app.root.after(delay, self.step)


class Appearance:
    def __init__(self, root, choice=None, items=None):
        self.root = root
        self.source = desktop_style.AppearanceSource(root)
        self.themes = items if isinstance(items, dict) else load_themes(items)
        # Library preferences have a prefix so opaque IDs cannot impersonate a built-in mode.
        self.theme_id = None
        if isinstance(choice, str) and choice.startswith("theme:"):
            key = choice[6:].casefold()
            self.theme_id = next((k for k in self.themes if k.casefold() == key), None)
        elif isinstance(choice, str) and not isinstance(items, dict) and choice in self.themes:
            self.theme_id = choice
        self.dark_override = (choice == 'manual-dark') if choice in ('manual-dark', 'manual-light') else None
        self.resources, self.theme = self.resolve()
        self.colors = Colors(self.resources, self.theme)
        self.bindings = weakref.WeakKeyDictionary()
        self.fonts = {}
        self.fade = AppearanceFade(self)
        root.bind_all("<Map>", self.on_map, add="+")
        self.scale_focus = root.register(self.scale_takes_focus)
        for control in ("TButton", "TCheckbutton"):
            if not root.bind_class(control, "<Return>"):
                root.bind_class(control, "<Return>", self.activate_button)

    @staticmethod
    def activate_button(event):
        # Keep existing widget shortcuts and modified key combinations intact.
        if (isinstance(event.widget, (ttk.Button, ttk.Checkbutton))
                and not event.state & (0x1 | 0x4 | ALT_OR_SUPER) and not event.widget.bind("<Return>")):
            event.widget.invoke()
            return "break"

    def scale_takes_focus(self, name):
        # Classic Tk scales use virtual arrow events that Tab traversal misses.
        widget = self.root.nametowidget(name)
        return widget.winfo_viewable() and widget["state"] != "disabled"

    def configure_styles(self, colors=None):
        root = self.root
        style = ttk.Style(root)
        res = self.resources
        # Clam lets Tk recolor every control without changing its metrics.
        if style.theme_use() != "clam":
            style.theme_use("clam")
        colors = colors or self.colors
        style.configure(".", font=self.typeface(), background=colors.panel,
                        foreground=colors.caption, fieldbackground=colors.input, troughcolor=colors.bg,
                        bordercolor=colors.border, lightcolor=colors.panel, darkcolor=colors.border,
                        selectbackground=colors.select, selectforeground=colors.selected,
                        focuscolor=colors.focus, arrowcolor=colors.text)
        style.map(".", foreground=[("disabled", colors.panel_disabled)],
                  background=[("disabled", colors.panel), ("active", colors.panel)],
                  selectbackground=[("!focus", colors.select)], selectforeground=[("!focus", colors.selected)])
        style.configure("TEntry", padding=(6, 4), bordercolor=colors.input_border, foreground=colors.input_text,
                        fieldbackground=colors.input, insertcolor=colors.input_text)
        style.map("TEntry", lightcolor=[("focus", colors.focus)], bordercolor=[("focus", colors.focus)],
                  foreground=[("disabled", colors.input_disabled)], fieldbackground=[("disabled", colors.input)],
                  background=[("readonly", colors.input)])
        style.map("TCombobox", bordercolor=[("focus", colors.focus)], background=[("active", colors.panel)],
                  arrowcolor=[("disabled", colors.panel_disabled)])
        style.configure("TButton", background=colors.secondary_button, foreground=colors.secondary_button_text, bordercolor=colors.input_border,
                        lightcolor=colors.secondary_button, darkcolor=colors.secondary_button, padding=(9, 4), width=0, font=self.typeface())
        style.map("TButton", background=[("disabled", colors.panel), ("pressed", colors.pressed), ("active", colors.select)],
                  foreground=[("disabled", colors.panel_disabled), ("pressed", colors.pressed_text), ("active", colors.selected)],
                  lightcolor=[("pressed", colors.pressed_text)], darkcolor=[("pressed", colors.pressed_text)],
                  bordercolor=[("disabled", colors.border), ("focus", colors.focus)],
                  focuscolor=[("pressed", colors.pressed_text), ("active", colors.selected)])
        style.configure("Accent.TButton", background=colors.button, foreground=colors.button_text,
                        focuscolor=colors.button_text, lightcolor=colors.button, darkcolor=colors.button,
                        bordercolor=colors.strong)
        style.map("Accent.TButton", background=[("disabled", colors.panel), ("pressed", colors.pressed), ("active", colors.hover)],
                  foreground=[("disabled", colors.panel_disabled), ("pressed", colors.pressed_text),
                              ("active", colors.hover_text), ("!disabled", colors.button_text)],
                  focuscolor=[("pressed", colors.pressed_text), ("active", colors.hover_text)],
                  lightcolor=[("disabled", colors.panel), ("pressed", colors.pressed_text)],
                  darkcolor=[("disabled", colors.panel), ("pressed", colors.pressed_text)],
                  font=[("!disabled", "active", self.typeface(underline=True))] if self.theme else [])
        style.configure("Selected.Accent.TButton", bordercolor=colors.selected_border)
        style.configure("App.TCheckbutton", background=colors.bg, foreground=colors.text, font=self.typeface())
        style.map("App.TCheckbutton", background=[("active", colors.bg)])
        line = self.typeface().metrics("linespace")
        style.configure("TCombobox", foreground=colors.input_text, fieldbackground=colors.input, background=colors.panel,
                        bordercolor=colors.input_border, arrowcolor=colors.panel_muted, lightcolor=colors.input,
                        darkcolor=colors.input, padding=(6, 4), arrowsize=max(14, round(line * .75)))
        style.map("TCombobox", foreground=[("disabled", colors.input_disabled), ("readonly", colors.input_text)],
                  fieldbackground=[("disabled", colors.input), ("readonly", colors.input)],
                  lightcolor=[("focus", colors.focus)],
                  selectbackground=[("readonly", colors.input)], selectforeground=[("readonly", colors.input_text)])
        style.configure("ComboboxPopdownFrame", background=colors.input, bordercolor=colors.input_border,
                        lightcolor=colors.input, darkcolor=colors.input)
        style.configure("Treeview", rowheight=line + 15)
        style.configure("TCheckbutton", indicatorbackground=colors.input, indicatorforeground=colors.input_text,
                        indicatorsize=max(14, round(line * .75)),
                        upperbordercolor=colors.input_border, lowerbordercolor=colors.input_border)
        style.map("TCheckbutton", indicatorbackground=[("selected", colors.select)],
                  indicatorforeground=[("selected", colors.selected)])
        # Tk Wayland posts a Menu directly. X11 and Windows use a Listbox
        # inside a popdown window. Set defaults before either is created.
        popup, highlight = ("Menu", "active") if native_wayland(root) else ("Listbox", "select")
        prefix = f"*TCombobox*{popup}."
        for pattern in ("*TEntry.font", "*TCombobox.font", prefix + "font"):
            root.option_add(pattern, self.typeface())
        root.option_add(prefix + "background", colors.input)
        root.option_add(prefix + "foreground", colors.input_text)
        root.option_add(prefix + highlight + "Background", colors.select)
        root.option_add(prefix + highlight + "Foreground", colors.selected)
        for orientation in ("Vertical", "Horizontal"):
            scrollbar = orientation + ".TScrollbar"
            style.configure(scrollbar, background=colors.strong, troughcolor=colors.input, bordercolor=colors.input,
                            lightcolor=colors.strong, darkcolor=colors.strong, arrowcolor=colors.input,
                            arrowsize=max(14, round(line * .7)))
            style.map(scrollbar, background=[("pressed", colors.scroll_pressed), ("active", colors.scroll_hover)],
                      arrowcolor=[("pressed", colors.input), ("active", colors.input)])

        style.configure("Panel.TCheckbutton", background=colors.panel, foreground=colors.caption, font=self.typeface())
        style.map("Panel.TCheckbutton", background=[("active", colors.panel)])
        style.configure("Treeview", background=colors.row, fieldbackground=colors.row, foreground=colors.text,
                        bordercolor=colors.input_border)
        style.map("Treeview", background=[("selected", colors.select)], foreground=[("selected", colors.selected)],
                  bordercolor=[("focus", colors.focus)], lightcolor=[("focus", colors.focus)])
        style.configure("Treeview.Heading", foreground=colors.caption, background=colors.panel, font=self.typeface(bold=True))
        style.map("Treeview.Heading", background=[("active", colors.select)], foreground=[("active", colors.selected)])

    def make(self, factory, parent, **options):
        colors = self.colors
        if factory in (tk.Scale, tk.Text, tk.Entry, tk.Listbox):
            options.setdefault("font", self.typeface())
            options.setdefault("highlightcolor", colors.focus)
            options["highlightthickness"] = max(2, options.get("highlightthickness", 0))
            options.setdefault("highlightbackground", colors.bg)
        if factory in (tk.Text, tk.Entry, tk.Listbox):
            options.setdefault("selectbackground", colors.select)
            options.setdefault("selectforeground", colors.selected)
        if factory is tk.Scale:
            options.setdefault("takefocus", self.scale_focus)
            if options.get("bg") is colors.accent:  # Opacity uses an accent thumb.
                options.update(troughcolor=colors.bg, activebackground=colors.opacity_hover)
            else:
                options.setdefault("troughcolor", colors.strong)
                options.setdefault("activebackground", colors.slider_hover)
        if factory is tk.Text:
            options.setdefault("inactiveselectbackground", colors.select)
        if factory is tk.Entry:
            options["disabledforeground"] = colors.panel_disabled
            options.setdefault("disabledbackground", colors.panel)
        # Many themes assign the same swatch to both input borders and focus.
        # Trade flat padding for a thicker outline to keep geometry unchanged.
        outline = factory is tk.Entry or (factory is tk.Label and options.get("takefocus"))
        if outline:
            options.update(highlightthickness=1, borderwidth=2)
        widget = factory(parent, **options)
        if outline:
            widget.bind("<FocusIn>", lambda e: e.widget.configure(highlightthickness=3, borderwidth=0), add="+")
            widget.bind("<FocusOut>", lambda e: e.widget.configure(highlightthickness=1, borderwidth=2), add="+")
        self.track(widget, options)
        return widget

    def track(self, widget, options):
        roles = {key: value.role for key, value in options.items() if isinstance(value, Color)}
        surface = roles.get("bg") or self.bindings.get(widget, {}).get("bg")
        if surface in ("panel", "alternate_row") and roles.get("fg") in ("text", "muted", "accent", "warn", "error", "success", "information"):
            roles["fg"] = "panel_" + roles["fg"]
            widget.configure(fg=getattr(self.colors, roles["fg"]))
        if roles:
            self.bindings.setdefault(widget, {}).update(roles)

    def configure(self, widget, **options):
        widget.configure(**options)
        self.track(widget, options)

    def configure_status(self, widget, message, role, *, panel=False):
        token = "panel_" + role if panel else role
        background = self.colors.panel if panel else self.colors.bg
        self.configure(widget, text=message, fg=getattr(self.colors, token),
                       bg=getattr(self.colors, token + "_bg") if message else background)

    def close(self):
        self.fade.stop(restore=False)
        self.source.close()

    def typeface(self, size=10, bold=False, fixed=False, underline=False):
        key = size, bold, fixed, underline
        if key not in self.fonts:
            self.fonts[key] = font.Font(root=self.root)
            self.update_font(key, self.fonts[key])
        return self.fonts[key]

    def update_font(self, key, target):
        size, bold, fixed, underline = key
        native = font.nametofont("TkFixedFont" if fixed else "TkMenuFont", root=self.root)
        family = self.resources.fixed_family if fixed else self.resources.family
        if sys.platform == "win32" and not family:
            family = "Consolas" if fixed else "Segoe UI"
        if fixed:
            size *= self.resources.fixed_ratio
        target.configure(family=family or native.actual("family"), size=self.source.font_size(size, self.resources.scale),
                         weight="bold" if bold else "normal", underline=underline)

    def resolve(self):
        resources = self.system_resources = read_resources(self.source)
        theme = self.themes.get(self.theme_id)
        if theme and not resources.high_contrast:
            return replace(resources, dark=theme.dark), theme
        if self.dark_override is not None and resources.dark != self.dark_override and not resources.high_contrast:
            resources = replace(resources, dark=self.dark_override, background=resources.foreground,
                                foreground=resources.background)
        return resources, None

    def paint_widgets(self, colors, *, frame=False):
        intermediate = frame and colors is not self.colors
        for widget, roles in list(self.bindings.items()):
            if not widget.winfo_exists() or (intermediate and not widget.winfo_viewable()):
                continue
            widget.configure(**{key: getattr(colors, role) for key, role in roles.items()})
            if frame:
                for tag, role in getattr(widget, "fade_fills", {}).items():
                    widget.itemconfigure(tag, fill=getattr(colors, role))

    def refresh(self, *, animate=False):
        resources, theme = self.resolve()
        previous = self.resources
        if resources == previous and theme == self.theme and not animate:
            if self.fade.job and not self.fade.enabled():
                self.fade.stop()
            return False
        if animate and not resources.high_contrast and self.fade.enabled():
            self.fade.prepare()
        else:
            self.fade.stop(restore=False)
        self.resources, self.theme = resources, theme
        self.colors = Colors(resources, theme)
        self.paint_widgets(self.colors)
        if (resources.scale != previous.scale or resources.family != previous.family
                or resources.fixed_family != previous.fixed_family or resources.fixed_ratio != previous.fixed_ratio):
            for key, target in self.fonts.items():
                self.update_font(key, target)
        return True

    def on_map(self, event):
        if isinstance(event.widget, (tk.Tk, tk.Toplevel)):
            desktop_style.frame(self, event.widget)

    def refresh_windows(self, node):
        if isinstance(node, (tk.Tk, tk.Toplevel)):
            desktop_style.frame(self, node)
            node.event_generate("<<AppearanceChanged>>")
        if isinstance(node, ttk.Combobox):
            menu = native_wayland(node)
            popup = str(node) + (".popdown" if menu else ".popdown.f.l")
            if node.tk.call("winfo", "exists", popup):
                colors = self.colors
                highlight = "-active" if menu else "-select"
                node.tk.call(popup, "configure", "-background", colors.input, "-foreground", colors.input_text,
                             highlight + "background", colors.select, highlight + "foreground", colors.selected)
        for child in node.winfo_children():
            self.refresh_windows(child)
