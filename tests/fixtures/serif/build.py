"""The serif fixture: a second package for the shared builder, with nothing in common with the personal one.

A proportional serif (DejaVu Serif) for headings and body, its condensed cut as the display font of the title
layouts' script line, no code font (design.yaml's code font falls back to the body font) and no char_em. Two
flavors in made-up colors: paper (light) and ink (dark). design.yaml is the builder's default, made from the
roles. FONTS, DejaVu's truetype folder, is optional: without it fonts/ stays empty, which build and check allow.

spec(styled=True) switches on every style hook (STYLE: rounded cards and panels with a shadow and a border,
pills, an eyebrow, a script subtitle), the optional page roles of the doc and sheet templates (STYLED_PAGE), a
mark on the doc's header band when MARK names a PNG, and the package's own composition in own.py.

spec(styled=True, logo=LOGO) adds a builder.Logo to both flavors, the package's own layout Cover (LAYOUTS: an
accent ground, a slide number in a palette color and no footer) and own.py's cover, a drawing over the whole
slide that draws the logo itself.
"""
import importlib.util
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
              "secondary": "#3d3a45", "rule": "#a8a29a", "rule_soft": "#d6d0c4", "kicker": "#7c4f2a"},
    "ink": {"dark": True,
            "theme": {"bg1": "#1b2130", "tx1": "#eeeae2", "bg2": "#283044", "tx2": "#b6b2c2", "accent1": "#e3a857",
                      "accent2": "#8db6dc", "accent3": "#9cc79e", "accent4": "#e48e78", "accent5": "#c4a7e2",
                      "accent6": "#7cc5c0", "hlink": "#8db6dc", "folHlink": "#e3a857"},
            "secondary": "#d4d0c8", "rule": "#6b7286", "rule_soft": "#3a4258", "kicker": "#e0b48c"},
}
# The style hooks. The measures are not made up: they are a web card's 18 and 22 px corners and its 0 20px 48px
# shadow, scaled by a 1160 px content width to the slide's (CW) and rounded, in EMU. The colors are this
# fixture's own, and the script line is set at 28 pt.
STYLE = builder.Style(card_radius=170000, panel_radius=208000,
                      shadow=builder.Shadow(slot="tx1", alpha=0.1, blur=455000, distance=190000, direction=90),
                      card_fill="bg1", card_border="rule_soft", eyebrow=builder.Eyebrow(slot="kicker", spacing=0.24),
                      script=builder.Script(size=28, slot="accent1"), pills=True)
# The optional page roles the style adds to a flavor: a theme slot, whose color the role takes, or a palette color,
# whose name the role keeps for the builder to resolve. The eyebrow and the card border are palette colors that sit
# in no theme slot: kicker, which only the styled fixture has, and rule_soft.
STYLED_PAGE = {"header_band": "accent1", "eyebrow": "kicker", "script": "accent1", "table_head": "bg2",
               "table_border": "rule_soft"}
# The fixture's own layout: an accent ground, only the slide number, in the palette color ground.
LAYOUTS = (builder.Layout(name="Cover", ground="accent", furniture=("number",), color="ground"),)
ROLES = {"ink": "text", "accent": "accent", "accent_soft": "accent2", "ground": "ground", "on_ground": "text",
         "number_on_light": "accent1", "number_on_dark": "accent1", "panel": "panel", "muted": "muted"}


def _flavor(name, c, styled=False, mark=None, logo=None):
    t = c["theme"]
    page = {"ground": t["bg1"], "text": t["tx1"], "accent": t["accent1"], "muted": t["tx2"],
            "secondary": c["secondary"], "panel": t["bg2"], "rule": c["rule"], "rule_soft": c["rule_soft"]}
    if styled:
        page |= {role: t.get(color, color) for role, color in STYLED_PAGE.items()}
    named = {"ground": t["bg1"], "text": t["tx1"], "panel": t["bg2"], "muted": t["tx2"], "accent": t["accent1"],
             **{f"accent{n}": t[f"accent{n}"] for n in range(2, 7)}, "secondary": c["secondary"],
             "rule": c["rule"], "rule_soft": c["rule_soft"]} | ({"kicker": c["kicker"]} if styled else {})
    tokens = {"brand": {"name": "Serif fixture", "colors": {k: {"hex": v} for k, v in named.items()}}}
    return builder.Flavor(name=name, dark=c["dark"], theme=dict(t), page=page, tokens=tokens, roles=dict(ROLES),
                          palette=named, mark=mark if styled else None, logo=logo)


def own_compositions():
    """The fixture's own composition module (own.py beside this file)."""
    path = Path(__file__).resolve().parent / "own.py"
    module_spec = importlib.util.spec_from_file_location("serif_own_compositions", path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


def spec(fonts=None, styled=False, mark=None, logo=None):
    files = tuple(Path(fonts) / f for f in FONT_FILES) if fonts else ()
    return builder.Spec(name="serif", title="Serif",
                        fonts=builder.Fonts(heading=FONT, body=FONT, display=DISPLAY, files=files,
                                            cap_height=CAP_HEIGHT),
                        flavors=[_flavor(n, c, styled, mark, logo) for n, c in COLORS.items()],
                        style=STYLE if styled else None, compositions=(own_compositions(),) if styled else (),
                        layouts=LAYOUTS if logo is not None else ())


def build(dest, fonts=None, styled=False, mark=None, logo=None):
    """Write paper/ and ink/ into DEST; returns DEST."""
    return builder.build(spec(fonts, styled, mark, logo), dest)
