# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Supplement the pinned hooks with Linux Plezy and per-profile journal checks."""
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import git_privacy as guard


# This public commit introduced the GTK reader. Its immutable source lets us
# distinguish channel names from local labels without trusting the checkout.
GTK_INTRODUCTION = "0012a4351fdf0c8c4b2186d9fe874f32f86a6389"


class ReviewedGtkLabels:
    """Filter only the three attribute spans in the original GTK conversion."""

    def __init__(self, pattern):
        self.pattern = pattern
        source = guard.git("cat-file", "blob", GTK_INTRODUCTION + ":App/linux_appearance.py")
        self.source = guard.normalize(source.decode("utf-8"))
        self.channels = {m.span(1) for m in re.finditer(r"\bvalue\.(\w+)", self.source)}
        if len(self.channels) != 3:
            raise ValueError("Unexpected GTK reader.")

    def search(self, content):
        if content != self.source:
            return self.pattern.search(content)
        return next((m for m in self.pattern.finditer(content) if m.span() not in self.channels), None)


def values():
    pattern, texts, destinations = guard.private_values()
    patterns = [pattern.pattern]
    config, data = guard.profile_locations()[0]
    companion = config / "Plezy MPV Preset Editor"
    player = "com.edde746.plezy"
    roots = [data, Path.home() / ".var/app" / player / "data"]
    profiles = [folder / name for folder in roots for name in (player, "plezy")]
    if override := os.environ.get("JAM_PLEZY_PREFERENCES"):
        profiles.append(Path(override).parent)
    pairs = [(profile, companion) for profile in profiles]
    if companion.exists():
        pairs.extend((profiles[0], child) for child in companion.iterdir() if child.is_dir())
    for profile, local in pairs:
        extra, protected, hosts = guard.profile_values(profile, local)
        destinations.extend(hosts)
        patterns.append(extra.pattern)
        texts.update(protected)
    return re.compile("|".join(patterns), re.MULTILINE), texts, destinations


def main(args):
    private = values()
    if args == ["--staged"]:
        guard.check_changes(private)
    elif len(args) == 2 and all(re.fullmatch("[a-f0-9]{40}", ref) for ref in args):
        base, tip = args
        for commit in guard.git("rev-list", base + ".." + tip).decode().splitlines():
            guard.check_text(guard.git("cat-file", "commit", commit).decode(), private)
            checks = private
            if commit == GTK_INTRODUCTION:
                # Keep the full settings check and all other guard checks intact.
                checks = ReviewedGtkLabels(private[0]), private[1], private[2]
            guard.check_changes(checks, commit)
    else:
        raise SystemExit("Use --staged or the reviewed BASE TIP commit IDs.")
    print("Linux profile check passed.")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception:
        raise SystemExit("Could not check Linux profiles. Review local files and Git state privately.") from None
