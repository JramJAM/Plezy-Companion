# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Scrollable theme choices shared by the Windows and Linux desktop editors."""
import locale
import tkinter as tk
from tkinter import filedialog, ttk

from appearance import contrast, desktop_style
import theme_dialogs as dialogs
from theme_library import export_name, partner
from workbench import PATHS, mode_mask, put_mask, rounded
from viewport import AutoScrollbar, Viewport, wheel_steps
from desktop import WINDOWS, bind_close, native_wayland, work_area


def symbol(canvas, name, left, center, size, color):
    for path in PATHS[name]:
        canvas.create_line(*[(left if i % 2 == 0 else center - size / 2) + n * size / 16
                             for i, n in enumerate(path)], fill=color, width=max(1, size / 12))


def preview(canvas, app, theme, left, top, right):
    """Draw a fictional album editor entirely in the candidate's colors."""
    roles = theme.roles
    scale = (right - left) / 288
    family = app.typeface().actual("family")

    def x(n):
        return left + n * scale

    def y(n):
        return top + n * scale

    def box(a, b, c, d, fill, edge=None, radius=3):
        rounded(canvas, x(a), y(b), x(c), y(d), radius * scale, fill=roles[fill],
                outline=roles[edge] if edge else "", tags="sample-" + fill)

    def label(a, b, text, ink, size=10, bold=False):
        font = (family, -max(1, round(size * scale)), "bold" if bold else "normal")
        canvas.create_text(x(a), y(b), text=text, fill=roles[ink], anchor="w",
                           font=font, tags="sample-" + ink)

    box(0, 0, 288, 116, "appBackground", "controlBorder", 6)
    if WINDOWS:
        box(1, 1, 74, 115, "navigationBackground", radius=5)
        label(10, 16, "Gallery", "navigationText", 13, True)
        label(11, 40, "Library", "navigationText")
        box(6, 53, 69, 73, "selectedBackground")
        label(11, 63, "Albums", "selectedForeground", bold=True)
        label(11, 86, "Favorites", "navigationText")
        label(82, 14, "Edit album", "primaryText", 12, True)
        box(222, 6, 280, 22, "successBackground", radius=8)
        label(228, 14, "✓  Synced", "successForeground", 9)
        box(81, 27, 280, 110, "surface", "decorativeBorder", 4)
        label(181, 41, "Album name", "secondaryText", bold=True)
        box(181, 51, 275, 71, "inputBackground", "inputBorder")
        label(185, 61, "Weekend away", "inputText")
        box(183, 79, 228, 99, "secondaryAction", "controlBorder")
        label(188, 89, "Cancel", "onSecondaryAction")
        box(233, 79, 275, 99, "primaryAction")
        label(240, 89, "Save", "onPrimaryAction", bold=True)
        cover = (86, 32, 89, 73)
    else:
        label(9, 12, "Live preview", "primaryText", 12, True)
        box(223, 5, 281, 21, "selectedBackground", radius=8)
        label(232, 13, "Normal", "selectedForeground", 9, True)
        box(6, 26, 282, 110, "surface", radius=5)
        box(6, 26, 70, 110, "navigationBackground")
        label(14, 39, "Gallery", "navigationText", 11, True)
        label(14, 57, "Library", "navigationText", 9, True)
        box(10, 66, 65, 83, "selectedBackground")
        label(14, 74, "Albums", "selectedForeground", 9, True)
        label(14, 94, "Favorites", "navigationText", 9, True)
        label(75, 39, "Edit album", "primaryText", 11, True)
        label(185, 55, "Album name", "secondaryText", 9, True)
        box(185, 64, 275, 81, "inputBackground")
        label(190, 72, "Weekend away", "inputText", 9, True)
        box(229, 86, 275, 103, "primaryAction")
        label(239, 94, "Save", "onPrimaryAction", 10, True)
        cover = (75, 49, 103, 54)
    album_cover(canvas, theme, x(cover[0]), y(cover[1]), scale * cover[2], scale * cover[3])
    return round(y(116))


