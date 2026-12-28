# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Scrollable theme choices shared by the Windows and Linux desktop editors."""
import tkinter as tk
from tkinter import filedialog, ttk

from appearance import Colors, contrast, desktop_style
import theme_dialogs as dialogs
from theme_library import read_import, load_themes
from workbench import MODULES, PATHS, module_icon, rounded
from viewport import AutoScrollbar, wheel_steps
from desktop import WINDOWS, bind_close, native_wayland, work_area


def symbol(canvas, name, left, center, size, color):
    for path in PATHS[name]:
        canvas.create_line(*[(left if i % 2 == 0 else center - size / 2) + n * size / 16
                             for i, n in enumerate(path)], fill=color, width=max(1, size / 12))


def preview(canvas, app, theme, left, top, right):
    """Render Select Module with the candidate palette and a fictional preset."""
    c = Colors(app.resources, theme)
    title, small = app.typeface(8, bold=True), app.typeface(8)
    unit = title.metrics("linespace")
    pad = round(unit * .65)
    height = round(unit * 2.2)
    y = top + height // 2
    bottom = top + (1 + len(MODULES)) * height
    rounded(canvas, left, top, right, bottom, 6, fill=c.sidebar, tags="preview")
    symbol(canvas, "home", left + pad, y, unit, c.sidebar_text)
    x = left + 2 * pad + unit
    canvas.create_text(x, y, text="Select Module", fill=c.sidebar_text, font=title, anchor="w")
    available = right - x - title.measure("Select Module") - 2 * pad
    preset = "Preset  ·  Blue Hour" if small.measure("Preset  ·  Blue Hour") <= available else "Blue Hour"
    if small.measure(preset) <= available:
        canvas.create_text(right - pad, y, text=preset, fill=c.sidebar_text, font=small, anchor="e")

    for i, name in enumerate(MODULES):
        edge = top + (i + 1) * height
        y = edge + height // 2
        bg = c.row_background(i)
        canvas.create_rectangle(left, edge, right, edge + height, fill=bg, outline="")
        canvas.create_line(left, edge, right, edge, fill=c.border)
        size = round(unit * 1.55)
        ink = c.panel_accent if contrast(c.panel_accent, bg) >= 3 else c.panel_text
        module_icon(canvas, name, size, ink, bg, left + pad, y - size // 2)
        x = left + 2 * pad + size
        canvas.create_text(x, y, text=name, fill=c.panel_text, font=title, anchor="w")
        start = right - 4 * pad - small.measure("Open")
        if x + title.measure(name) + pad <= start:
            rounded(canvas, start, y - pad - 1, right - pad, y + pad + 1, 4,
                    fill=c.secondary_button if i else c.button, outline=c.strong if i else c.button)
            canvas.create_text((start + right - pad) // 2, y, text="Open", font=small,
                               fill=c.secondary_button_text if i else c.button_text)
    rounded(canvas, left, top, right, bottom, 6, fill="", outline=c.strong)
    return bottom


class ThemePicker:
    def __init__(self, editor):
        self.editor = editor
        self.app = app = editor.appearance
        self.window = window = app.make(tk.Toplevel, editor.root, bg=editor.colors.bg)
        window.withdraw()
        window.title(f"Color themes · {editor.root.title()}")
        window.transient(editor.root)
        bind_close(window, self.close)
        window.bind("<Escape>", lambda _: self.back() if self.manager else self.close())
        self.manager = None
        self.detailed = False
        self.size_window()
        self.page = page = app.make(tk.Frame, window, bg=editor.colors.bg)
        page.pack(fill="both", expand=True)
        self.header = app.make(tk.Frame, page, bg=editor.colors.bg)
        self.header.pack(fill="x", padx=16, pady=(16, 8))
        self.note = editor.label(self.header, "Choose a theme to apply it immediately.", color=editor.colors.muted)
        self.note.configure(justify="left")
        self.note.pack(fill="x")
        self.status = editor.label(self.header, "", color=editor.colors.muted, size=9)
        self.status.configure(justify="left")
        self.header.bind("<Configure>", lambda e: self.fit_header(e.width))
        footer = app.make(tk.Frame, page, bg=editor.colors.bg)
        footer.pack(side="bottom", fill="x", padx=16, pady=(8, 16))
        self.manage = ttk.Button(footer, text="Add/Remove Themes", command=self.open_manager, style="Save.TButton")
        self.manage.pack(side="left")
        self.done = ttk.Button(footer, text="Done", command=self.close, style="Use.Accent.TButton")
        self.done.pack(side="right")
        self.details = ttk.Button(footer, text="Details", command=self.toggle_details, style="Save.TButton")

        body = app.make(tk.Frame, page, bg=editor.colors.bg)
        body.pack(fill="both", expand=True, padx=(12, 4))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.canvas = canvas = app.make(tk.Canvas, body, bg=editor.colors.bg, highlightthickness=0)
        bar = AutoScrollbar(body, command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.grid(row=0, column=1, sticky="ns")
        canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.grid = app.make(tk.Frame, canvas, bg=editor.colors.bg)
        self.content = canvas.create_window(0, 0, anchor="nw", window=self.grid)
        canvas.bind("<Configure>", self.resize)

        def scroll(event):
            if not self.manager:
                canvas.yview_scroll(wheel_steps(event), "units")

        window.bind("<MouseWheel>", scroll)
        if window.tk.call("tk", "windowingsystem") == "x11":
            window.bind("<Button-4>", scroll)
            window.bind("<Button-5>", scroll)

        self.layout_width = 0
        self.columns = 1
        self.cards = {}
        self.build_cards()
        self.refresh()
        for key in ("Prior", "Next"):
            window.bind(f"<{key}>", lambda e: not self.manager and canvas.yview_scroll(
                1 if e.keysym == "Next" else -1, "pages"))
        if not WINDOWS and editor.hotkeys:
            editor.hotkeys.attach(window)
        window.deiconify()
        window.update_idletasks()
        window.grab_set()
        self.cards[app.theme_id].focus_set()
        self.reveal(self.cards[app.theme_id])

    def size_window(self):
        root = self.editor.root
        left, top, right, bottom = work_area(root)
        scale = max(1, self.app.typeface().metrics("linespace") / 17)
        rows = min(8, len(self.app.themes) + 1)
        compact_height = max(232, 98 + rows * 54)
        width = min(round((1040 if self.detailed else 440) * scale), right - left - 32)
        height = min(round((820 if self.detailed else compact_height) * scale), bottom - top - 72)
        x = max(left, min(right - width, root.winfo_rootx() + (root.winfo_width() - width) // 2))
        y = max(top + 32, min(bottom - height, root.winfo_rooty() + (root.winfo_height() - height) // 2))
        self.window.geometry(f"{width}x{height}" if native_wayland(root) else f"{width}x{height}+{x}+{y}")

    def toggle_details(self):
        self.detailed = not self.detailed
        self.size_window()
        self.refresh()
        self.window.update_idletasks()
        self.reveal(self.cards[self.app.theme_id])

    def build_cards(self):
        app, editor = self.app, self.editor
        for card in self.cards.values():
            card.master.destroy()
        self.cards.clear()
        for key, theme in [(None, None), *app.themes.items()]:
            row = app.make(tk.Canvas, self.grid, height=1, width=1, bg=editor.colors.bg,
                           highlightthickness=0, cursor="hand2")
            # Use a real button as the focus and keyboard target for each card.
            card = tk.Button(row, text=theme.name if theme else "System Default", relief="flat", bd=0,
                             highlightthickness=0, padx=0, pady=0, takefocus=True, cursor="hand2",
                             font=app.typeface(), anchor="w", justify="left",
                             command=lambda k=key: editor.select_theme(k))
            card.bind("<FocusIn>", lambda e: self.focus(e.widget))
            card.bind("<FocusOut>", lambda e: self.outline(e.widget))
            card.bind("<Enter>", lambda e: self.outline(e.widget, True))
            card.bind("<Leave>", lambda e: self.outline(e.widget))
            card.bind("<Return>", self.activate)
            row.bind("<ButtonRelease-1>", lambda e, b=card: self.choose(b))
            row.bind("<Enter>", lambda e, b=card: self.outline(b, True))
            row.bind("<Leave>", lambda e, b=card: self.outline(b))
            for direction in ("Left", "Right", "Up", "Down", "Home", "End"):
                card.bind("<" + direction + ">", self.navigate)
            self.cards[key] = card

    def open_manager(self):
        try:
            load_themes(self.editor.store.custom_themes, strict=True)
        except ValueError:
            dialogs.showerror("Check saved themes", "Keep a copy of changes.json and repair or restore "
                              "the custom_themes list before changing it.", parent=self.window)
            return
        self.page.pack_forget()
        self.manager = ThemeManager(self)
        self.refresh()
        self.window.update_idletasks()
        self.manager.add.focus_set()

    def back(self):
        focused = self.window.focus_get() is not None
        self.manager.frame.destroy()
        self.manager = None
        self.page.pack(fill="both", expand=True)
        self.window.update_idletasks()
        self.refresh()
        if focused and not WINDOWS:
            # X11 can drop focus when the focused tree is destroyed.
            self.manage.after_idle(self.manage.focus_force)
        else:
            self.manage.focus_set()
        self.reveal(self.cards[self.app.theme_id])

    def fit_header(self, width):
        self.note.configure(wraplength=width)
        self.status.configure(wraplength=width)

    def close(self):
        if self.editor.theme_picker is self:
            self.editor.theme_picker = None
        self.window.destroy()
        button = self.editor.theme_button
        if native_wayland(button):
            # Destroying the picker clears Tk's keyboard focus. Restore the
            # widget within Companion while the compositor activates its owner.
            button.focus_force()
        else:
            button.focus_set()

    def activate(self, event):
        self.choose(event.widget)
        return "break"

    def choose(self, card):
        card.focus_set()
        card.invoke()
        self.reveal(card)

    def navigate(self, event):
        cards = list(self.cards.values())
        index = cards.index(event.widget)
        target = {"Left": index - 1, "Right": index + 1, "Up": index - self.columns,
                  "Down": index + self.columns if index else 1, "Home": 0, "End": len(cards) - 1}[event.keysym]
        self.choose(cards[max(0, min(target, len(cards) - 1))])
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
        row.itemconfigure("border", outline=ink, width=2 if focus else 1)

    def reveal_focus(self):
        current = self.window.focus_get()
        if current in self.cards.values():
            self.reveal(current)

    def reveal(self, card):
        top = self.canvas.canvasy(0)
        height = self.canvas.winfo_height()
        # During reflow Tk has not yet assigned the new widget geometry.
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
        self.columns = max(1, min(3, width // (16 * line + gap))) if self.detailed else 1
        cards = list(self.cards.items())
        y = 4
        y += self.draw_row(cards[:1], width, y, gap, 1) + gap
        for start in range(1, len(cards), self.columns):
            group = cards[start:start + self.columns]
            y += self.draw_row(group, width, y, gap, self.columns) + gap
        self.content_height = y - gap + 4
        self.grid.configure(height=self.content_height)
        self.canvas.configure(scrollregion=(0, 0, width, self.content_height))
        self.canvas.delete("hint")
        if not self.app.themes:
            self.canvas.create_text(width // 2, self.content_height + gap, anchor="n", justify="center",
                                    text="Use Add/Remove Themes to import a JSON theme or collection.",
                                    font=self.app.typeface(), fill=self.app.colors.muted, width=width - 16,
                                    tags="hint")
            self.canvas.configure(scrollregion=(0, 0, width, self.canvas.bbox("hint")[3] + gap))
        # Moving the embedded frame during a scroll must not pull focus back into view.
        self.reveal_focus()

    def draw_row(self, group, width, y, gap, columns):
        cell = (width - 8 - gap * (columns - 1)) // columns
        height = max(self.draw_content(key, card, cell) for key, card in group)
        for column, (_, card) in enumerate(group):
            row = card.master
            row.place(x=4 + column * (cell + gap), y=y, width=cell, height=height)
            border = rounded(row, 1, 1, cell - 1, height - 1, 4, fill=card["bg"], tags="border")
            row.tag_lower(border)
            self.outline(card)
        return height

    def draw_choice(self, card, theme, selected, width):
        """Keep a keyboard-accessible button beside three representative colors."""
        app, c = self.app, self.app.colors
        row = card.master
        line = app.typeface().metrics("linespace")
        size, pad = round(line * .94), round(line * .59)
        x = pad + (line + 6 if selected else 0)
        chips = 0 if app.resources.high_contrast else 3 * (size + pad)
        bg, fg = (c.highlight, c.highlight_text) if selected else (c.secondary_button, c.secondary_button_text)
        card.configure(bg=bg, fg=fg, activebackground=c.select, activeforeground=c.selected,
                       font=app.typeface(), wraplength=max(line, width - x - chips - pad - 4))
        height = max(round(line * 2.47), card.winfo_reqheight() + pad)
        center = height // 2
        card.place(x=x, y=center, anchor="w")
        if selected:
            row.create_line(pad, center, pad + size * .28, center + size * .29,
                            pad + size * .84, center - size * .29, fill=fg, width=2, tags="selected")
        if chips:
            palette = Colors(app.system_resources, theme)
            for i, color in enumerate((palette.bg, palette.input_border, palette.button)):
                left = width - chips + i * (size + pad)
                top = center - size // 2
                rounded(row, left, top, left + size, top + size, 3, fill=color, tags="swatch")
        return height

    def draw_content(self, key, card, width):
        app, c = self.app, self.app.colors
        theme = app.themes.get(key)
        row = card.master
        row.delete("all")
        selected = key == app.theme_id and app.dark_override is None
        if not self.detailed:
            return self.draw_choice(card, theme, selected, width)
        small = app.typeface(9)
        unit = app.typeface().metrics("linespace")
        pad = round(unit * .8)
        right = width - pad
        x = y = pad
        if theme and not app.resources.high_contrast:
            y = preview(row, app, theme, pad, y, right) + round(.55 * unit)
            step = (right - pad + 3) / len(theme.swatches)
            for i, color in enumerate(theme.swatches):
                rounded(row, pad + round(i * step), y, pad + round((i + 1) * step) - 3, y + pad, 4,
                        fill=color, outline=c.strong, tags="swatch")
            y += pad + round(.45 * unit)
        if not theme:
            x += unit + pad
        end = right - 2 * unit
        card.configure(bg=c.panel, fg=c.panel_text, activebackground=c.select, activeforeground=c.selected,
                       font=app.typeface(11, bold=True),
                       wraplength=max(1, end - x - 6))
        card.place(x=x, y=y, anchor="nw")
        center = y + card.winfo_reqheight() // 2
        after = y + card.winfo_reqheight()
        cx, r = right - round(.63 * unit), round(.63 * unit)
        row.create_oval(cx-r, center-r, cx+r, center+r, fill=c.select if selected else "",
                        outline=c.panel_muted, tags="selected" if selected else "empty")
        if selected:
            row.create_line(cx-r*.5, center, cx-r*.16, center+r*.34, cx+r*.52, center-r*.36,
                            fill=c.selected, width=max(2, unit // 8))
        x += card.winfo_reqwidth() + 8
        if theme:
            mode = "Dark" if theme.dark else "Light"
            badge = small.measure(mode) + 10
            half = small.metrics("linespace") // 2 + 2
            if x + badge > end:
                x, center = pad, after + half + 3
            rounded(row, x, center-half, x+badge, center+half, 5, fill=c.panel, outline=c.border)
            row.create_text(x + badge // 2, center, text=mode, fill=c.panel_muted, font=small)
            after = max(after, center + half)
            text = theme.description
        else:
            symbol(row, "monitor", pad, center, unit + 2, c.panel_text)
            text = f"Follow {desktop_style.SYSTEM_NAME} colors and appearance."
            if x + app.typeface().measure(text) <= end:
                row.create_text(x, center, text=text, fill=c.panel_muted, font=app.typeface(), anchor="w")
                return after + pad
        item = row.create_text(pad, after + 3, text=text, fill=c.panel_muted,
                               font=small, width=right-pad, anchor="nw")
        return row.bbox(item)[3] + pad

    def refresh(self):
        if self.app.system_resources.high_contrast:
            note = "Your choice takes effect when you turn off high contrast."
        elif self.app.dark_override is not None:
            note = "A manual light or dark mode is active."
        else:
            note = ""
        self.status.configure(text=note)
        if note:
            self.status.pack(fill="x", pady=(4, 0))
        else:
            self.status.pack_forget()
        if self.app.themes:
            self.details.configure(text="Compact" if self.detailed else "Details")
            self.details.pack(side="left", padx=8)
        else:
            self.detailed = False
            self.details.pack_forget()
        left, top, right, bottom = work_area(self.window if self.window.winfo_viewable() else self.editor.root)
        line = self.app.typeface().metrics("linespace")
        buttons = self.manage.winfo_reqwidth() + self.done.winfo_reqwidth() + self.details.winfo_reqwidth() + 48
        self.window.minsize(min(right - left - 32, max(buttons, 320, line * 16)),
                            min(bottom - top - 72, (180 + line * 8) if self.manager else (100 + line * 7)))
        if self.header.winfo_width() > 1:
            self.fit_header(self.header.winfo_width())
        self.layout(self.canvas.winfo_width())


class ThemeManager:
    """Manage saved copies without applying themes while selecting rows."""

    def __init__(self, picker):
        self.picker = picker
        self.editor, app = picker.editor, picker.app
        self.frame = frame = app.make(tk.Frame, picker.window, bg=app.colors.bg)
        frame.pack(fill="both", expand=True, padx=16, pady=(12, 16))
        title = self.editor.label(frame, "Manage themes", size=11, bold=True)
        title.pack(fill="x")
        title.bind("<Configure>", lambda e: title.configure(wraplength=max(100, e.width - 4)))
        hint = self.editor.label(frame, "Add or remove local copies. Your JSON files stay unchanged.",
                                 color=app.colors.muted)
        hint.configure(justify="left")
        hint.pack(fill="x", pady=(2, 12))
        hint.bind("<Configure>", lambda e: hint.configure(wraplength=max(100, e.width - 8)))
        footer = app.make(tk.Frame, frame, bg=app.colors.bg)
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        self.add = ttk.Button(footer, text="Add from JSON…", command=self.import_files, style="Use.Accent.TButton")
        self.remove = ttk.Button(footer, text="Remove Selected", command=self.remove_selected, state="disabled",
                                 style="Save.TButton")
        self.back = ttk.Button(footer, text="Back", command=picker.back, style="Save.TButton")
        footer.columnconfigure(0, weight=1)
        footer.bind("<Configure>", lambda e: self.fit_actions(e.width))
        self.status = self.editor.label(frame, "", color=app.colors.muted)
        self.status.pack(side="bottom", fill="x", pady=(8, 0))
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=max(100, e.width - 8)))
        body = app.make(tk.Frame, frame, bg=app.colors.bg)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.list = tree = ttk.Treeview(body, columns=("name", "mode", "id"), show="headings",
                                        selectmode="extended", height=4)
        for key, heading, width in (("name", "Theme", 166), ("mode", "Mode", 90), ("id", "Theme ID", 140)):
            tree.heading(key, text=heading, anchor="w")
            tree.column(key, width=width, minwidth=70, stretch=key != "mode")
        bar = AutoScrollbar(body, command=tree.yview)
        across = AutoScrollbar(body, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=bar.set, xscrollcommand=across.set)
        bar.grid(row=0, column=1, sticky="ns")
        across.grid(row=1, column=0, sticky="ew")
        tree.grid(row=0, column=0, sticky="nsew")
        tree.bind("<<TreeviewSelect>>", lambda _: self.remove.configure(
            state="normal" if tree.selection() else "disabled"))
        tree.bind("<Control-a>", lambda _: tree.selection_set(tree.get_children()))
        tree.bind("<Delete>", lambda _: self.remove_selected())
        self.fit_actions(picker.window.winfo_width() - 32)
        self.populate()

    def fit_actions(self, width):
        inline = sum(b.winfo_reqwidth() for b in (self.add, self.remove, self.back)) + 16 <= width
        self.add.grid(row=0, column=0, columnspan=1 if inline else 3, sticky="e", pady=(0, 0 if inline else 6))
        self.remove.grid(row=0 if inline else 1, column=1, padx=8)
        self.back.grid(row=0 if inline else 1, column=2)
        self.list.column("mode", width=self.picker.app.typeface().measure("Mode") + 32)

    def populate(self, message=""):
        tree = self.list
        tree.delete(*tree.get_children())
        for index, theme in enumerate(self.picker.app.themes.values()):
            tree.insert("", "end", iid=str(index), values=(theme.name, "Dark" if theme.dark else "Light", theme.id))
        self.remove.configure(state="disabled")
        hint = "Ctrl or Shift selects multiple rows." if tree.get_children() else "No custom themes yet."
        self.status.configure(text=message or hint)

    def import_files(self):
        paths = filedialog.askopenfilenames(parent=self.picker.window, title="Add themes or collections",
                                            filetypes=[("JSON files", "*.json"), ("All files", "*")])
        if not paths:
            return
        try:
            incoming = read_import(paths)
        except (OSError, ValueError) as error:
            dialogs.showerror("Could not add themes", str(error), parent=self.picker.window)
            return
        items = {item["id"].casefold(): item for item in self.editor.store.custom_themes}
        matches = [item for item in incoming if item["id"].casefold() in items]
        if matches:
            names = self.summary([items[item["id"].casefold()] for item in matches])
            replace = dialogs.askyesnocancel(
                "Matching theme IDs", f"Replace these saved themes?\n\n{names}\n\n"
                "Choose No to add only new themes.", parent=self.picker.window)
            if replace is None:
                return
            if not replace:
                incoming = [item for item in incoming if item["id"].casefold() not in items]
        if not incoming:
            self.status.configure(text="All selected themes are already in your library.")
            return
        for item in incoming:
            key = item["id"].casefold()
            if key in items:
                item["id"] = items[key]["id"]
            items[key] = item
        noun = "theme" if len(incoming) == 1 else "themes"
        self.save(list(items.values()), f"Imported {len(incoming)} {noun}. Choose Back to preview.")

    @staticmethod
    def summary(items):
        names = [f'{item["name"]} ({item["id"]})' for item in items[:5]]
        if len(items) > 5:
            names.append(f"and {len(items) - 5} more")
        return "\n".join(names)

    def remove_selected(self):
        selected = {int(row) for row in self.list.selection()}
        if not selected:
            return
        items = self.editor.store.custom_themes
        removed = [items[i] for i in sorted(selected)]
        message = f"Remove these themes from Companion?\n\n{self.summary(removed)}"
        if any(item["id"] == self.picker.app.theme_id for item in removed):
            message += "\n\nThe active theme will switch to System Default."
        if dialogs.askyesno("Remove themes", message, parent=self.picker.window):
            self.save([item for i, item in enumerate(items) if i not in selected],
                      f"Removed {len(selected)}. Original files are unchanged.")

    def save(self, items, message):
        picker, app = self.picker, self.picker.app
        previous_count = len(app.themes)
        try:
            app.themes = self.editor.store.save_themes(items)
        except (OSError, ValueError) as error:
            dialogs.showerror("Could not save themes", str(error), parent=picker.window)
            return
        if app.theme_id not in app.themes:
            app.theme_id = None
        picker.build_cards()
        self.editor.apply_appearance(selection_changed=True)
        if previous_count != len(app.themes) and not picker.detailed:
            picker.size_window()
        self.populate(message)
        self.add.focus_set()
