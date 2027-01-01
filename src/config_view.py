# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Non-editable gutter and lightweight styling for the mpv.conf text widget."""
import tkinter as tk

from appearance import blend, contrast
from presets import option_line
from viewport import AutoScrollbar


def build_config_view(editor, parent, *, readonly=False):
    app = editor.appearance
    colors = app.colors
    face = app.typeface(11, fixed=True)
    gutter = app.make(tk.Canvas, parent, bg=colors.input, width=1, height=1,
                      highlightthickness=0, takefocus=False)
    text = app.make(tk.Text, parent, bg=colors.input, fg=colors.input_text, font=face,
                    insertbackground=colors.input_text, relief="flat", undo=not readonly, wrap=tk.NONE, spacing1=2, spacing3=2,
                    width=1, height=4, padx=10, pady=10, highlightbackground=colors.input)
    vertical = AutoScrollbar(parent, command=text.yview)
    horizontal = AutoScrollbar(parent, orient="horizontal", command=text.xview)
    parent.rowconfigure(0, weight=1)
    parent.columnconfigure(1, weight=1)
    gutter.grid(row=0, column=0, sticky="ns")
    text.grid(row=0, column=1, sticky="nsew")
    vertical.grid(row=0, column=2, sticky="ns")
    horizontal.grid(row=1, column=1, sticky="ew")

    pending = None

    def schedule(event=None):
        nonlocal pending
        if pending is None:
            pending = text.after_idle(redraw)

    def scroll(first, last):
        vertical.set(first, last)
        schedule()

    def highlight_line(event=None):
        text.tag_remove("caret_line", "1.0", "end")
        if not readonly and text.focus_get() is text and not app.resources.high_contrast:
            text.tag_add("caret_line", "insert linestart", "insert lineend +1c")

    def restyle(event=None):
        colors = app.colors
        background = blend(colors.input, colors.accent, .12)
        if contrast(colors.input_text, background) < 4.5:
            background = colors.input
        text.tag_configure("caret_line", background=background)
        for tag, ink in (("option", colors.accent), ("comment", colors.muted), ("value", colors.number)):
            if app.resources.high_contrast or min(contrast(ink, colors.input), contrast(ink, background)) < 4.5:
                ink = colors.input_text
            text.tag_configure(tag, foreground=ink)
        text.tag_raise("sel")
        schedule()

    def redraw():
        nonlocal pending
        pending = None
        if not text.winfo_ismapped():
            return
        highlight_line()
        digits = len(text.index("end-1c").split(".")[0])
        width = face.measure("0" * max(2, digits)) + 20
        if int(gutter["width"]) != width:
            gutter.configure(width=width)
        gutter.delete("all")
        gutter.create_line(width - 1, 0, width - 1, text.winfo_height(), fill=app.colors.rule)
        # Use Tk's actual line positions, including partial rows, padding and text scaling.
        number = int(text.index("@0,0").split(".")[0])
        ink = text.tag_cget("comment", "foreground")
        tags = {"option": [], "comment": [], "value": []}
        while info := text.dlineinfo(f"{number}.0"):
            gutter.create_text(width - 10, info[1], anchor="ne", text=number, font=face, fill=ink)
            start, end = f"{number}.0", f"{number}.end"
            line = text.get(start, end)
            if line.lstrip().startswith("#"):
                tags["comment"].extend((start, end))
            elif option_line(line):
                tags["option"].extend((start, f"{start}+{line.index('=')}c"))
                tags["value"].extend((f"{start}+{line.index('=') + 1}c", end))
            number += 1
        # Only visible ranges are tagged, regardless of the size of a paste.
        for tag, ranges in tags.items():
            text.tag_remove(tag, "1.0", "end")
            if ranges:
                text.tag_add(tag, *ranges)

    def cancel(event):
        if pending is not None:
            text.after_cancel(pending)

    text.configure(yscrollcommand=scroll, xscrollcommand=horizontal.set)
    for event in ("<<Modified>>", "<Map>", "<Configure>"):
        text.bind(event, schedule, add="+")
    text.bind("<Destroy>", cancel, add="+")
    text.winfo_toplevel().bind("<<AppearanceChanged>>", restyle, add="+")
    if readonly:
        text.configure(state="disabled")
    else:
        for event in ("<FocusIn>", "<FocusOut>", "<KeyRelease>", "<ButtonRelease-1>"):
            text.bind(event, highlight_line, add="+")
    restyle()
    return text
