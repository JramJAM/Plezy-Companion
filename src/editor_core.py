# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Configuration and queue operations shared by the desktop front ends."""
import copy
import re

from presets import new_preset, preset_reference, preset_row, text_key


DEBAND_FIELDS = {
    "deband-iterations": ("Iterations", 0, 16),
    "deband-threshold": ("Threshold", 0, 4096),
    "deband-range": ("Range", 1, 64),
    "deband-grain": ("Grain", 0, 4096),
}
DEBAND_HINT = "Blank fields use MPV defaults."
WHOLE_NUMBER = r"[+-]?[0-9]+"
DECIMAL_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"


def deband_updates(edits):
    updates = {}
    for key, draft in edits.items():
        label, low, high = DEBAND_FIELDS[key]
        value = draft.strip()
        whole = key == "deband-iterations"
        pattern = WHOLE_NUMBER if whole else DECIMAL_NUMBER
        if value and (not re.fullmatch(pattern, value) or not low <= float(value) <= high):
            kind = "a whole number" if whole else "a number"
            raise ValueError(f"{label} needs {kind} from {low} to {high}.")
        updates[key] = value or None
    return updates


class EditorCore:
    def active_index(self):
        name = self.store.selected_name
        if name == "":
            return "current"
        current = text_key(self.player.strip(self.document["active"]))
        matches = [index for index, preset in enumerate(self.document["presets"])
                   if text_key(preset["text"]) == current]
        for index in matches:
            if self.document["presets"][index]["name"] == name:
                return index
        return next(iter(matches), "current")

    def cancel_choice(self):
        self.pending_show_choice = None
        if pending := self.checks.pop("preset", None):
            task, job = pending
            task.cancel()
            self.cancel_check(job)

    def commit(self, after, name, renamed_row=None, remember_row=None):
        self.store.stage(self.document, after, name, renamed_row)
        if remember_row is not None:
            self.cancel_choice()
            self.live_query = None
            if not self.store.preset_override and self.pids and self.player.enabled(after["active"]):
                reference = preset_reference(after["presets"][remember_row])
                observed, show = self.playing_locator, self.playing_show

                def remember(locator):
                    if not locator or self.store.preset_override:
                        return
                    if observed and observed != locator:
                        self.error = "Playback changed. Select the preset again to remember it for this show."
                        return
                    row = preset_row(self.document["presets"], reference)
                    if row is not None and show and locator == observed:
                        self.store.set_show_preset(show[0], self.document["presets"][row])
                    else:
                        # Let the background playback poll resolve the series from the cache.
                        self.pending_show_choice = locator, reference
                    self.live_query = None

                self.check_playback("preset", self.player.current_locator, remember)
        self.document = self.store.current
        self.error = ""
        self.flush()

    def select_preset(self, document, row):
        preset = document["presets"][row]
        document["active"] = self.player.decorate(preset["text"], self.player.enabled(document["active"]))
        return preset["name"]

    def flush(self):
        if self.pids or not self.store.pending:
            return False
        try:
            if self.store.flush():
                self.error = ""
                return True
        except (OSError, ValueError) as error:
            self.error = str(error)
        return False

    def save_draft(self, draft_name, text, activate):
        after = copy.deepcopy(self.document)
        name = self.store.selected_name
        row = self.row
        renamed_row = None
        if row != "current":
            label = draft_name.strip()
            if not label:
                raise ValueError("Enter a name for the preset.")
            if any(p["name"] == label for i, p in enumerate(after["presets"]) if i != row):
                raise ValueError("A preset with that name already exists.")
            if row == "new":
                row = len(after["presets"])
                after["presets"].append(new_preset(label, text))
            else:
                if after["presets"][row]["name"] != label:
                    renamed_row = row
                after["presets"][row].update(name=label, text=text)
            if activate or self.row == self.active_index():
                name = self.select_preset(after, row)
        else:
            if text_key(text) != text_key(self.player.strip(after["active"])):
                name = ""
            after["active"] = self.player.decorate(text, self.player.enabled(after["active"]))
        self.commit(after, name, renamed_row, remember_row=row if activate and isinstance(row, int) else None)
        return row
