# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read Plezy's settings and journal changes while it is open."""

import copy
import json
import os
import tempfile
from datetime import datetime, timezone

from auto_shaders import DEFAULTS as SHADER_DEFAULTS, expanded_rules
from settings_validation import (
    LAUNCH_FLAGS, InvalidSetting, checked_json, valid_video_key, validate_document, validate_local,
)
from theme_library import PaletteLibrary, SYSTEM, USER_THEMES


ACTIVE = "mpv_config_text"
PRESETS = "mpv_config_presets"
LEGACY = "mpv_config_entries"
FAVORITE_COUNT = 6
MIN_SWITCHER_OPACITY = 20
MAX_SWITCHER_OPACITY = 100


def legacy_text(entries):
    if not isinstance(entries, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("key"), str)
        or not isinstance(item.get("value", ""), str) or not isinstance(item.get("isEnabled", True), bool)
        for item in entries
    ):
        raise ValueError("Check the legacy configuration entries.")
    return "\n".join(
        ("" if item.get("isEnabled", True) else "#") + item["key"] + "=" + item.get("value", "")
        for item in entries if item["key"]
    )


def read_json(raw):
    return checked_json(raw.decode("utf-8-sig"))


def _list_field(value):
    # Plezy normally stores an encoded JSON list. Preserve native lists too.
    if value is None or value == "":
        return []
    values = checked_json(value) if isinstance(value, str) else value
    if not isinstance(values, list):
        raise ValueError("Expected a list of settings.")
    return values


def read_mpv(raw):
    try:
        prefs = read_json(raw)
        if not isinstance(prefs, dict):
            raise ValueError("Expected a settings object.")
        active = prefs.get(ACTIVE)
        if active is None:
            active = legacy_text(_list_field(prefs.get(LEGACY)))
        presets = _list_field(prefs.get(PRESETS))
        for preset in presets:
            if isinstance(preset, dict) and "text" not in preset and "entries" in preset:
                preset["text"] = legacy_text(preset["entries"])
        document = {"active": active, "presets": presets}
        validate_document(document)
        return document
    except ValueError as error:
        raise ValueError("Could not read Plezy’s shared_preferences.json. Close Plezy and retry. "
                         "If the problem continues, keep a copy and restore your last good preferences.") from error


