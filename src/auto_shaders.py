# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""One file-local Plezy shader decision per playback, on the IPC worker."""
import math
from pathlib import Path
import sys


KEEP = "Keep Plezy setting"
BANDS = ("low", "middle", "high")
DEFAULTS = dict(enabled=False, lower=10, upper=20, low=KEEP, middle=KEEP, high=KEEP)
OPTION = "glsl-shaders"
LOCAL = "file-local-options/" + OPTION


def _presets():
    # Plezy 2.26.0: lib/models/shader_preset.dart and services/shader_asset_loader.dart.
    presets = {"Off": (), "NVScaler": ("nvscaler/NVScaler.glsl",)}
    for model in ("C4F16", "C4F32"):
        for label, suffix in (("", ""), (" Denoise", "_DN"), (" Denoise + Sharpen", "_DS")):
            presets[f"ArtCNN {model}{label}"] = (f"artcnn/ArtCNN_{model}{suffix}.glsl",)
    for quality, model in (("Fast", "M"), ("HQ", "VL")):
        clamp = "anime4k/Anime4K_Clamp_Highlights.glsl"
        restore = f"anime4k/Anime4K_Restore_CNN_{model}.glsl"
        upscale = f"anime4k/Anime4K_Upscale_CNN_x2_{model}.glsl"
        down = "anime4k/Anime4K_AutoDownscalePre_x2.glsl"
        for mode, chain in (
            ("A", (restore,)), ("B", (restore, upscale, down)), ("C", (upscale, down)),
            ("A+A", (restore, restore)), ("B+B", (restore, restore, upscale, down)),
            ("C+A", (upscale, restore, down)),
        ):
            presets[f"Anime4K {quality} {mode}"] = (clamp, *chain)
    return presets


PRESETS = _presets()
CHOICES = (KEEP, *PRESETS)


def positive(value):
    return type(value) in (int, float) and 0 < value < math.inf


def valid_rules(rules):
    return (isinstance(rules, dict) and type(rules.get("enabled")) is bool
            and positive(rules.get("lower")) and positive(rules.get("upper"))
            and rules["lower"] < rules["upper"] and all(rules.get(k) in CHOICES for k in BANDS))


def average_mbps(size, seconds):
    if positive(size) and positive(seconds):
        try:
            rate = size * 8 / seconds / 1_000_000
            if positive(rate):
                return rate
        except OverflowError:
            pass
    return None


def shader_paths(pid, choice):
    if not PRESETS[choice]:
        return []
    if sys.platform == "win32":
        from windows import process_image
        directory = process_image(pid).parent
        local = directory
    else:
        # Address Flatpak files in the player's mount namespace.
        process = Path("/proc") / str(pid)
        flatpak = process / "root/app/plezy"
        if (flatpak / "plezy").is_file():
            directory, local = Path("/app/plezy"), flatpak
        else:
            directory = local = (process / "exe").resolve(strict=True).parent
    assets = Path("data/flutter_assets/assets/shaders")
    paths = []
    for name in PRESETS[choice]:
        asset = local / assets / name
        if not asset.is_file() or not asset.stat().st_size:
            raise FileNotFoundError
        paths.append(str(directory / assets / name))
    return paths


def hdr(pipe):
    for field, markers in (("colormatrix", ("bt.2020",)), ("primaries", ("bt.2020",)),
                           ("gamma", ("pq", "hlg"))):
        value = pipe.command("get_property", "video-params/" + field)
        if isinstance(value, str) and any(marker in value for marker in markers):
            return True
    return False


class AutoShaders:
    def __init__(self):
        self.original = self.applied = None
        self.decided = False
        self.waiting_for_data = False
        self.status = "Waiting for playback."

    def restore(self, player):
        if self.applied is None:
            return
        pipe = player.pipe
        if (player.same_playback() and pipe.command("get_property", OPTION) == self.applied
                and player.same_playback() and not player.file_started):
            pipe.command("set_property", LOCAL, self.original)
        self.applied = None

    def update(self, player, rules):
        try:
            if not rules or not rules["enabled"]:
                self.restore(player)
            elif self.decided:
                if self.applied is not None and player.pipe.command("get_property", OPTION) != self.applied:
                    self.applied = None
                    self.status = "Shader changed in Plezy. Keeping that choice for this video."
            else:
                self.choose(player, rules)
        except ValueError:
            self.status = "Plezy could not read or change the shader. Check playback."

    def choose(self, player, rules):
        pipe = player.pipe
        current = pipe.command("get_property", OPTION)
        if not isinstance(current, list) or not all(isinstance(p, str) for p in current):
            self.status = "Waiting for Plezy’s shader list."
            return
        # Plezy can load its remembered preset after opening the next episode.
        # Wait for the chain to settle across polls before capturing it. Once
        # settled, even a change during a metadata delay belongs to the user.
        if not self.waiting_for_data and current != self.original:
            self.original = current
            self.status = "Waiting for Plezy to finish setting up shaders…"
            return
        if current != self.original:
            self.decided = True
            self.status = "Shader changed in Plezy. Keeping that choice for this video."
            return
        try:
            rate = average_mbps(pipe.command("get_property", "file-size"),
                                pipe.command("get_property", "duration"))
        except ValueError:
            rate = None
        if rate is None:
            self.waiting_for_data = True
            self.status = "Waiting for file size and duration. Plezy’s shader stays in use."
            return
        band = "low" if rate < rules["lower"] else "high" if rate > rules["upper"] else "middle"
        choice = rules[band]
        summary = f"{rate:.2f} Mbps  ·  {band.title()}  ·  {choice}"
        self.decided = True
        self.status = summary
        if choice == KEEP:
            return
        if choice == "NVScaler" and hdr(pipe):
            self.status = summary + " skipped for HDR."
            return
        try:
            paths = shader_paths(pipe.pid.value, choice)
        except OSError:
            self.status = summary + " unavailable. Check the Plezy installation."
            return
        paths.extend(p for p in current if Path(p).name == "ambient_lighting.glsl")
        if paths == current:
            return
        if (player.cancelled or not player.same_playback() or pipe.command("get_property", OPTION) != current
                or player.file_started):
            self.status = "Playback or shader changed. Left Plezy’s choice in place."
            return
        pipe.command("set_property", LOCAL, paths)
        self.applied = paths
        if pipe.command("get_property", OPTION) != paths:
            self.applied = None
            self.status = "Plezy changed the shader during setup. Check Remember Player Changes."
