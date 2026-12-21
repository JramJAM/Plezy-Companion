# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read individual themes and collections and resolve their colors for the editor."""
from dataclasses import dataclass
from pathlib import Path
import re

from settings_validation import checked_json, valid_text

SYSTEM = "system-default"
RESERVED = {SYSTEM, "manual-light", "manual-dark"}
MAX_BYTES = 16 * 1024 * 1024

# Keep the widget vocabulary independent of the collection's schema.
TOKENS = dict(
    bg="appBackground", sidebar="navigationBackground", sidebar_text="navigationText",
    sidebar_focus="navigationFocus", panel="surface", alternate_row="alternateSurface",
    elevated="elevatedSurface", input="inputBackground", input_text="inputText",
    input_border="inputBorder", placeholder="placeholder", text="primaryText",
    muted="secondaryText", disabled="disabledText", border="decorativeBorder",
    strong="controlBorder", selected_border="selectedBorder", focus="focusIndicator",
    button="primaryAction", button_text="onPrimaryAction", hover="primaryHover",
    hover_text="onPrimaryHover", pressed="primaryPressed", pressed_text="onPrimaryPressed",
    secondary_button="secondaryAction", secondary_button_text="onSecondaryAction",
    select="selectedBackground", selected="selectedForeground", accent="linkText",
    link_hover="linkHover", overlay="modalScrim", detail="graphicAccent",
    success_bg="successBackground", success="successForeground",
    warn_bg="warningBackground", warn="warningForeground",
    error_bg="errorBackground", error="errorForeground",
    information_bg="informationBackground", information="informationForeground",
)


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    dark: bool
    swatches: tuple[str, ...]
    roles: dict[str, str]
    scrim_opacity: float
    description: str


def parse_theme(item):
    key, name = item["id"], item["name"]
    mode = item["appearance"]
    swatches = item["swatches"]
    opacity = item["treatments"]["scrimOpacity"]
    description = item.get("description", "")
    if (item["schemaVersion"] != 2 or mode not in ("light", "dark")
            or not isinstance(key, str) or not key or key.strip() != key or not key.isprintable()
            or key.casefold() in RESERVED or len(key) > 256
            or not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 160
            or not valid_text(description) or len(description) > 1024
            or not isinstance(swatches, dict) or not 1 <= len(swatches) <= 64
            or not all(re.fullmatch(r"#[0-9a-fA-F]{6}", value) for value in swatches.values())
            or type(opacity) not in (int, float) or not 0 <= opacity <= 1):
        raise ValueError("Invalid theme metadata or swatches")
    roles = {role: swatches[item["roles"][role]] for role in TOKENS.values()}
    return Theme(key, name, mode == "dark", tuple(swatches.values()), roles, opacity, description)


def load_themes(items, *, strict=False):
    """Keep usable saved entries available, but reject an invalid import as a whole."""
    if not isinstance(items, list):
        if strict:
            raise ValueError("Expected a list of color themes.")
        return {}
    themes = {}
    seen = set()
    for index, item in enumerate(items, 1):
        try:
            theme = parse_theme(item)
        except (ValueError, TypeError, KeyError) as error:
            if strict:
                raise ValueError(f"Check the ID, name, colors and roles of theme {index}. "
                                 "Choose a version 2 theme or collection.") from error
            continue
        key = theme.id.casefold()
        if key in seen:
            if strict:
                raise ValueError(f"Theme {index} has a duplicate ID. Choose each theme only once.")
            continue
        seen.add(key)
        themes[theme.id] = theme
    return themes


def read_import(paths):
    """Copy only display data. Never link to or modify the original files."""
    items = []
    remaining = MAX_BYTES
    for path in paths:
        with Path(path).open("rb") as source:
            raw = source.read(remaining + 1)
        remaining -= len(raw)
        if remaining < 0:
            raise ValueError("Choose up to 16 MiB of theme files at a time.")
        try:
            data = checked_json(raw.decode("utf-8-sig"))
        except ValueError as error:
            raise ValueError("Choose valid UTF-8 JSON without duplicate fields.") from error
        if not isinstance(data, dict) or data.get("schemaVersion") != 2:
            raise ValueError("Choose a version 2 JSON theme or collection.")
        batch = data.get("themes", [data])
        if not isinstance(batch, list) or not batch:
            raise ValueError("The collection needs at least one theme.")
        items.extend(batch)
    load_themes(items, strict=True)
    return [{**{key: item[key] for key in ("schemaVersion", "id", "name", "appearance", "swatches")},
             "roles": {role: item["roles"][role] for role in TOKENS.values()},
             "description": item.get("description", ""),
             "treatments": {"scrimOpacity": item["treatments"]["scrimOpacity"]}}
            for item in items]
