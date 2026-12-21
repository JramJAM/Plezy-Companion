# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Synthetic palettes for UI tests. These are never packaged with Companion."""
from theme_library import TOKENS


def samples(count=12):
    items = []
    surfaces = {"bg", "panel", "alternate_row", "input", "elevated", "sidebar", "button_text",
                "hover_text", "pressed_text", "selected", "secondary_button", "success_bg",
                "error_bg", "information_bg", "warn_bg"}
    for i in range(count):
        dark = i % 2 == 0
        light, shade = "#F5FAFF", "#102437"
        paper, ink = (shade, light) if dark else (light, shade)
        swatches = dict(s1=paper, s2=ink, s3="#90DCEC" if dark else "#135078",
                        s4="#C1DDFF" if dark else "#203B70", s5="#1B3444" if dark else "#E2F1FA")
        roles = {token: "s1" if role in surfaces else "s2" for role, token in TOKENS.items()}
        roles.update(primaryAction="s3", primaryHover="s4", alternateSurface="s5", linkText="s3")
        items.append(dict(schemaVersion=2, id=f"sample-{i}", name=f"Sample {i + 1}",
                          appearance="dark" if dark else "light", description="Preview colors for testing.",
                          swatches=swatches, roles=roles, treatments={"scrimOpacity": .45}))
    return items
