# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared per-show settings, title lookup and subtitle summaries for both desktops."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import threading

from auto_shaders import CUTOFFS, valid_rules
from settings_validation import valid_text


POSITIONS = {"bottom": "Bottom", "center": "Middle", "top": "Top"}


def subtitle_description(settings):
    return f"{POSITIONS[settings['position']]} · {settings['size']}%"


def _distinguish(title, key):
    try:
        parts = json.loads(key)
        if isinstance(parts, list) and len(parts) == 2 and all(valid_text(str(part)) for part in parts):
            return f"{title or 'Series'} · {parts[1]} ({parts[0]})"
    except (ValueError, RecursionError):
        pass  # Keep older or unknown series identifiers editable.
    return f"{title or 'Series'} · {key}"


class ShowCatalog:
    """Read missing series names on a worker. Update the Store only on the UI thread."""

    def __init__(self, editor, schedule, cancel):
        self.editor = editor
        self.store = editor.store
        self.schedule = schedule
        self.cancel = cancel
        self.snapshot = self.preset_context = self.subtitle_context = None
        self.lookup = self.lookup_job = None
        self.stopping = threading.Event()
        self.reader = ThreadPoolExecutor(max_workers=1)

    def keys(self):
        local = self.store.local
        return set(local.get("show_titles", {})) | set(local.get("switcher", {}).get("shows", {})) | set(self.store.subtitles)

    def open(self):
        self.refresh()
        missing = self.keys() - self.store.local.get("show_titles", {}).keys()
        if missing and self.lookup is None:
            database = self.store.preferences.with_name("plezy_downloads.db")
            self.lookup = self.reader.submit(self.lookup_titles, database, missing, self.stopping)
            self.lookup_job = self.schedule(100, self._finish_lookup)

    def _finish_lookup(self):
        if not self.lookup.done():
            self.lookup_job = self.schedule(100, self._finish_lookup)
            return
        lookup, self.lookup, self.lookup_job = self.lookup, None, None
        try:
            names = lookup.result()
        except (sqlite3.Error, OSError):
            return  # The saved associations remain editable by series ID.
        missing = self.keys() - self.store.local.get("show_titles", {}).keys()
        try:
            self.store.remember_titles({key: name for key, name in names.items() if key in missing})
        except OSError:
            self.warn("Could not save show titles. Try reopening this page.")
            return
        self.refresh()

    def close(self):
        if self.lookup_job is not None:
            self.cancel(self.lookup_job)
        self.stopping.set()
        self.reader.shutdown(wait=False, cancel_futures=True)

    def visible_rows(self, query):
        local = self.store.local
        playing = self.editor.playing_show[0] if self.editor.playing_show else None
        snapshot = (local.get("show_titles", {}), local.get("switcher", {}).get("shows", {}),
                    self.store.subtitles, query, self.editor.document["presets"], playing)
        if snapshot == self.snapshot:
            return
        self.snapshot = snapshot
        titles, _, _, query, presets, _ = snapshot
        keys = self.keys()
        counts = Counter(titles.get(key) for key in keys)
        rows = []
        for key in keys:
            title = titles.get(key)
            if not title or counts[title] > 1:
                title = _distinguish(title, key)
            if query.casefold() not in title.casefold():
                continue
            row = self.store.show_row(key, presets)
            subs = self.store.subtitles.get(key)
            rows.append((title, key, presets[row]["name"] if row is not None else "—",
                         subtitle_description(subs) if subs else "—"))
        rows.sort(key=lambda item: (item[1] != playing, item[0].casefold(), item[1]))
        note = "Shows from Plezy’s local episode history" if rows else (
            "No matching shows. Try part of a title." if keys else "Play an episode in Plezy to add its show.")
        return rows, playing, len(keys), note

    def save_preset(self, key, row):
        self.store.set_show_preset(key, None if row is None else self.editor.document["presets"][row])
        if self.editor.playing_show and self.editor.playing_show[0] == key:
            self.editor.cancel_choice()
            self.editor.preset_context = None


def subtitle_details(editor, context):
    scope, source, saved = context
    global_mode = scope == "Global"
    if scope:
        if global_mode:
            message = "Global settings for all videos"
        elif scope == "This show":
            message = source[1] + " · This show"
        elif scope == "This video":
            title = f", {editor.video_title}" if editor.video_title else ""
            message = f"This video{title} · " + ("Saved" if saved else "Using player settings")
        else:
            message = "This playback only · " + ("Applied" if saved else "Using player settings")
        failures = [key for key in editor.live_status[1] if key.startswith("sub-")]
        if failures:
            message += " · Could not apply: " + ", ".join(failures)
    else:
        message = ("Play a video in Plezy." if editor.player.enabled(editor.store.disk["active"])
                   else "Enable live switching to adjust subtitles during playback.")
    summary = subtitle_description(saved) if saved else "Player settings"
    hint = {
        "Global": "Turn off Global Override to use individual video or show settings.",
        "This show": "These settings apply to every episode of this show.",
        "This video": "Companion will remember these settings for this video only.",
        "This playback": "Companion cannot identify this video. Changes last only for this playback.",
        None: "Leave Global Override off to adjust just the current video or show.",
    }[scope]
    if scope:
        hint += " Select a subtitle track in Plezy to see changes."
    return message, summary if scope else "", hint


def shader_rules(saved, enabled, fields):
    rules = {**saved, "enabled": enabled}
    for key, text in zip(CUTOFFS, fields):
        if text != str(rules[key]):
            rules[key] = float(text)
    if not valid_rules(rules):
        raise ValueError("Invalid bitrate limits.")
    return rules


def shader_ranges(rules):
    lower, upper, gigas = (str(rules[k]).removesuffix(".0") for k in CUTOFFS)
    return (f"Below {lower} Mbps", f"{lower} to {upper} Mbps",
            f"Over {upper} through {gigas} Mbps", f"Above {gigas} Mbps")


def shader_status(editor, enabled, live):
    if not enabled:
        return "Auto Shaders is off.", None
    if not live:
        return "Enable live switching and restart Plezy to connect.", None
    if not editor.playing_video:
        return "Waiting for playback.", None
    return editor.shader_readout
