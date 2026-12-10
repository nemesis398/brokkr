"""The serif fixture: a second package for the shared builder, with nothing in common with the personal one.

A proportional serif (DejaVu Serif) for headings and body, its condensed cut as the display font of the title
layouts' script line, no code font (design.yaml's code font falls back to the body font) and no char_em. Two
flavors in made-up colors: paper (light) and ink (dark). design.yaml is the builder's default, made from the
roles. FONTS, DejaVu's truetype folder, is optional: without it fonts/ stays empty, which build and check allow.
"""
from pathlib import Path

from brokkr import builder

FONT, DISPLAY = "DejaVu Serif", "DejaVu Serif Condensed"
CAP_HEIGHT = 0.729  # DejaVu Serif's capitals are 1493 of its 2048 units high
FONT_FILES = ("DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf", "DejaVuSerif-Italic.ttf", "DejaVuSerif-BoldItalic.ttf",
              "DejaVuSerifCondensed-Italic.ttf")

# Made up for this fixture. Theme slots by place; the page roles; the extra token colors.
COLORS = {
    "paper": {"dark": False,
              "theme": {"bg1": "#f7f4ee", "tx1": "#26242c", "bg2": "#ebe6dc", "tx2": "#55525e", "accent1": "#8c2f39",
                        "accent2": "#2e5f8c", "accent3": "#3e7350", "accent4": "#a0621d", "accent5": "#67498a",
                        "accent6": "#3f7a80", "hlink": "#2e5f8c", "folHlink": "#8c2f39"},
              "secondary": "#3d3a45", "rule": "#a8a29a", "rule_soft": "#d6d0c4"},
    "ink": {"dark": True,
            "theme": {"bg1": "#1b2130", "tx1": "#eeeae2", "bg2": "#283044", "tx2": "#b6b2c2", "accent1": "#e3a857",
                      "accent2": "#8db6dc", "accent3": "#9cc79e", "accent4": "#e48e78", "accent5": "#c4a7e2",
                      "accent6": "#7cc5c0", "hlink": "#8db6dc", "folHlink": "#e3a857"},
            "secondary": "#d4d0c8", "rule": "#6b7286", "rule_soft": "#3a4258"},
}
ROLES = {"ink": "text", "accent": "accent", "accent_soft": "accent2", "ground": "ground", "on_ground": "text",
         "number_on_light": "accent1", "number_on_dark": "accent1", "panel": "panel", "muted": "muted"}


def _flavor(name, c):
    t = c["theme"]
    page = {"ground": t["bg1"], "text": t["tx1"], "accent": t["accent1"], "muted": t["tx2"],
            "secondary": c["secondary"], "panel": t["bg2"], "rule": c["rule"], "rule_soft": c["rule_soft"]}
    named = {"ground": t["bg1"], "text": t["tx1"], "panel": t["bg2"], "muted": t["tx2"], "accent": t["accent1"],
             **{f"accent{n}": t[f"accent{n}"] for n in range(2, 7)}, "secondary": c["secondary"],
             "rule": c["rule"], "rule_soft": c["rule_soft"]}
    tokens = {"brand": {"name": "Serif fixture", "colors": {k: {"hex": v} for k, v in named.items()}}}
    return builder.Flavor(name=name, dark=c["dark"], theme=dict(t), page=page, tokens=tokens, roles=dict(ROLES),
                          palette=named)


def spec(fonts=None):
    files = tuple(Path(fonts) / f for f in FONT_FILES) if fonts else ()
    return builder.Spec(name="serif", title="Serif",
                        fonts=builder.Fonts(heading=FONT, body=FONT, display=DISPLAY, files=files,
                                            cap_height=CAP_HEIGHT),
                        flavors=[_flavor(n, c) for n, c in COLORS.items()])


def build(dest, fonts=None):
    """Write paper/ and ink/ into DEST; returns DEST."""
    return builder.build(spec(fonts), dest)