def album_cover(canvas, theme, left, top, width, height):
    """A mountain lake at sunset, independent of files and editor content."""
    sky, shade, _, lake, shore = theme.swatches
    sun = theme.roles["graphicAccent"]

    def x(n):
        return left + width * n / 100

    def y(n):
        return top + height * n / 100

    def shape(color, *points):
        canvas.create_polygon([(x(a), y(b)) for a, b in points], fill=color)

    canvas.create_rectangle(left, top, x(100), y(100), fill=theme.roles["alternateSurface"], outline="")
    radius = height * .13
    canvas.create_oval(x(67)-radius, y(26)-radius, x(67)+radius, y(26)+radius, fill=sun, outline="")
    shape(lake, (0, 54), (24, 17), (45, 43), (56, 30), (73, 48),
          (89, 23), (100, 35), (100, 100), (0, 100))
    shape(theme.roles["primaryText"], (15, 31), (24, 17), (36, 32), (26, 26), (24, 30), (21, 26))
    shape(shade, (0, 41), (36, 60), (100, 46), (100, 55), (0, 65))
    for i, length in enumerate((10, 5, 8, 3)):
        canvas.create_line(x(67-length), y(66+i*6), x(67+length), y(66+i*6), fill=sky)
    shape(shore, (0, 71), (53, 100), (0, 100))
    for a, b in ((7, 44), (17, 55), (26, 64), (34, 75)):
        shape(shore, (a, b), (a-5, 80+a/2), (a+5, 80+a/2))


def short_text(text, limit=120):
    """Keep opaque imported names on one line without modifying stored metadata."""
    text = " ".join(text.replace("\x00", " ").splitlines())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def fit_text(text, font, width):
    text = short_text(text)
    if font.measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if font.measure(text[:mid] + "…") <= width:
            low = mid
        else:
            high = mid - 1
    return text[:low] + "…"


