# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Scroll only when the controls need more space than the window can offer."""
import tkinter as tk
from tkinter import ttk

from desktop import work_area


def wheel_steps(event):
    if event.num in (4, 5):
        return -1 if event.num == 4 else 1
    return -round(event.delta / 120)


class Viewport:
    def __init__(self, window, appearance, *, fit=False, sidebar=False):
        self.window = window
        self.fit = fit
        self.sidebar = sidebar
        self.pending = None
        self.focus = None
        self.layout = None
        self.shell = appearance.make(tk.Frame, window, bg=appearance.colors.bg)
        if sidebar:
            self.shell.pack(side="left", fill="y")
        else:
            self.shell.pack(fill="both", expand=True)
        self.shell.columnconfigure(0, weight=1)
        self.shell.rowconfigure(0, weight=1)
        # Tk treats an initial 1x1 canvas as unmapped until a resize.
        self.canvas = canvas = appearance.make(tk.Canvas, self.shell, bg=appearance.colors.bg,
                                                highlightthickness=0, width=2, height=2, takefocus=False)
        canvas.grid(row=0, column=0, sticky="nsew")
        self.vertical = ttk.Scrollbar(self.shell, command=canvas.yview)
        self.horizontal = ttk.Scrollbar(self.shell, orient="horizontal", command=canvas.xview)
        canvas.configure(xscrollcommand=self.horizontal.set, yscrollcommand=self.vertical.set)
        self.body = appearance.make(tk.Frame, canvas, bg=appearance.colors.bg)
        self.item = canvas.create_window(0, 0, anchor="nw", window=self.body)
        # The requested size can change even when the canvas constrains the frame.
        # Coalesce descendant layout events, including live font and page changes.
        window.bind("<Configure>", self.schedule, add="+")
        window.bind("<FocusIn>", self.on_focus, add="+")
        window.bind("<MouseWheel>", self.on_wheel, add="+")
        if window.tk.call("tk", "windowingsystem") == "x11":
            for event in ("<Button-4>", "<Button-5>"):
                window.bind(event, self.on_wheel, add="+")
        window.bind("<Destroy>", self.on_destroy, add="+")

    def home(self):
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.schedule()

    def schedule(self, event=None):
        if self.pending is None:
            self.pending = self.window.after_idle(self.resize)

    def on_destroy(self, event):
        if event.widget is self.window and self.pending:
            self.window.after_cancel(self.pending)
            self.pending = None

    def resize(self):
        self.pending = None
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        if self.fit:
            left, top, right, bottom = work_area(self.window)
            # Leave room for non-client borders and the title bar.
            available_x = max(1, right - left - self.window.winfo_pixels("0.3i"))
            available_y = max(1, bottom - top - self.window.winfo_pixels("0.7i"))
        else:
            available_x, available_y = self.shell.winfo_width(), self.shell.winfo_height()

        # A scrollbar on either axis can force the other one to appear.
        bar_x, bar_y = self.vertical.winfo_reqwidth(), self.horizontal.winfo_reqheight()
        down = height > available_y
        if self.sidebar:
            # Reserve just the navigation width, including a scrollbar only
            # when the window is too short for all actions.
            available_x = min(width + down * bar_x, max(1, self.window.winfo_width() - 32))
        across = width > available_x - down * bar_x
        down = height > available_y - across * bar_y
        across = width > available_x - down * bar_x
        view_x, view_y = max(1, available_x - down * bar_x), max(1, available_y - across * bar_y)
        if self.fit:
            view_x, view_y = min(view_x, width), min(view_y, height)
        width, height = max(view_x, width), max(view_y, height)
        layout = (width, height, view_x, view_y, across, down)
        if self.layout != layout:
            self.layout = layout
            if self.fit:
                self.canvas.configure(width=view_x, height=view_y)
            elif self.sidebar:
                self.canvas.configure(width=view_x)
            if across:
                self.horizontal.grid(row=1, column=0, sticky="ew")
            else:
                self.horizontal.grid_remove()
            if down:
                self.vertical.grid(row=0, column=1, sticky="ns")
            else:
                self.vertical.grid_remove()
            self.canvas.itemconfigure(self.item, width=width, height=height)
            self.canvas.configure(scrollregion=(0, 0, width, height))
        if self.focus:
            self.reveal(self.focus)
            self.focus = None

    def on_focus(self, event):
        if isinstance(event.widget, tk.Widget) and str(event.widget).startswith(str(self.body) + "."):
            self.focus = event.widget
            self.schedule()

    def reveal(self, widget):
        if not widget.winfo_exists() or not widget.winfo_ismapped():
            return

        def expose(near, length, total, view, move):
            start, end = view()
            if end - start >= 1:
                return
            far = near + length
            if near < start * total or length > (end - start) * total:
                move((near - 4) / total)
            elif far > end * total:
                move((far + 4) / total - (end - start))

        expose(widget.winfo_rootx() - self.body.winfo_rootx(), widget.winfo_width(),
               self.body.winfo_width(), self.canvas.xview, self.canvas.xview_moveto)
        expose(widget.winfo_rooty() - self.body.winfo_rooty(), widget.winfo_height(),
               self.body.winfo_height(), self.canvas.yview, self.canvas.yview_moveto)

    def on_wheel(self, event):
        if not str(event.widget).startswith(str(self.shell) + "."):
            return
        if isinstance(event.widget, (tk.Listbox, tk.Text, tk.Scale, ttk.Combobox, ttk.Treeview)):
            return  # Preserve widgets' own wheel handling.
        steps = wheel_steps(event)
        if event.state & 1 or not self.vertical.winfo_ismapped():  # Shift scrolls horizontally.
            self.canvas.xview_scroll(steps, "units")
        else:
            self.canvas.yview_scroll(steps, "units")


class AutoScrollbar(ttk.Scrollbar):
    """Grid a scrollbar only when there is content outside the view."""

    def set(self, first, last):
        if float(first) <= 0 and float(last) >= 1:
            if self.winfo_manager():
                self.grid_remove()
        elif not self.winfo_manager():
            self.grid()
        super().set(first, last)