def _read_optional(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def atomic_write(path, raw, *, before_replace=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        if before_replace is not None:
            before_replace()
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def new_preset(name, text):
    created = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {"name": name, "text": text, "createdAt": created}


def preset_reference(preset):
    return {"name": preset["name"], "createdAt": preset.get("createdAt")}


def preset_row(presets, reference):
    if reference:
        return next((i for i, preset in enumerate(presets)
                     if preset["name"] == reference["name"] and preset.get("createdAt") == reference.get("createdAt")),
                    None)
    return None


def switcher_references(switcher):
    for section in ("favorites", "comparison", "shows", "defaults"):
        yield from switcher.get(section, {}).values()


def _linked_reference(preset, switcher, pending):
    reference = preset_reference(preset)
    if not pending:
        return reference
    for saved in switcher_references(switcher):
        if preset_row([preset], saved) == 0 and "previous_name" in saved:
            reference["previous_name"] = saved["previous_name"]
            return reference
    # A favorite or show may be linked for the first time *after* a queued rename.
    # Only infer its old name if the creation time identifies exactly one original.
    created = reference["createdAt"]
    if created:
        originals = [p for p in pending["before"]["presets"] if p.get("createdAt") == created]
        if len(originals) == 1 and originals[0]["name"] != reference["name"]:
            reference["previous_name"] = originals[0]["name"]
    return reference


def option_line(line):
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    key, value = (part.strip() for part in line.split("=", 1))
    if len(value) >= 2 and value[0] in ('"', "'") and value[-1] == value[0]:
        value = value[1:-1]
    return (key, value) if key else None


def option_lines(text):
    """Mirror Plezy's key=value parser, including quoted values and last-wins."""
    options = {}
    for line in text.split("\n"):
        option = option_line(line)
        if option is not None:
            key, value = option
            options[key] = value
    return options


def update_options(text, updates):
    """Edit only the requested options. A missing value restores the default."""
    lines = text.split("\n") if text else []
    for key, value in updates.items():
        matches = [index for index, line in enumerate(lines)
                   if (option := option_line(line)) and option[0] == key]
        if value is None:
            for index in reversed(matches):
                del lines[index]
        elif matches:
            index = matches[-1]
            left = lines[index].split("=", 1)[0]
            lines[index] = f"{left}={value}"
        else:
            insert_at = len(lines) - 1 if lines and lines[-1] == "" else len(lines)
            lines.insert(insert_at, f"{key}={value}")
    return "\n".join(lines)


def text_key(text):
    # The Windows text widget can normalize newlines in imported presets.
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, preferences, journal, is_running):
        self.backup = journal.with_name("previous-mpv-settings.json")
        paths = (preferences, journal, self.backup, journal.with_name(USER_THEMES))
        if len({path.resolve() for path in paths}) != len(paths):
            raise ValueError("Plezy preferences, companion settings, themes and the MPV backup need separate files.")
        self.preferences = preferences
        self.journal = journal
        self.is_running = is_running
        self.reload()

    def reload(self):
        disk = read_mpv(self.preferences.read_bytes())
        raw = _read_optional(self.journal)
        try:
            local = read_json(raw) if raw is not None else {}
            validate_local(local)
        except ValueError as error:
            hint = str(error) if isinstance(error, InvalidSetting) else "Check the file format."
            raise ValueError(f"Could not read the companion’s changes.json. {hint} Keep a copy of this file, "
                             "then repair or restore it before reopening the companion. "
                             "See Troubleshooting in the user guide.") from error
        if hasattr(self, "_journal_raw") and self._journal_raw != raw:
            raise OSError("Companion settings changed outside this window. Keep a copy of any edits and reopen.")
        self.disk, self.local, self._journal_raw = disk, local, raw

    def save_window(self, bounds):
        if not isinstance(bounds, list) or len(bounds) != 4 or any(type(n) is not int for n in bounds):
            raise OSError("Could not save the window position.")
        self._save_local({**self.local, "window": bounds})

    @property
    def scope_width(self):
        return self.local.get("scope_width")

    def save_scope_width(self, width):
        local = self.local.copy()
        if width is None:
            if "scope_width" not in local:
                return
            del local["scope_width"]
        else:
            local["scope_width"] = width
        self._save_local(local)

    @property
    def auto_shaders(self):
        return expanded_rules(self.local.get("auto_shaders", SHADER_DEFAULTS))

    def stop_remembering_shaders(self):
        """Explicit button action only. Never queue edits to Plezy's cached preferences."""
        if self.is_running():
            raise Conflict("Close Plezy completely and try again, or change Shader Preset in Plezy.")
        raw = self.preferences.read_bytes()
        prefs = read_json(raw)
        key = "shader_preset_scope"
        # Plezy 2.26 PlayerSettingScopePref stores the enum name. An absent
        # value means global on migrated profiles. Legacy stores use a prefix.
        if (not isinstance(prefs, dict) or self.preferences.is_symlink()
                or "flutter." + key in prefs
                or (key not in prefs and prefs.get("plezy_legacy_prefs_migrated_v1") is not True)
                or prefs.get(key, "global") not in ("global", "title", "library", "off")):
            raise Conflict("Unrecognized Plezy settings. Change Shader Preset in Plezy instead.")
        if prefs.get(key) == "off":
            return False
        updated = {**prefs, key: "off"}
        proposed = json_bytes(updated)
        if read_json(proposed) != updated or read_mpv(proposed) != read_mpv(raw):
            raise Conflict("Could not verify the new preferences. Change Shader Preset in Plezy instead.")

        def check_source():
            if self.preferences.read_bytes() != raw or self.is_running():
                raise Conflict("Plezy reopened or its settings changed. Close Plezy and try again.")

        atomic_write(self.preferences, proposed, before_replace=check_source)
        if self.preferences.read_bytes() != proposed:
            raise Conflict("Could not verify the saved choice. Check Shader Preset in Plezy.")
        return True

    def save_auto_shaders(self, rules):
        self._save_local({**self.local, "auto_shaders": {**self.auto_shaders, **rules}})

    @property
    def organizer(self):
        options = self.local.get("screenshot_organizer", {})
        if "source" in options or "nested" in options:
            # Copy-only profiles keep their destination. Moving requires its own opt-in.
            options = {k: v for k, v in options.items() if k not in ("source", "nested")}
            options["enabled"] = False
        return options

    def save_organizer(self, *, enabled=None, destination=None):
        options = self.organizer.copy()
        if enabled is not None:
            options["enabled"] = enabled
        if destination is not None:
            options["destination"] = destination
        if options != self.local.get("screenshot_organizer"):
            self._save_local({**self.local, "screenshot_organizer": options})

    @property
    def palette(self):
        if not hasattr(self, "_palette"):
            self._palette = PaletteLibrary(self.journal)
        return self._palette

    @property
    def appearance_choice(self):
        # Only built-in modes carry over from the old journal. A legacy ID could
        # itself begin with "theme:" or match a newly bundled theme.
        value = self.local.get("appearance_theme")
        if value in ("manual-light", "manual-dark"):
            return value
        if self.local.get("palette_version") == 1 and isinstance(value, str) and value.startswith("theme:"):
            return value
        return SYSTEM

    def set_theme(self, choice):
        local = self.local.copy()
        if "palette_version" not in local and "appearance_theme" in local:
            local.setdefault("legacy_appearance_theme", local["appearance_theme"])
        self._save_local({**local, "appearance_theme": choice, "palette_version": 1})

    @property
    def pending(self):
        return self.local.get("pending")

    @property
    def current(self):
        return copy.deepcopy(self.pending["after"] if self.pending else self.disk)

    @property
    def selected_name(self):
        active = self.pending["after"]["active"] if self.pending else self.disk["active"]
        if "active_text" in self.local and self.local["active_text"] != active:
            return None
        return self.local.get("active_name")

    @property
    def shortcuts_enabled(self):
        return self.local.get("switcher", {}).get("shortcuts", False)

    @property
    def comparison_key(self):
        return self.local.get("switcher", {}).get("comparison_key", "Off")

    @property
    def compact_mode(self):
        return self.local.get("switcher", {}).get("compact_mode") is True

    @property
    def switcher_opacity(self):
        value = self.local.get("switcher", {}).get("opacity", MAX_SWITCHER_OPACITY)
        if type(value) is not int:
            return MAX_SWITCHER_OPACITY
        return max(MIN_SWITCHER_OPACITY, min(value, MAX_SWITCHER_OPACITY))

    @property
    def launch_options(self):
        options = self.local.get("launch_options", {})
        flags = {flag: options[flag] for flag in LAUNCH_FLAGS if flag in options}
        # Earlier move profiles used the last watching state to opt in to automatic starts.
        if self.organizer.get("enabled"):
            flags.setdefault("start_screenshot_watching", True)
        return flags

    @property
    def subtitles(self):
        return self.local.get("subtitles", {})

    @property
    def video_subtitles(self):
        return self.local.get("video_subtitles", {})

    @property
    def global_subtitles(self):
        return self.local.get("global_subtitles", {})

    @property
    def preset_override(self):
        return self.local.get("switcher", {}).get("preset_override", False)

    def configure_global_subtitles(self, enabled, settings):
        if isinstance(settings, dict):
            settings = {**(self.global_subtitles.get("settings") or {}), **settings}
        override = {**self.global_subtitles, "enabled": enabled, "settings": settings}
        self._save_local({**self.local, "global_subtitles": override})

    def save_subtitles(self, show, settings):
        self._save_subtitles("subtitles", show, settings)

    def save_video_subtitles(self, key, settings):
        if not valid_video_key(key):
            raise OSError("Invalid video identifier.")
        self._save_subtitles("video_subtitles", key, settings)

    def _save_subtitles(self, section, key, settings):
        entries = self.local.get(section, {}).copy()
        if settings is None:
            entries.pop(key, None)
        else:
            entries[key] = {**entries.get(key, {}), **settings} if isinstance(settings, dict) else settings
        self._save_local({**self.local, section: entries})

    def configure_launch(self, option, enabled):
        if option not in LAUNCH_FLAGS:
            raise OSError("Unknown startup option.")
        # Keep unknown fields from other versions without activating them.
        options = {**self.local.get("launch_options", {}), option: enabled}
        self._save_local({**self.local, "launch_options": options})

    def favorite_rows(self, presets):
        """Resolve favorite slots to saved presets."""
        favorites = self.local.get("switcher", {}).get("favorites", {})
        rows = {}
        for slot in range(1, FAVORITE_COUNT + 1):
            row = preset_row(presets, favorites.get(str(slot)))
            if row is not None and row not in rows.values():
                rows[slot] = row
        return rows

    def comparison_rows(self, presets):
        choices = self.local.get("switcher", {}).get("comparison", {})
        return {side: row for side in ("A", "B") if (row := preset_row(presets, choices.get(side))) is not None}

    def default_row(self, presets):
        reference = self.local.get("switcher", {}).get("defaults", {}).get("preset")
        return preset_row(presets, reference)

    def set_default_preset(self, preset):
        self._set_switcher_preset("defaults", "preset", preset)

    def remember_titles(self, titles):
        known = self.local.get("show_titles", {})
        if any(known.get(key) != name for key, name in titles.items()):
            self._save_local({**self.local, "show_titles": {**known, **titles}})

    def set_show_preset(self, key, preset):
        self._set_switcher_preset("shows", key, preset)

    def show_row(self, show_key, presets):
        reference = self.local.get("switcher", {}).get("shows", {}).get(show_key)
        return preset_row(presets, reference)

    def configure_switcher(self, **updates):
        switcher = {**self.local.get("switcher", {}), **updates}
        self._save_local({**self.local, "switcher": switcher})

    def set_favorite(self, slot, preset):
        self._set_switcher_preset("favorites", str(slot), preset)

    def set_comparison_preset(self, side, preset):
        self._set_switcher_preset("comparison", side, preset)

    def _set_switcher_preset(self, section, key, preset):
        references = dict(self.local.get("switcher", {}).get(section, {}))
        if preset is None:
            references.pop(key, None)
        else:
            references[key] = _linked_reference(preset, self.local.get("switcher", {}), self.pending)
        self.configure_switcher(**{section: references})

    def check_journal(self):
        if _read_optional(self.journal) != self._journal_raw:
            raise OSError("The companion’s changes.json was changed outside this window. "
                          "Copy any unsaved edits and reopen the companion before trying again.")

    def _save_local(self, local):
        try:
            validate_local(local)
            raw = json_bytes(local)
        except (TypeError, ValueError, RecursionError) as error:
            raise OSError("Could not save invalid settings. Your previous settings are unchanged.") from error
        atomic_write(self.journal, raw, before_replace=self.check_journal)
        self.local, self._journal_raw = local, raw

    def stage(self, before, after, active_name, renamed_row=None, show_choice=None):
        if before != self.current:
            raise Conflict("The preset library changed. Reload it and try again.")
        validate_document(after)
        base = self.pending["before"] if self.pending else self.disk
        local = {**self.local, "active_name": active_name, "active_text": after["active"]}
        local.pop("pending", None)
        if after != base:
            local["pending"] = {"before": base, "after": copy.deepcopy(after)}
        if renamed_row is not None and "switcher" in local:
            switcher = copy.deepcopy(local["switcher"])
            for reference in switcher_references(switcher):
                if preset_row(before["presets"], reference) == renamed_row:
                    reference.setdefault("previous_name", reference["name"])
                    reference["name"] = after["presets"][renamed_row]["name"]
                    if reference["name"] == reference["previous_name"]:
                        del reference["previous_name"]
            local["switcher"] = switcher
        if show_choice:
            show_key, row = show_choice
            switcher = dict(local.get("switcher", {}))
            reference = _linked_reference(after["presets"][row], switcher, local.get("pending"))
            switcher["shows"] = {**switcher.get("shows", {}), show_key: reference}
            local["switcher"] = switcher
        self._save_local(local)

    def discard(self):
        # Do not remove a recoverable queue if the replacement cannot be read.
        disk = read_mpv(self.preferences.read_bytes())
        local = copy.deepcopy({key: value for key, value in self.local.items()
                               if key not in ("pending", "active_name", "active_text")})
        for reference in switcher_references(local.get("switcher", {})):
            reference["name"] = reference.pop("previous_name", reference["name"])
        self._save_local(local)
        self.disk = disk

    def _write_preferences(self, raw, disk, updates):
        prefs = read_json(raw)
        # The recovery file deliberately excludes unrelated Plezy settings.
        backup = json_bytes({key: prefs[key] for key in (ACTIVE, PRESETS, LEGACY) if key in prefs})
        if "active" in updates:
            prefs[ACTIVE] = updates["active"]
        if "presets" in updates:
            presets = updates["presets"]
            prefs[PRESETS] = presets if isinstance(prefs.get(PRESETS), list) else json_bytes(presets).decode("utf-8")
        proposed = json_bytes(prefs)
        if read_mpv(proposed) != {**disk, **updates}:
            raise Conflict("Plezy’s new settings could not be verified. Queued changes were kept.")
        if _read_optional(self.backup) != backup:
            atomic_write(self.backup, backup)
            if self.backup.read_bytes() != backup:
                raise Conflict("Could not verify the MPV backup. Queued changes were kept.")
        if self.is_running():
            return None

        def check_source():
            self.check_journal()
            if self.is_running() or self.preferences.read_bytes() != raw:
                raise Conflict("Plezy reopened or changed its preferences. Queued changes were kept.")

        atomic_write(self.preferences, proposed, before_replace=check_source)
        verified = read_mpv(self.preferences.read_bytes())
        if any(verified[key] != value for key, value in updates.items()):
            raise Conflict("The saved settings could not be verified. Queued changes were kept.")
        return verified

    def flush(self):
        if not self.pending or self.is_running():
            return False
        self.check_journal()
        raw = self.preferences.read_bytes()
        disk = read_mpv(raw)
        before, after = self.pending["before"], self.pending["after"]
        updates = {}
        for key in ("active", "presets"):
            if before[key] == after[key] or disk[key] == after[key]:
                continue
            if disk[key] != before[key]:
                raise Conflict("Plezy changed the same MPV settings. Queued changes were kept.")
            updates[key] = after[key]
        if updates:
            disk = self._write_preferences(raw, disk, updates)
            if disk is None:
                return False
        name = self.selected_name if disk["active"] == after["active"] else None
        local = copy.deepcopy(self.local)
        local.update(active_name=name, active_text=disk["active"])
        del local["pending"]
        for reference in switcher_references(local.get("switcher", {})):
            reference.pop("previous_name", None)
        switcher = local.get("switcher", {})
        if "shows" in switcher and "presets" in updates:
            switcher["shows"] = {key: ref for key, ref in switcher["shows"].items()
                                 if preset_row(before["presets"], ref) is None
                                 or preset_row(disk["presets"], ref) is not None}
        self._save_local(local)
        self.disk = disk
        return True
