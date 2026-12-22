# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Validate the fields used by the editor without rewriting unknown settings."""

import json
import math
from pathlib import Path
import re

from auto_shaders import valid_rules


LAUNCH_FLAGS = ("auto_launch", "open_switcher", "minimize_editor", "start_screenshot_watching")


class InvalidSetting(ValueError):
    """A safe, field-only hint that contains no profile values."""


def _require(condition, section):
    if not condition:
        raise InvalidSetting(f"Check {section}.")


def _unique_fields(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs), "for duplicate settings")
    return fields


def _finite(value):
    number = float(value)
    _require(math.isfinite(number), "numeric settings")
    return number


def checked_json(text):
    # Otherwise a later save could silently drop an earlier field with the same name.
    try:
        return json.loads(text, object_pairs_hook=_unique_fields, parse_constant=_finite, parse_float=_finite)
    except (RecursionError, TypeError) as error:
        raise ValueError("Check the settings format.") from error


def valid_text(value):
    if not isinstance(value, str) or "\0" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def validate_document(document):
    _require(isinstance(document, dict) and valid_text(document.get("active")), "the active configuration")
    _require(isinstance(document.get("presets"), list), "the preset list")
    for preset in document["presets"]:
        _require(isinstance(preset, dict) and valid_text(preset.get("name")) and valid_text(preset.get("text")),
                 "the preset names and configuration text")


def _subtitle(settings):
    return (isinstance(settings, dict) and settings.get("position") in ("bottom", "center", "top")
            and type(settings.get("size")) is int and 50 <= settings["size"] <= 250)


def valid_video_key(key):
    return isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key) is not None


def _section(parent, name, *flags):
    section = parent.get(name, {})
    _require(isinstance(section, dict), name)
    for flag in flags:
        _require(isinstance(section.get(flag, False), bool), flag)
    return section


def validate_local(local):
    """Reject unsafe input before it can trigger startup actions or replace a file."""
    _require(isinstance(local, dict), "the settings format")
    if "auto_shaders" in local:
        _require(valid_rules(local["auto_shaders"]), "the Auto Shaders cutoffs and presets")
    if "scope_width" in local:
        width = local["scope_width"]
        _require(type(width) is int and 1 <= width <= 32767, "the Scope panel width")
    if local.get("pending") is not None:
        pending = _section(local, "pending")
        validate_document(pending.get("before"))
        validate_document(pending.get("after"))
    _section(local, "launch_options", *LAUNCH_FLAGS)
    organizer = _section(local, "screenshot_organizer", "enabled")
    if "destination" in organizer or organizer.get("enabled"):
        folder = organizer.get("destination")
        _require(valid_text(folder) and Path(folder).is_absolute(), "the screenshot destination")
    switcher = _section(local, "switcher", "shortcuts", "preset_override", "compact_mode")
    for name in ("defaults", "favorites", "shows", "comparison"):
        for key, ref in _section(switcher, name).items():
            _require(valid_text(key) and key and isinstance(ref, dict) and valid_text(ref.get("name"))
                     and valid_text(ref.get("previous_name", "")), name)
    for key, title in _section(local, "show_titles").items():
        _require(valid_text(key) and key and valid_text(title), "show titles")
    for key, settings in _section(local, "subtitles").items():
        _require(valid_text(key) and key and _subtitle(settings), "subtitle settings")
    for key, settings in _section(local, "video_subtitles").items():
        # A video entry must never include a playback URL, title or file path.
        _require(valid_video_key(key) and _subtitle(settings) and settings.keys() == {"position", "size"},
                 "video subtitle settings")
    override = _section(local, "global_subtitles", "enabled")
    if override.get("enabled") or override.get("settings") is not None:
        _require(_subtitle(override.get("settings")), "the global subtitle override")
