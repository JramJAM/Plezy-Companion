# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Keep native Windows prompts for System Default and use theme roles for custom prompts."""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from viewport import Viewport
from desktop import active_dialog, bind_close, native_wayland, work_area


def show_license(owner):
    """Read the same license in a checkout and in an extracted portable copy."""
    if "license" in owner.children or owner.tk.call("grab", "current", owner):
        return
    folder = Path(__file__).resolve().parent
    path = (folder.parent if folder.name == "src" else folder) / "LICENSE"
    try:
        terms = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        showerror("License unavailable", "Restore the LICENSE file from the original download.", parent=owner)
        return

    app, colors = owner.appearance, owner.appearance.colors
    window = app.make(tk.Toplevel, owner, name="license", bg=colors.bg)
    window.withdraw()
    window.title(f"{owner.title()} · License")
    window.transient(owner)
    scale = round(owner.winfo_fpixels("1i")) / 96
    left, top, right, bottom = work_area(owner)
    width = min(round(646 * scale), right - left - 32)
    height = min(round(520 * scale), bottom - top - 64)
    window.minsize(min(width, round(380 * scale)), min(height, round(300 * scale)))
    x = max(left, min(right - width - 16, owner.winfo_rootx() + (owner.winfo_width() - width) // 2))
    y = max(top, min(bottom - height - 48, owner.winfo_rooty() + (owner.winfo_height() - height) // 2))
    window.geometry(f"{width}x{height}" if native_wayland(window) else f"{width}x{height}+{x}+{y}")

    app.make(tk.Label, window, text="License", font=app.typeface(17, bold=True),
             bg=colors.bg, fg=colors.heading).pack(anchor="w", padx=18, pady=(14, 0))
    note = app.make(tk.Label, window, text="Copyright © 2026 JramJAM · GPL-3.0-or-later", anchor="w",
                    justify="left", font=app.typeface(), bg=colors.bg, fg=colors.muted)
    note.pack(fill="x", padx=18, pady=(2, 12))
    note.bind("<Configure>", lambda e: note.configure(wraplength=max(1, e.width - 4)))
    body = app.make(tk.Frame, window, name="body", bg=colors.bg)
    close = ttk.Button(window, name="close", text="Close", style="Accent.TButton")
    close.pack(side="bottom", anchor="e", padx=18, pady=14)
    body.pack(fill="both", expand=True, padx=18)
    text = app.make(tk.Text, body, name="terms", width=1, height=1, wrap="word", takefocus=True,
                    bg=colors.input, fg=colors.input_text, highlightbackground=colors.input_border,
                    relief="flat", padx=10, pady=8)
    bar = ttk.Scrollbar(body, command=text.yview)
    text.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    text.pack(fill="both", expand=True)
    text.insert("1.0", terms)
    text.configure(state="disabled")
    text.mark_set("insert", "1.0")
    text.yview_moveto(0)

    def focus_close(event):
        close.focus_set()
        return "break"

    def dismiss(event=None):
        window.tk.call("tk::RestoreFocusGrab", window, text, "withdraw")
        window.destroy()
        return "break"

    text.bind("<Tab>", focus_close)
    close.configure(command=dismiss)
    bind_close(window, dismiss)
    window.bind("<Escape>", dismiss)
    window.deiconify()
    window.update_idletasks()
    window.tk.call("tk::SetFocusGrab", window, text)


def _prompt(kind, title, message, parent, editing=None):
    app = getattr(parent._root(), "appearance", None)
    if not app or (sys.platform == "win32" and not app.theme):
        if editing:
            message += f"\n\nEditing {editing}"
        return getattr(messagebox, kind)(title, message, parent=parent)

    owner = parent.winfo_toplevel()
    # A delayed save error can arrive while another dialog owns the grab.
    target = active_dialog(owner) or owner
    colors = app.colors
    # XWayland can stack an override-redirect window above the managed
    # dialog and ignore its alpha. Use only the modal transient on Linux.
    scrim = None
    if sys.platform == "win32":
        scrim = app.make(tk.Toplevel, owner, bg=colors.overlay, takefocus=False)
        scrim.withdraw()
        scrim.overrideredirect(True)
        scrim.transient(owner)
    window = app.make(tk.Toplevel, owner, bg=colors.elevated)
    window.withdraw()
    window.title(title)
    if window.tk.call("winfo", "viewable", target):
        window.transient(target)
        if sys.platform.startswith("linux") and not native_wayland(window):
            window.attributes("-type", "dialog")
    window.resizable(False, False)

    view = Viewport(window, app, fit=True)
    app.configure(view.body, bg=colors.elevated)
    body = app.make(tk.Frame, view.body, bg=colors.elevated)
    body.pack(fill="x", padx=20, pady=(20, 16))
    symbol, role = {"showerror": ("!", "error"), "showinfo": ("i", "information")}.get(kind, ("?", "warn"))
    icon = app.make(tk.Label, body, font=app.typeface(14, bold=True), width=2)
    app.configure_status(icon, symbol, role)
    icon.pack(side="left", anchor="n", padx=(0, 12))
    left, _, right, _ = work_area(owner)
    wrap = min(app.typeface().measure("0") * 54, (right - left) * 2 // 3)
    copy = app.make(tk.Frame, body, bg=colors.elevated)
    copy.pack(side="left")
    app.make(tk.Label, copy, text=message, wraplength=wrap, justify="left",
             font=app.typeface(11, bold=True) if editing else app.typeface(),
             bg=colors.elevated, fg=colors.caption).pack(anchor="w")
    if editing:
        app.make(tk.Label, copy, text=f"Editing {editing}", wraplength=wrap, justify="left",
                 font=app.typeface(), bg=colors.elevated, fg=colors.panel_muted).pack(anchor="w", pady=(6, 0))

    actions = app.make(tk.Frame, view.body, bg=colors.elevated)
    actions.pack(anchor="e", padx=16, pady=(0, 16))
    options = [("Yes", True), ("No", False)] if kind.startswith("ask") else [("OK", "ok")]
    if kind == "askyesnocancel":
        if editing:
            options = [("Save", True), ("Discard", False)]
        options.append(("Cancel", None))
    result = options[-1][1]  # Closing a confirmation never accepts it.

    def finish(value):
        nonlocal result
        result = value
        window.destroy()
        return "break"

    for index, (label, value) in enumerate(options):
        button = ttk.Button(actions, text=label, underline=0, command=lambda v=value: finish(v))
        button.pack(side="left", padx=4)
        button.bind("<Return>", lambda _, v=value: finish(v))
        window.bind(f"<Alt-{label[0].lower()}>", lambda _, v=value: finish(v))
        if index == 0:
            button.configure(style="Accent.TButton")
            primary = button
    if editing:
        # Keep existing accelerators alongside the explicit button labels.
        window.bind("<Alt-y>", lambda _: finish(True))
        window.bind("<Alt-n>", lambda _: finish(False))
    window.bind("<Escape>", lambda _: finish(options[-1][1]))
    bind_close(window, window.destroy)

    def update_scrim(event=None):
        if event and event.widget not in (window, owner):
            return
        opacity = app.colors.overlay_opacity
        if opacity and owner.winfo_viewable():
            scrim.geometry(f"{owner.winfo_width()}x{owner.winfo_height()}+{owner.winfo_rootx()}+{owner.winfo_rooty()}")
            scrim.attributes("-alpha", opacity)
            scrim.deiconify()
            window.lift(scrim)
        else:
            scrim.withdraw()

    if scrim is not None:
        window.bind("<<AppearanceChanged>>", update_scrim)
        owner_binding = owner.bind("<Configure>", update_scrim, add="+")
    try:
        if scrim is not None:
            update_scrim()
        window.update_idletasks()
        view.resize()
        # Tk's dialog helpers also handle off-screen placement and nested grabs.
        window.tk.call("tk::PlaceWindow", window, "widget", target)
        if sys.platform.startswith("linux") and not native_wayland(window):
            window.lift()
        window.tk.call("tk::SetFocusGrab", window, primary)
        window.wait_window()
    finally:
        try:
            owner_exists = owner.winfo_exists()
        except tk.TclError:  # Closing the whole app also destroys its Tcl commands.
            owner_exists = False
        if owner_exists:
            if scrim is not None:
                owner.unbind("<Configure>", owner_binding)
                scrim.destroy()
            window.tk.call("tk::RestoreFocusGrab", window, primary)
    return result


def showerror(title, message, *, parent):
    return _prompt("showerror", title, message, parent)


def showinfo(title, message, *, parent):
    return _prompt("showinfo", title, message, parent)


def askyesno(title, message, *, parent):
    return _prompt("askyesno", title, message, parent)


def askyesnocancel(title, message, *, parent, editing=None):
    return _prompt("askyesnocancel", title, message, parent, editing)
