# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read individual themes and collections and resolve their colors for the editor."""
from dataclasses import dataclass
from decimal import Decimal
import errno
import json
import os
from pathlib import Path
import re
import tempfile


SYSTEM = "system-default"
SOURCE = "https://github.com/JramJAM"
ROOT = Path(__file__).resolve().parent
BUNDLE = (ROOT.parent if ROOT.name == "src" else ROOT) / "assets" / "JAM Themes.json"
USER_THEMES = "User Themes.json"
SWATCHES = ("s1", "s2", "s3", "s4", "s5")
LEGACY = ("hover", "pressed", "selected", "focus", "disabled")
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
    paired_id: str | None = None

    @property
    def mode(self):
        return "Dark" if self.dark else "Light"


def partner(themes, theme):
    if theme and theme.paired_id:
        other = themes.get(theme.paired_id) or next(
            (t for t in themes.values() if t.id.casefold() == theme.paired_id.casefold()), None)
        if (other and other.dark != theme.dark and other.paired_id
                and other.paired_id.casefold() == theme.id.casefold()):
            return other
    return None


def _check(condition, message="Check the theme ID, name, appearance, swatches and roles."):
    if not condition:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and value.strip()


def _schema(obj):
    _check(isinstance(obj, dict))
    version = obj.get("schemaVersion", 2)
    _check(type(version) is int and version == 2, "Only schema version 2 is supported when specified.")