class PaletteDialog:
    """Common window ownership, tooltips and JSON export for both dialogs."""

    def __init__(self, editor, owner, title):
        self.editor, self.owner = editor, owner
        self.app = app = editor.appearance
        self.window = window = app.make(tk.Toplevel, owner, bg=app.colors.bg)
        window.withdraw()
        window.title(title)
        window.transient(owner)
        bind_close(window, self.close)
        window.bind("<Escape>", lambda _: self.escape())
        if not WINDOWS and editor.hotkeys:
            editor.hotkeys.attach(window)
        self.tip = app.make(tk.Label, window, font=app.typeface(9), padx=6, pady=4, justify="left",
                            highlightthickness=1, highlightbackground=app.colors.strong,
                            bg=app.colors.elevated, fg=app.colors.caption)
        self.tip_job = None
        self.menu = None
        # On XWayland an override-redirect window can obscure the modal itself.
        if WINDOWS:
            self.shade = app.make(tk.Toplevel, owner, bg=app.colors.overlay, takefocus=False)
            self.shade.withdraw()
            self.shade.overrideredirect(True)
            self.shade.transient(owner)
            self.binding = owner.bind("<Configure>", self.dim, add="+")
            window.bind("<<AppearanceChanged>>", self.dim, add="+")

    def dim(self, event=None):
        if event and event.widget not in (self.owner, self.window):
            return
        owner, opacity = self.owner, self.app.colors.overlay_opacity
        if not opacity or not owner.winfo_viewable():
            self.shade.withdraw()
            return
        self.shade.geometry(f"{owner.winfo_width()}x{owner.winfo_height()}+{owner.winfo_rootx()}+{owner.winfo_rooty()}")
        self.shade.attributes("-alpha", opacity)
        if not self.shade.winfo_viewable():
            self.shade.deiconify()
            self.window.lift(self.shade)

    def size(self, width, height):
        root = self.owner
        left, top, right, bottom = work_area(root)
        scale = max(1, self.app.typeface().metrics("linespace") / 17)
        width = min(round(width * scale), right - left - 32)
        height = min(round(height * scale), bottom - top - 72)
        x = max(left, min(right - width, root.winfo_rootx() + (root.winfo_width() - width) // 2))
        y = max(top + 32, min(bottom - height, root.winfo_rooty() + (root.winfo_height() - height) // 2))
        self.window.geometry(f"{width}x{height}" if native_wayland(root) else f"{width}x{height}+{x}+{y}")

    def show(self):
        self.window.deiconify()
        self.window.update_idletasks()
        if WINDOWS:
            self.dim()
        self.window.grab_set()

    def destroy(self):
        self.hide_tip()
        if WINDOWS:
            self.owner.unbind("<Configure>", self.binding)
            self.shade.destroy()
        self.window.destroy()

    def hide_tip(self, event=None):
        if self.tip_job:
            self.window.after_cancel(self.tip_job)
            self.tip_job = None
        self.tip.place_forget()

    def tooltip(self, widget):
        def show():
            self.tip_job = None
            if widget.winfo_exists() and widget.winfo_viewable():
                self.tip.configure(text=widget.help_text, wraplength=min(self.window.winfo_width() - 24, 480))
                x = widget.winfo_rootx() - self.window.winfo_rootx()
                y = widget.winfo_rooty() - self.window.winfo_rooty() + widget.winfo_height() + 3
                if y + self.tip.winfo_reqheight() >= self.window.winfo_height():
                    y -= widget.winfo_height() + self.tip.winfo_reqheight() + 6
                self.tip.place(x=max(0, min(x, self.window.winfo_width() - self.tip.winfo_reqwidth())), y=max(0, y))
                self.tip.lift()

        def schedule(event):
            self.hide_tip()
            self.tip_job = self.window.after(650, show)

        widget.bind("<Enter>", schedule, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<FocusOut>"):
            widget.bind(event, self.hide_tip, add="+")

    def export_menu(self, widget, key, event=None):
        self.hide_tip()
        if self.menu:
            self.menu.destroy()
        c = self.app.colors
        self.menu = menu = tk.Menu(self.window, tearoff=False, font=self.app.typeface(),
                                   background=c.panel, foreground=c.panel_text,
                                   activebackground=c.select, activeforeground=c.selected)
        if key is not None:
            menu.add_command(label="Export theme…", command=lambda: self.export(key, "single"))
            if partner(self.app.themes, self.app.themes[key]):
                menu.add_command(label="Export light and dark together…", command=lambda: self.export(key, "pair"))
                menu.add_command(label="Export light and dark separately…", command=lambda: self.export(key, "split"))
            menu.add_separator()
        menu.add_command(label="Export whole collection…", command=lambda: self.export(None, "collection"))
        if event and event.type == tk.EventType.ButtonPress:
            menu.tk_popup(event.x_root, event.y_root)
        else:
            menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height(), 0)
        return "break"

    def export(self, theme_id, kind):
        if kind == "split":
            path = filedialog.askdirectory(parent=self.window, mustexist=True,
                                           title="Export light and dark separately — choose a folder without matching files")
        else:
            path = filedialog.asksaveasfilename(
                parent=self.window, title="Export themes — choose a new filename", defaultextension=".json",
                initialfile=export_name(self.app.themes.get(theme_id), kind), filetypes=[("JSON files", "*.json")])
        if not path:
            return
        try:
            files = self.editor.store.palette.export(path, theme_id, kind)
        except (OSError, ValueError) as error:
            dialogs.showerror("Could not export themes", str(error), parent=self.window)
            return
        message = "Exported " + " and ".join(item.name for item in files) + "."
        if isinstance(self, ThemeManager):
            self.feedback(message)
        else:
            dialogs.showinfo("Export themes", message, parent=self.window)


class ThemePicker(PaletteDialog):
    def __init__(self, editor):
        super().__init__(editor, editor.root, f"Color themes · {editor.root.title()}")
        window, app = self.window, self.app
        self.manager = None
        self.compact = not app.themes
        self.size_window()
        self.header = app.make(tk.Frame, window, bg=app.colors.bg)
        self.header.pack(fill="x", padx=20, pady=(14, 8))
        self.title = editor.label(self.header, "Color themes", size=16, bold=True)
        self.note = editor.label(self.header, "", color=app.colors.muted)
        self.note.configure(justify="left")
        self.warning = editor.label(self.header, "", color=app.colors.muted, size=9)
        self.warning.configure(justify="left")
        self.header.bind("<Configure>", lambda e: self.fit_header(e.width))

        body = app.make(tk.Frame, window, bg=app.colors.bg)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.canvas = canvas = app.make(tk.Canvas, body, bg=app.colors.bg, highlightthickness=0)
        bar = AutoScrollbar(body, command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.grid(row=0, column=1, sticky="ns")
        canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.grid = app.make(tk.Frame, canvas, bg=app.colors.bg)
        self.content = canvas.create_window(0, 0, anchor="nw", window=self.grid)
        canvas.bind("<Configure>", self.resize)

        footer = app.make(tk.Frame, window, bg=app.colors.bg)
        footer.pack(side="bottom", fill="x", padx=20, pady=(8, 14))
        self.status = editor.label(footer, "", color=app.colors.muted)
        self.tooltip(self.status)
        self.actions = app.make(tk.Frame, footer, bg=app.colors.bg)
        self.manage = ttk.Button(self.actions, text="Add/remove themes", command=self.open_manager)
        self.manage.pack(side="left", padx=(0, 8))
        self.done = ttk.Button(self.actions, text="Done", command=self.close, style="Accent.TButton", width=7)
        self.done.pack(side="left")
        footer.columnconfigure(0, weight=1)
        footer.bind("<Configure>", lambda e: self.fit_footer(e.width))
        body.pack(fill="both", expand=True, padx=(16, 4))

        def scroll(event):
            self.hide_tip()
            canvas.yview_scroll(wheel_steps(event), "units")

        window.bind("<MouseWheel>", scroll)
        if window.tk.call("tk", "windowingsystem") == "x11":
            window.bind("<Button-4>", scroll)
            window.bind("<Button-5>", scroll)
        for key in ("Prior", "Next"):
            window.bind(f"<{key}>", lambda e: canvas.yview_scroll(1 if e.keysym == "Next" else -1, "pages"))
        self.layout_width = 0
        self.columns = 1
        self.cards = {}
        self.toggles = {}
        self.catalog = None
        self.dark = None
        self.refresh()
        self.show()
        self.focus_current()

    def size_window(self):
        self.size(*((640, 282) if self.compact else (1056, 730)))

    def fit_header(self, width):
        inline = width >= self.title.winfo_reqwidth() + self.app.typeface().measure(self.note["text"]) + 28
        self.title.grid(row=0, column=0, sticky="w")
        self.note.grid(row=0 if inline else 1, column=1 if inline else 0,
                       padx=(14 if inline else 0, 0), sticky="w")
        self.note.configure(wraplength=0 if inline else max(1, width - 6))
        self.warning.configure(wraplength=max(1, width - 6))

    def fit_footer(self, width):
        inline = width >= self.actions.winfo_reqwidth() + self.app.typeface().measure("System Default selected.") + 32
        self.actions.grid(row=0 if inline else 1, column=1, sticky="e")
        self.status.grid(row=0, column=0, columnspan=1 if inline else 2, sticky="w", pady=3)
        available = width - (self.actions.winfo_reqwidth() if inline else 0) - 12
        self.status.configure(text=fit_text(self.status.help_text, self.app.typeface(), available))

    def open_manager(self):
        if self.manager:
            self.manager.window.lift()
        else:
            self.hide_tip()
            self.manager = ThemeManager(self)

    def escape(self):
        self.close()

    def close(self):
        if self.manager:
            self.manager.window.lift()
            return
        if self.editor.theme_picker is self:
            self.editor.theme_picker = None
        self.destroy()
        button = self.editor.theme_button
        if native_wayland(button):
            button.focus_force()
        else:
            button.focus_set()

    def focus_current(self):
        if self.manager:
            self.manager.window.lift()
            self.manager.add.focus_set()
            return
        card = self.cards.get(self.app.theme_id, self.cards[None])
        card.focus_set()
        self.reveal(card)

    def build_cards(self):
        """A pair owns one card. Preserve explicit previews across unrelated library edits."""
        previews = {key for key in self.toggles if self.catalog[key].dark != self.dark}
        for card in self.cards.values():
            card.master.destroy()
        self.catalog = self.app.themes
        self.rows = [self.new_card(None, None)]
        seen = set()
        for theme in self.catalog.values():
            if theme.id in seen:
                continue
            other = partner(self.catalog, theme)
            if other:
                seen.add(other.id)
                if other.id in previews or (theme.id not in previews and other.dark == self.dark):
                    theme, other = other, theme
            self.rows.append(self.new_card(theme, other))

    def new_card(self, theme, other):
        app = self.app
        row = app.make(tk.Canvas, self.grid, height=1, width=1, bg=app.colors.bg,
                       highlightthickness=0, cursor="hand2")
        row.fade_fills = {"border": "panel", "caption": "panel_muted"}
        card = tk.Button(row, relief="flat", bd=0, highlightthickness=0, padx=0, pady=0,
                         takefocus=True, cursor="hand2", anchor="w", justify="left")
        card.theme, card.other = theme, other
        card.configure(command=lambda: self.choose(card))
        card.bind("<FocusIn>", lambda e: self.focus(card))
        card.bind("<FocusOut>", lambda e: self.outline(card))
        card.bind("<Return>", self.activate)
        card.bind("<KP_Enter>", self.activate)
        row.bind("<ButtonRelease-1>", lambda e: self.choose(card))
        for widget in (card, row):
            widget.bind("<Enter>", lambda e: self.outline(card, True))
            widget.bind("<Leave>", lambda e: self.outline(card))
            self.tooltip(widget)
        for direction in ("Left", "Right", "Up", "Down", "Home", "End"):
            card.bind("<" + direction + ">", self.navigate)
        card.toggle = None
        if other:
            card.toggle = toggle = ttk.Button(row, command=lambda: self.toggle(card), compound="left")
            toggle.bind("<FocusIn>", lambda e: self.reveal(card))
            toggle.bind("<KP_Enter>", self.activate)
            self.tooltip(toggle)
        if theme:
            for widget in (row, card, card.toggle):
                if widget:
                    for event in ("<Button-3>", "<Shift-F10>", "<Menu>"):
                        widget.bind(event, lambda e: self.export_menu(e.widget, card.theme.id, e))
        return card

    def toggle(self, card):
        card.theme, card.other = card.other, card.theme
        card.toggle.focus_set()
        self.refresh()
        self.reveal(card)

    def choose(self, card):
        self.hide_tip()
        card.focus_set()
        self.editor.select_theme(card.theme.id if card.theme else None)
        self.reveal(card)

    def activate(self, event):
        event.widget.invoke()
        return "break"

    def navigate(self, event):
        cards = list(self.cards.values())
        index = cards.index(event.widget)
        last = len(cards) - 1
        down = 1 if not index else index + self.columns
        if index and (index - 1) // self.columns == (last - 1) // self.columns:
            down = index
        target = {"Left": index - 1, "Right": index + 1, "Up": max(0, index - self.columns),
                  "Down": min(last, down), "Home": 0, "End": last}[event.keysym]
        if 0 <= target <= last:
            self.choose(cards[target])
        return "break"

    def focus(self, card):
        self.outline(card, True)
        self.reveal(card)

    def outline(self, card, highlight=False):
        colors = self.app.colors
        row = card.master
        selected = bool(row.find_withtag("selected"))
        focus = highlight or self.window.focus_get() == card
        ink = colors.focus if focus else colors.selected_border if selected else colors.border
        if (focus or selected) and contrast(ink, card["bg"]) < 3:
            ink = card["fg"]
        row.itemconfigure("border", outline=ink, width=2 if focus or selected else 1)

    def reveal_focus(self):
        current = self.window.focus_get()
        if current in self.cards.values() or current in self.toggles.values():
            self.reveal(current)

    def reveal(self, card):
        top = self.canvas.canvasy(0)
        height = self.canvas.winfo_height()
        bounds = card.master.place_info()
        if not bounds:
            return
        y = int(bounds["y"]) - 3
        end = y + int(bounds["height"]) + 6
        if y < top or end > top + height:
            target = y if y < top or end - y > height else end - height
            self.canvas.yview_moveto(target / self.content_height)

    def resize(self, event):
        self.canvas.itemconfigure(self.content, width=event.width)
        if event.width != self.layout_width:
            self.layout(event.width)
        else:
            self.reveal_focus()

    def layout(self, width):
        if width < 60:
            return
        line = self.app.typeface().metrics("linespace")
        self.layout_width = width
        gap = round(.7 * line)
        self.columns = max(1, min(3, width // max(300, 17 * line)))
        cards = list(self.cards.values())
        y = 4
        y += self.draw_row(cards[:1], width, y, gap, 1) + gap
        for start in range(1, len(cards), self.columns):
            group = cards[start:start + self.columns]
            y += self.draw_row(group, width, y, gap, self.columns) + gap
        self.content_height = y - gap + 4
        self.grid.configure(height=self.content_height)
        self.canvas.configure(scrollregion=(0, 0, width, self.content_height))
        self.reveal_focus()

    def draw_row(self, group, width, y, gap, columns):
        cell = (width - 8 - gap * (columns - 1)) // columns
        height = max(self.draw_content(card, cell) for card in group)
        for column, card in enumerate(group):
            row = card.master
            row.place(x=4 + column * (cell + gap), y=y, width=cell, height=height)
            border = rounded(row, 1, 1, cell - 1, height - 1, 8, fill=card["bg"], tags="border")
            row.tag_lower(border)
            self.outline(card)
        return height

    def mode_icons(self, dark):
        if dark not in self.icons:
            c = self.app.colors
            size = max(14, self.app.typeface(9).metrics("linespace"))
            mask = mode_mask(size, sun=not dark)

            def icon(ink, bg):
                image = tk.PhotoImage(master=self.window, width=size + 3, height=size)
                put_mask(image, mask, ink, bg)
                return image

            self.icons[dark] = (icon(c.secondary_button_text, c.secondary_button),
                                "pressed", icon(c.pressed_text, c.pressed),
                                "active", icon(c.selected, c.select))
        return self.icons[dark]

    def draw_content(self, card, width):
        app, c = self.app, self.app.colors
        theme, other = card.theme, card.other
        row = card.master
        row.delete("all")
        selected = (theme.id if theme else None) == app.theme_id and app.dark_override is None
        small, title = app.typeface(9), app.typeface(11, bold=True)
        unit = app.typeface().metrics("linespace")
        pad = round(unit * .7)
        right = width - pad
        x = y = pad
        if theme and not app.resources.high_contrast:
            y = preview(row, app, theme, pad, y, right) + round(.5 * unit)
            step = (right - pad + 3) / len(theme.swatches)
            for i, color in enumerate(theme.swatches):
                rounded(row, pad + round(i * step), y, pad + round((i + 1) * step) - 3, y + pad, 3,
                        fill=color, outline=c.border, tags="swatch")
            y += pad + round(.45 * unit)
        if not theme:
            x += unit + pad
        end = right - 2 * unit
        height = title.metrics("linespace") + 4
        if other:
            toggle = card.toggle
            toggle.configure(text=theme.mode, image=self.mode_icons(theme.dark))
            toggle.help_text = f"Preview {short_text(other.name)} ({other.mode}). Select the card to apply it."
            height = max(height, toggle.winfo_reqheight())
            end -= toggle.winfo_reqwidth() + 8
        elif theme:
            badge = small.measure(theme.mode) + 12
            end -= badge + 8
        name = theme.name if theme else "System Default"
        text = theme.description if theme else f"Follow {desktop_style.SYSTEM_NAME} colors and appearance."
        label = f"{short_text(name)}, {theme.mode}" if theme else name
        row.help_text = card.help_text = label + ("\n" + short_text(text, 500) if text else "")
        app.configure(card, text=fit_text(name, title, end - x - 4), bg=c.panel, fg=c.panel_text,
                       activebackground=c.select, activeforeground=c.selected, font=title)
        center = y + height // 2
        card.place(x=x, y=center, anchor="w")
        after = y + height
        cx, r = right - round(.63 * unit), round(.63 * unit)
        row.create_oval(cx-r, center-r, cx+r, center+r, fill=c.select if selected else "",
                        outline=c.panel_muted, tags="selected" if selected else "empty")
        if selected:
            row.create_line(cx-r*.5, center, cx-r*.16, center+r*.34, cx+r*.52, center-r*.36,
                            fill=c.selected, width=max(2, unit // 8))
        x += card.winfo_reqwidth() + 8
        if other:
            toggle.place(x=end + 8, y=center, anchor="w")
        elif theme:
            half = small.metrics("linespace") // 2 + 2
            rounded(row, x, center-half, x+badge, center+half, 5, fill=c.panel, outline=c.strong)
            row.create_text(x + badge // 2, center, text=theme.mode, fill=c.panel_muted, font=small, tags="caption")
        else:
            symbol(row, "monitor", pad, center, unit + 2, c.panel_text)
            if x + small.measure(text) <= end:
                row.create_text(x, center, text=text, fill=c.panel_muted, font=small, anchor="w", tags="caption")
                return after + pad
        if not text:
            return after + pad
        item = row.create_text(pad, after + 3, text=fit_text(text, small, right-pad), fill=c.panel_muted,
                               font=small, anchor="nw", tags="caption")
        return row.bbox(item)[3] + pad

    def refresh(self):
        self.hide_tip()
        app = self.app
        if self.catalog is not app.themes:
            self.build_cards()
            if self.compact and app.themes:
                self.compact = False
                self.size_window()
        if self.dark != app.resources.dark:
            self.dark = app.resources.dark
            for card in self.rows:
                if card.other and card.other.dark == self.dark:
                    card.theme, card.other = card.other, card.theme
        # Always sort from library order, even after a preview changes the name.
        ordered = sorted(self.rows[1:], key=lambda card: locale.strxfrm(card.theme.name.replace("\x00", " ").casefold()))
        self.cards = {None: self.rows[0], **{card.theme.id: card for card in ordered}}
        self.toggles = {key: card.toggle for key, card in self.cards.items() if card.toggle}
        for card in self.cards.values():
            # Tk traverses siblings in stacking order when tabbing.
            self.window.tk.call("raise", card.master)
        if app.resources.high_contrast:
            note = "High contrast is active. Your choice will apply when it ends."
        elif not app.themes:
            note = "Use Add/remove themes to import a JSON theme or collection."
        elif self.toggles:
            note = "Use the sun or moon to preview. Select a card to apply it."
        elif app.dark_override is not None:
            note = f"Choose System Default to follow {desktop_style.SYSTEM_NAME}."
        else:
            note = "Choose a theme to apply it immediately."
        self.note.configure(text=note)
        active = app.themes.get(app.theme_id)
        if active:
            label = short_text(active.name)
            if partner(app.themes, active):
                label += f" ({active.mode})"
        else:
            label = "System Default" if app.dark_override is None else "Dark mode" if app.dark_override else "Light mode"
        self.status.help_text = f"{label} selected."
        warning = self.editor.store.palette.warning
        if warning:
            self.warning.configure(text=warning)
            self.warning.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        else:
            self.warning.grid_remove()
        left, top, right, bottom = work_area(self.window if self.window.winfo_viewable() else self.owner)
        line = app.typeface().metrics("linespace")
        self.window.minsize(min(right - left - 32, max(330, self.actions.winfo_reqwidth() + 48, line * 16)),
                            min(bottom - top - 72, 100 + line * 10))
        self.fit_header(max(330, self.header.winfo_width()))
        self.fit_footer(max(330, self.status.master.winfo_width()))
        self.icons = {}
        self.layout(self.canvas.winfo_width())


class ThemeManager(PaletteDialog):
    """Work on individual variants in collection order, independently of previews."""

    def __init__(self, picker):
        self.picker = picker
        super().__init__(picker.editor, picker.window, "Add/remove themes")
        app, window, label = self.app, self.window, self.editor.label
        self.size(600, 560)
        self.pending = None
        self.requests, self.exports = {}, {}
        outer = app.make(tk.Frame, window, bg=app.colors.bg)
        outer.pack(fill="both", expand=True, padx=18, pady=14)
        label(outer, "Your themes", size=16, bold=True).pack(fill="x")
        hint = label(outer, "Add a JSON theme or collection. Companion skips existing IDs and leaves "
                            "the original file unchanged.", color=app.colors.muted)
        hint.configure(justify="left")
        hint.pack(fill="x", pady=(2, 10))
        actions = app.make(tk.Frame, outer, bg=app.colors.bg)
        actions.pack(fill="x", pady=(0, 10))
        self.add = ttk.Button(actions, text="Add themes…", command=self.import_files, style="Accent.TButton")
        self.whole = ttk.Button(actions, text="Export whole collection…",
                                command=lambda: self.export(None, "collection"))
        self.add.pack(side="left")
        self.whole.pack(side="right")

        self.body = app.make(tk.Frame, outer, bg=app.colors.bg)
        self.view = Viewport(window, app)
        # Viewport binds focus and wheel events to its toplevel. Keep its scroll
        # area between the fixed commands so confirmation is always reachable.
        self.view.shell.pack(in_=self.body, fill="both", expand=True)
        self.back = ttk.Button(outer, text="Close", command=self.close, width=8)
        self.back.pack(side="bottom", anchor="e", pady=(10, 0))
        self.status = label(outer, "", color=app.colors.muted)
        self.status.configure(justify="left")
        self.status.pack(side="bottom", fill="x", pady=(6, 0))
        self.tooltip(self.status)
        self.confirm = app.make(tk.Frame, outer, bg=app.colors.bg)
        self.prompt = label(self.confirm, "")
        self.prompt.configure(justify="left")
        self.prompt.pack(fill="x", pady=(8, 6))
        self.remove = ttk.Button(self.confirm, text="Remove", command=self.remove_selected, underline=0)
        self.cancel = ttk.Button(self.confirm, text="Cancel", command=self.cancel_removal, underline=0)
        self.remove.pack(side="right")
        self.cancel.pack(side="right", padx=8)
        self.body.pack(fill="both", expand=True)
        for item in (hint, self.prompt, self.status):
            item.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(100, e.width - 8)))
        window.bind("<Alt-r>", lambda e: self.remove_selected())
        window.bind("<Alt-c>", lambda e: self.escape())
        window.bind("<<AppearanceChanged>>", lambda e: self.fit(), add="+")
        self.fit()
        self.populate(self.editor.store.palette.warning)
        self.show()
        self.add.focus_set()

    def fit(self):
        left, top, right, bottom = work_area(self.owner)
        line = self.app.typeface().metrics("linespace")
        width = max(360, self.add.winfo_reqwidth() + self.whole.winfo_reqwidth() + 52)
        self.window.minsize(min(right - left - 32, width), min(bottom - top - 72, 130 + 16 * line))

    def escape(self):
        if self.pending is None:
            self.close()
        else:
            self.cancel_removal()

    def close(self):
        self.picker.manager = None
        self.destroy()
        self.owner.grab_set()
        if native_wayland(self.owner):
            self.picker.manage.focus_force()
        else:
            self.picker.manage.focus_set()

    def feedback(self, message):
        self.status.help_text = message or ""
        self.status.configure(text=short_text(message or "", 210))

    def populate(self, message):
        self.hide_tip()
        self.pending = None
        self.confirm.pack_forget()
        self.add.configure(state="normal")
        self.whole.configure(state="normal")
        self.requests.clear()
        self.exports.clear()
        app, c, body = self.app, self.app.colors, self.view.body
        for row in body.winfo_children():
            row.destroy()
        for key, theme in app.themes.items():
            row = app.make(tk.Frame, body, bg=c.panel, highlightthickness=1, highlightbackground=c.border)
            row.pack(fill="x", pady=3, padx=(0, 4))
            request = ttk.Button(row, text="Remove…", command=lambda k=key: self.request_removal(k))
            export = ttk.Button(row, text="Export…", command=lambda k=key: self.export_menu(self.exports[k], k))
            self.requests[key], self.exports[key] = request, export
            request.pack(side="right", padx=8)
            export.pack(side="right")
            title = app.make(tk.Frame, row, bg=c.panel)
            title.pack(fill="x", expand=True, padx=8, pady=7)
            name = self.editor.label(title, "", bg=c.panel, bold=True)
            detail = self.editor.label(title, "", bg=c.panel, color=c.panel_muted, size=9)
            name.pack(fill="x")
            detail.pack(fill="x")
            for widget, text, font in ((name, theme.name, app.typeface(bold=True)),
                                       (detail, f"{theme.mode} · {key}", app.typeface(9))):
                widget.bind("<Configure>", lambda e, value=text, f=font:
                            e.widget.configure(text=fit_text(value, f, e.width - 6)))
            description = f"{short_text(theme.name)}, {theme.mode} ({short_text(key)})"
            name.help_text = detail.help_text = description
            request.help_text = f"Remove {description}"
            export.help_text = f"Export {description}"
            for widget in (name, detail, request, export):
                self.tooltip(widget)
            for widget in (request, export):
                widget.bind("<Delete>", lambda e, k=key: self.request_removal(k))
                widget.bind("<Shift-F10>", lambda e, k=key: self.export_menu(e.widget, k, e))
        self.feedback(message or ("" if app.themes else "No themes added yet."))
        self.view.schedule()
        self.add.focus_set()

    def import_files(self):
        paths = filedialog.askopenfilenames(parent=self.window, title="Add themes",
                                            filetypes=[("JSON files", "*.json")])
        if paths:
            self.feedback("Reading themes…")
            self.window.update_idletasks()
            self.populate(self.editor.import_themes(paths))

    def request_removal(self, key):
        theme = self.app.themes[key]
        self.pending = key
        message = f"Remove “{short_text(theme.name, 60)}” ({theme.mode}) from your color themes?"
        if key == self.app.theme_id:
            message += " This will restore System Default."
        self.prompt.configure(text=message)
        self.status.pack_forget()
        self.confirm.pack(side="bottom", fill="x", before=self.body)
        for button in (self.add, self.whole, *self.requests.values(), *self.exports.values()):
            button.configure(state="disabled")
        self.cancel.focus_set()

    def cancel_removal(self):
        self.pending = None
        self.confirm.pack_forget()
        self.status.pack(side="bottom", fill="x", pady=(6, 0), before=self.body)
        for button in (self.add, self.whole, *self.requests.values(), *self.exports.values()):
            button.configure(state="normal")
        self.feedback(None)
        self.add.focus_set()

    def remove_selected(self):
        if self.pending is not None:
            key = self.pending
            self.cancel_removal()
            self.populate(self.editor.remove_theme(key))