def parse_theme(item):
    _schema(item)
    key, name = item.get("id"), item.get("name")
    mode, swatches, roles = item.get("appearance"), item.get("swatches"), item.get("roles")
    _check(_text(key) and key == key.strip() and _text(name) and mode in ("light", "dark"))
    if "pairedThemeId" in item:
        other = item["pairedThemeId"]
        _check(_text(other) and other == other.strip())
    description = item.get("description", "")
    order = item.get("sourceOrder", 1)
    _check(isinstance(description, str) and type(order) is int and 0 < order <= 2147483647)
    _check(isinstance(swatches, dict) and isinstance(roles, dict))
    for color in SWATCHES:
        _check(isinstance(swatches.get(color), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", swatches[color]))
    _check(all(roles.get(role) in SWATCHES for role in TOKENS.values()))
    treatments = item.get("treatments", {})
    _check(isinstance(treatments, dict) and all(_text(treatments[k]) for k in LEGACY if k in treatments))
    opacity = .48
    for obj in (treatments, item):
        if "scrimOpacity" in obj:
            opacity = obj["scrimOpacity"]
            _check(type(opacity) in (int, float, Decimal) and 0 <= opacity <= 1,
                   "Dialog dimming must be a number from 0 to 1.")
    return Theme(key, name, mode == "dark", tuple(swatches[k] for k in SWATCHES),
                 {role: swatches[roles[role]] for role in TOKENS.values()},
                 float(opacity), description, item.get("pairedThemeId"))


def load_themes(items, *, strict=False):
    themes, seen = {}, set()
    if not isinstance(items, list):
        _check(not strict, "Expected a themes array.")
        return themes
    for item in items:
        try:
            theme = parse_theme(item)
            key = theme.id.casefold()
            _check(key not in seen, "Each theme needs a unique ID.")
        except ValueError:
            if strict:
                raise
            continue
        seen.add(key)
        themes[theme.id] = theme
    return themes


def _normalize(item):
    result = {k: v for k, v in item.items() if k not in ("schemaVersion", "collectionVersion", "sourceOrder")}
    if result.get("description") == "":
        del result["description"]
    if "treatments" in result:
        legacy = result.pop("treatments")
        if "scrimOpacity" in legacy:
            result.setdefault("scrimOpacity", legacy["scrimOpacity"])
        extras = {k: v for k, v in legacy.items() if k not in LEGACY and k != "scrimOpacity"}
        if extras:
            result["treatments"] = extras
    if result.get("scrimOpacity") in (.48, Decimal("0.48")):
        del result["scrimOpacity"]
    return result


def _unique(pairs):
    result = dict(pairs)
    _check(len(result) == len(pairs), "Choose a JSON file without duplicate properties.")
    return result


def _check_tree(value, depth=0):
    if isinstance(value, (list, dict)):
        _check(depth < 64, "Too many nested JSON objects.")
        if isinstance(value, dict):
            for key in value:
                key.encode()
            value = value.values()
        for child in value:
            _check_tree(child, depth + 1)
    elif isinstance(value, str):
        value.encode()


def _read(path):
    _check(not path.is_symlink(), "Choose the original file instead of a symbolic link.")
    with path.open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    _check(len(raw) <= MAX_BYTES, "Choose a JSON file no larger than 16 MiB.")
    return raw


def decode(raw, *, single=False):
    try:
        doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_float=Decimal,
                         parse_constant=lambda _: _check(False, "Invalid JSON number."))
        _check_tree(doc)
    except (RecursionError, UnicodeError, ArithmeticError, json.JSONDecodeError) as error:
        raise ValueError("Choose a valid UTF-8 JSON file.") from error
    if single and isinstance(doc, dict) and "themes" not in doc and "swatches" in doc:
        doc = {"themes": [doc]}
    _schema(doc)
    _check(_text(doc.get("collectionVersion", "2")), "Invalid collection version.")
    load_themes(doc.get("themes"), strict=True)
    for key in ("Source", "schemaVersion", "collectionVersion"):
        doc.pop(key, None)
    doc["themes"] = [_normalize(item) for item in doc["themes"]]
    return doc


def read_import(paths):
    return [item for path in paths for item in decode(_read(Path(path)), single=True)["themes"]]


def _json(value):
    # Preserve extension numbers and opacity exactly, even at the 0 and 1 boundaries.
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return "{" + ",".join(_json(k) + ": " + _json(v) for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(_json, value)) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def serialize(document):
    raw = _json({**document, "Source": SOURCE}).encode()
    _check(len(raw) <= MAX_BYTES, "This collection exceeds 16 MiB.")
    return raw


def _publish(files, expected=None):
    """Stage every output before publishing. Never overwrite an export or a changed profile."""
    staged = {}
    try:
        for target, raw in files.items():
            if target.is_symlink() or (expected is None and target.exists()):
                raise FileExistsError(f"{target.name} already exists. Choose a different name or folder.")
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
                staged[target] = Path(temporary.name)
                temporary.write(raw)
                temporary.flush()
                os.fsync(temporary.fileno())
        for target, temp in staged.items():
            if expected is not None:
                mode = target.stat().st_mode
                if not mode & 0o222:
                    raise PermissionError(f"{target.name} is read-only.")
                if os.name != "nt":
                    temp.chmod(mode & 0o777)
                if _read(target) != expected:
                    raise OSError(f"{target.name} changed. Close and reopen Color themes before editing.")
                os.replace(temp, target)
            elif os.name == "nt":
                os.rename(temp, target)
            else:
                os.link(temp, target)
    finally:
        for temp in staged.values():
            temp.unlink(missing_ok=True)


def _filename(stem):
    device = stem.partition(".")[0].rstrip()
    _check(stem.strip() and len(stem.encode()) <= 250 and not re.search(r'[\x00-\x1f<>:"/\\|?*]', stem)
           and not re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", device, re.I),
           "This theme needs a different filename. Export the variants individually.")
    return stem + ".json"


def export_name(theme, kind):
    if not theme:
        return "JAM Themes.json"
    suffix = " " + theme.mode if kind == "single" and theme.paired_id else ""
    try:
        return _filename(theme.name + suffix)
    except ValueError:
        return "theme.json"


class _Collection:
    """One independent, validated snapshot. A failed read never becomes a writable empty file."""

    def __init__(self, path):
        self.path = path
        self.original = None
        self.document = {"themes": []}
        self.error = None
        try:
            self.original = _read(path)
            self.document = decode(self.original)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            self.error = f"Cannot read {path.name}. Repair the file and reopen Color themes."

    def check_current(self):
        # A new personal override can change which file owns a visible ID.
        # Don't act on the old ownership even if the target itself is unchanged.
        if self.error:
            # A damaged sibling must not prevent edits to the healthy file.
            if not self.path.exists():
                raise OSError(f"{self.path.name} changed. Close and reopen Color themes before editing.")
            return
        try:
            raw = _read(self.path)
        except FileNotFoundError:
            raw = None
        if raw != self.original:
            raise OSError(f"{self.path.name} changed. Close and reopen Color themes before editing.")

    def save(self, items):
        if self.error:
            raise OSError(self.error)
        document = {**self.document, "themes": items}
        raw = serialize(document)
        try:
            if self.original is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            _publish({self.path: raw}, self.original)
        except (FileNotFoundError, FileExistsError) as error:
            raise OSError(f"{self.path.name} changed. Close and reopen Color themes before editing.") from error
        except OSError as error:
            if not isinstance(error, PermissionError) and error.errno != errno.EROFS:
                raise
            raise OSError(f"{self.path.name} or its folder is read-only. "
                          "Allow writing there and reopen Color themes.") from error
        self.document, self.original = document, raw


class PaletteLibrary:
    """Present two files as one list while keeping every edit in its owning file."""

    def __init__(self, journal):
        self.path = journal.with_name(USER_THEMES)
        self.reload()

    def reload(self):
        self.defaults = _Collection(BUNDLE)
        self.notice = None
        # Removing the installed file turns the catalog off. A present,
        # empty collection still enables personal themes.
        self.missing = self.defaults.original is None and not self.defaults.error
        if self.missing:
            self.personal = None
            self.themes, self.owners, self.records = {}, {}, []
            return
        self.personal = _Collection(self.path)
        self._merge()

    @property
    def warning(self):
        if self.missing:
            return ""
        return " ".join(filter(None, (self.defaults.error, self.personal.error, self.notice)))

    def _merge(self):
        records = {}
        self.owners = {}
        for collection in (self.defaults, self.personal):
            for item in collection.document["themes"]:
                key = item["id"].casefold()
                records[key] = item
                self.owners[key] = collection
        self.records = list(records.values())
        self.themes = load_themes(self.records, strict=True)

    def owner(self, theme_id):
        return self.owners[theme_id.casefold()]

    def add(self, paths):
        _check(not self.missing, "Restore JAM Themes.json and reopen Color themes before importing.")
        if self.personal.error:
            raise OSError(self.personal.error)
        incoming = read_import(paths)
        if not incoming:
            return "This collection has no themes."
        personal = self.personal.document["themes"]
        known = {item["id"].casefold() for item in personal}
        defaults = {item["id"].casefold(): item for item in self.defaults.document["themes"]}
        additions = []
        for item in incoming:
            key = item["id"].casefold()
            # A distinct personal version can override a default. Importing
            # an unchanged catalog must not copy it into the personal file.
            if key not in known and item != defaults.get(key):
                known.add(key)
                additions.append(item)
        count = len(additions)
        skipped = len(incoming) - count
        if not count:
            return f"Skipped {skipped}. All themes are already in your library."
        self.defaults.check_current()
        self.personal.save(personal + additions)
        self._merge()
        notice = "Added 1 theme." if count == 1 else f"Added {count} themes."
        if skipped:
            notice += f" Skipped {skipped} existing " + ("ID." if skipped == 1 else "IDs.")
        return notice

    def remove(self, theme_id):
        _check(theme_id in self.themes, "Choose a theme in your library.")
        collection = self.owner(theme_id)
        sibling = self.personal if collection is self.defaults else self.defaults
        sibling.check_current()
        items = collection.document["themes"]
        collection.save([item for item in items if item["id"] != theme_id])
        self._merge()

    def export(self, path, theme_id=None, kind="collection"):
        _check(not self.missing, "Restore JAM Themes.json and reopen Color themes before exporting.")
        target = Path(path)
        _check(kind in ("single", "collection", "pair", "split"), "Choose an export format.")
        doc = {**self.defaults.document, **self.personal.document, "themes": self.records}
        if kind == "collection":
            files = {target: serialize(doc)}
        else:
            theme = self.themes.get(theme_id)
            _check(theme, "Choose a theme to export.")
            other = partner(self.themes, theme)
            _check(kind == "single" or other, "Choose a linked light and dark theme.")
            records = {item["id"]: item for item in self.records}
            variants = [theme] if kind == "single" else sorted((theme, other), key=lambda t: t.dark)
            if kind == "single" or self.owner(theme.id) is self.owner(other.id):
                doc = self.owner(theme.id).document
            if kind == "split":
                shared = theme.name.casefold() == other.name.casefold()
                files = {}
                for variant in variants:
                    stem = variant.name + (" " + variant.mode if shared else "")
                    source = self.owner(variant.id).document
                    files[target / _filename(stem)] = serialize({**source, "themes": [records[variant.id]]})
            else:
                files = {target: serialize({**doc, "themes": [records[t.id] for t in variants]})}
        for file in files:
            _check(file.resolve() not in (self.path.resolve(), BUNDLE.resolve()),
                   "Choose a file outside the working and bundled collections.")
        _publish(files)
        return list(files)
