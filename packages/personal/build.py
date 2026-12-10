#!/usr/bin/env python3
"""Write the personal design package, in two flavors, from one source.

    python3 packages/personal/build.py [DEST] [--fonts DIR]
    python3 packages/personal/build.py [DEST] --renders

DIR is JetBrains Mono's truetype folder (JETBRAINS_MONO_DIR when not given), for example
$(nix build --no-link --print-out-paths nixpkgs#jetbrains-mono)/share/fonts/truetype; it is never fetched.

DEST defaults to this directory. It gets two complete packages, mocha/ (name personal-mocha)
and latte/ (name personal-latte). The source is tokens.json beside this file, which sync.py
writes from ravnix (Catppuccin Mocha, the accent, the roles, the font). ravnix carries no
Latte, so the Latte hex table is LATTE below, copied from Catppuccin's published palette.

The package is a caller of brokkr's shared builder (brokkr/builder/): this file describes it in a Spec (the
font, the type scale, and per flavor the theme colors by place, the page colors by role, the tokens and
design.yaml), and the builder writes, per flavor, master.pptx (16:9, twenty-four layouts), kits/personal.pptx
with the compositions of brokkr/compositions/, library/index.json, an empty library/pictograms/index.json,
tokens.json, design.yaml, doc-template.docx, sheet-template.xltx and fonts/ (JetBrains Mono and its OFL.txt).
This file adds art/mark.svg and signature.html and .txt. Every file is repeatable: a rebuild gives the same
bytes. The renders (one PNG per composition, library/renders/) are a separate step, `--renders`, because they
need podman and the Document Builder; a build keeps the ones that are there and the rebuild test leaves them out.

Both flavors share one drawing. It names colors by their place in the theme (bg1 is the
ground, tx1 the text, bg2 a panel, tx2 the muted text, accent1 the accent), and each
flavor's theme fills those places. The type scale is the one ruled for slides: title 36 pt, body 20 pt,
caption 14 pt, display number 72 pt.
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
try:
    from brokkr import builder
except ImportError:  # run as a script from the repository: brokkr is two folders up
    sys.path.insert(0, str(HERE.parent.parent))
    from brokkr import builder

M, CW = builder.M, builder.CW
FONT = "JetBrains Mono"
CAP_HEIGHT = 0.73  # JetBrains Mono's capitals are 730 of its 1000 units high

# Catppuccin Latte, the 26 colors of the published palette (https://github.com/catppuccin/palette,
# palette.json, "latte"), under the names Mocha uses in tokens.json.
LATTE = {
    "rosewater": "#dc8a78", "flamingo": "#dd7878", "pink": "#ea76cb", "mauve": "#8839ef", "red": "#d20f39",
    "maroon": "#e64553", "peach": "#fe640b", "yellow": "#df8e1d", "green": "#40a02b", "teal": "#179299",
    "sky": "#04a5e5", "sapphire": "#209fb5", "blue": "#1e66f5", "lavender": "#7287fd", "text": "#4c4f69",
    "subtext1": "#5c5f77", "subtext0": "#6c6f85", "overlay2": "#7c7f93", "overlay1": "#8c8fa1",
    "overlay0": "#9ca0b0", "surface2": "#acb0be", "surface1": "#bcc0cc", "surface0": "#ccd0da",
    "base": "#eff1f5", "mantle": "#e6e9ef", "crust": "#dce0e8",
}

# The flavors: whether the ground is dark, and the panel the code sits on.
FLAVORS = {"mocha": {"dark": True, "code_ground": "surface0"}, "latte": {"dark": False, "code_ground": "mantle"}}
# The theme's slots by place, the same names in both flavors: the ground, text, panel and muted text, then the
# diagram categories' order (accent, blue, green, teal, pink, lavender), a link in blue and a followed link in
# the accent.
THEME = {"bg1": "base", "tx1": "text", "bg2": "surface0", "tx2": "subtext1", "accent1": "mauve", "accent2": "blue",
         "accent3": "green", "accent4": "teal", "accent5": "pink", "accent6": "lavender", "hlink": "blue",
         "folHlink": "mauve"}
# The page templates' colors by role (see brokkr/builder/office.py).
PAGE = {"ground": "base", "text": "text", "accent": "mauve", "muted": "subtext0", "secondary": "subtext1",
        "panel": "surface0", "rule": "overlay0", "rule_soft": "surface1"}
FONT_FILES = ("JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf", "JetBrainsMono-Italic.ttf",
              "JetBrainsMono-BoldItalic.ttf")
LICENSE = HERE / "OFL-JetBrainsMono.txt"  # the font's license; the nix package carries none
MARK_SOURCE = HERE / "art" / "ravnix-mark.svg"
MARK_COLOR = "#cdd6f4"  # the one color the mark is drawn in (Mocha's Text)


# --- art and the signature ------------------------------------------------------------------

def build_art(dest, palette):
    """art/mark.svg: ravnix's mark recolored from Mocha's Text to this flavor's Text, and a note of its origin."""
    svg = MARK_SOURCE.read_text(encoding="utf-8")
    if MARK_COLOR not in svg:
        raise SystemExit(f"{MARK_SOURCE} no longer draws in {MARK_COLOR}")
    out = Path(dest) / "art"
    out.mkdir(parents=True, exist_ok=True)
    (out / "mark.svg").write_text(svg.replace(MARK_COLOR, palette["text"]), encoding="utf-8")
    (out / "NOTE.md").write_text(
        "# The mark\n\nmark.svg is ravnix's mark, `assets/ravnix-mark.svg` in the ravnix repository, copied "
        f"unchanged to `packages/personal/art/ravnix-mark.svg`. The original is drawn in {MARK_COLOR} "
        f"(Catppuccin Mocha's Text); here every {MARK_COLOR} is {palette['text']}, this flavor's Text, so the mark "
        "reads on the flavor's ground. Feed it to `python3 -m brokkr icons`.\n", encoding="utf-8")


SIGNATURE_HTML = """\
<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="color-scheme" content="light dark">
<style>
@media (prefers-color-scheme: dark) {
  .sig { background-color: @DARK_BASE@ !important; }
  .name { color: @DARK_TEXT@ !important; }
  .role { color: @DARK_MUTED@ !important; }
  .line { color: @DARK_TEXT@ !important; }
  .link { color: @DARK_ACCENT@ !important; }
  .bar { border-left-color: @DARK_ACCENT@ !important; }
}
</style>
</head>
<body style="margin: 0;">
<table class="sig" role="presentation" cellpadding="0" cellspacing="0" border="0" style="background-color: ${color_base}; border-collapse: collapse; max-width: 480px;">
<tr>
<td class="bar" style="border-left: 3px solid ${color_mauve}; padding: 10px 16px; font-family: 'JetBrains Mono', Menlo, Consolas, monospace; font-size: 13px; line-height: 20px; color: ${color_text};">
<div class="name" style="font-size: 15px; font-weight: bold; color: ${color_text};">${name}</div>
<div class="role" style="color: ${color_subtext1};">${role}</div>
<div class="line" style="padding-top: 6px; color: ${color_text};"><a class="link" href="mailto:${mail}" style="color: ${color_mauve}; text-decoration: none;">${mail}</a></div>
<div class="line" style="color: ${color_text};"><a class="link" href="https://${web}" style="color: ${color_mauve}; text-decoration: none;">${web}</a></div>
</td>
</tr>
</table>
</body>
</html>
"""
SIGNATURE_TEXT = "-- \n${name}\n${role}\n${mail}\n${web}\n"


def build_signature(dest, flavor, palette, dark):
    """signature.html and signature.txt: templates with `${field}` for the person (name, role, mail, web) and
    `${color_<name>}` for the package's colors. The dark-mode rule carries Mocha's colors in both flavors."""
    html = SIGNATURE_HTML
    for key, name in (("BASE", "base"), ("TEXT", "text"), ("MUTED", "subtext0"), ("ACCENT", "mauve")):
        html = html.replace(f"@DARK_{key}@", dark[name])
    (Path(dest) / "signature.html").write_text(html, encoding="utf-8")
    (Path(dest) / "signature.txt").write_text(SIGNATURE_TEXT, encoding="utf-8")


# --- tokens and manifest ----------------------------------------------------------

def _recolor(node, swap, flavor):
    """The source tokens with every Mocha hex replaced by the flavor's, and the flavor's name where the
    source names Mocha."""
    if isinstance(node, dict):
        return {k: _recolor(v, swap, flavor) for k, v in node.items()}
    if isinstance(node, list):
        return [_recolor(v, swap, flavor) for v in node]
    if isinstance(node, str):
        if node.lower() in swap:
            return swap[node.lower()]
        return node.replace("Catppuccin Mocha", f"Catppuccin {flavor.title()}") if flavor != "mocha" else node
    return node


def flavor_palette(source, flavor):
    """{name: '#hex'}: the 26 colors of the flavor under Mocha's names."""
    mocha = {n: c["hex"] for n, c in source["brand"]["colors"].items() if n != "accent"}
    if sorted(mocha) != sorted(LATTE):
        raise SystemExit(f"tokens.json holds {len(mocha)} colors; the source and LATTE must name the same 26")
    return dict(mocha) if flavor == "mocha" else dict(LATTE)


# The manifest. Names of colors are token names; @FLAVOR@ and @CODE_GROUND@ are filled per flavor, @CAP_HEIGHT@
# from CAP_HEIGHT.
DESIGN = """\
# The personal design package, @FLAVOR@ flavor. Written by packages/personal/build.py; change build.py, not this file.
name: personal-@FLAVOR@
paths:
  master: master.pptx
  tokens: tokens.json
  library_index: library/index.json
  pictograms_index: library/pictograms/index.json
  kits_dir: [kits]
  doc_template: doc-template.docx
  sheet_template: sheet-template.xltx
  fonts: fonts
artifact: {embed_fonts: true}
@LAYOUTS@roles:
  ink: text
  accent: mauve
  accent_soft: blue
  ground: base
  on_ground: text
  number_on_light: accent1
  number_on_dark: accent1
sizes:
  strip_pt: 14
  strip_muted_pct: 85
  display_number_pt: 72
  bullet_scale: 1.6
  cap_height: @CAP_HEIGHT@
  top_margin: 400000
  char_em: 0.6  # JetBrains Mono: every glyph is 0.6 em wide, so the fit check counts it so
code:
  font: JetBrains Mono
  em: 0.6
  ground: @CODE_GROUND@
  text: text
  key: blue
  syntax:
    Keyword: mauve
    Name.Tag: mauve
    Name.Builtin: blue
    Literal.String: teal
    Literal.Number: blue
    Comment: subtext0
styles:
  footer: "{title}"
  doc:
    title: Title
    subtitle: Subtitle
    heading: "Heading {level}"
    bullet: List Bullet
    number: List Number
    quote: Quote
    caption: Caption
    table: Personal Table
    table_text_floor_pt: 9
  sheet:
    title: Sheet Title
    subtitle: Sheet Subtitle
    info: Sheet Info
    head: Table Head
    total: Total Row
    total_label: Summe
    columns:
      text: {style: Cell}
      int: {style: Cell, format: "0"}
      number: {style: Cell, format: "#,##0.00"}
      euro: {style: Money}
      percent: {style: Share}
      date: {style: Day}
rules:
  max_elements: 7
  modes: [show, inform]
  claim_end: ".?!"
  icon_source: any
  default_language: de
  named_layouts: [Title, Title Band, Title Accent, Chapter, Chapter Band, Chapter Accent, Agenda, Quote, Quote Band,
                  Quote Accent]
  chapter_is_agenda_item: true
  language:
    de:
      # matched as written: the formal "Sie" and "Ihre" address the reader
      pronouns: [sie, ihr, ihre, ihren, ihrem, ihrer, ihres]
      pronouns_any_case: [deren, dessen]
      abbreviations: ["z. B.", "d. h.", "u. a.", "u. U.", "o. ä.", bzw., ca., Nr., vgl., ggf., usw., etc., inkl.,
                      evtl., bspw., "e. g.", "i. e."]
      ordinals: true
    en:
      pronouns: []
      abbreviations: ["e. g.", "i. e.", etc., "No.", approx.]
kits:
  furniture: [Note, Sticker, Link]
diagram:
  name: personal-@FLAVOR@
  description: "Catppuccin @TITLE@ with Mauve first: Base ground, soft tinted fills, readable text."
  background: base
  text: text
  muted: subtext0
  line: overlay2
  accents: [mauve, blue, teal, peach, green, red]
  roles: {primary: 0, secondary: 1, before: 5, after: 4}
  tint: 0.2
  font_family: 2
signature:
  html: signature.html
  text: signature.txt
"""


def design_yaml(flavor):
    return (DESIGN.replace("@LAYOUTS@", builder.LAYOUTS_YAML).replace("@FLAVOR@", flavor)
            .replace("@TITLE@", flavor.title()).replace("@CODE_GROUND@", FLAVORS[flavor]["code_ground"])
            .replace("@CAP_HEIGHT@", f"{CAP_HEIGHT:g}"))


# --- the spec ---------------------------------------------------------------------------

def check_fonts(fonts):
    """The font folder as a Path, or a SystemExit that names what is missing."""
    if not fonts:
        raise SystemExit("the font folder is missing: give it on the command line or in JETBRAINS_MONO_DIR "
                         "(the share/fonts/truetype folder of nixpkgs#jetbrains-mono)")
    fonts = Path(fonts)
    for name in FONT_FILES:
        if not (fonts / name).is_file():
            raise SystemExit(f"{fonts / name} not found: JETBRAINS_MONO_DIR is JetBrains Mono's truetype folder")
    return fonts


def source_tokens():
    return json.loads((HERE / "tokens.json").read_text(encoding="utf-8"))


def flavor_tokens(source, flavor):
    """The source tokens with every Mocha hex replaced by the flavor's, and the flavor named in the palette."""
    palette = flavor_palette(source, flavor)
    mocha = flavor_palette(source, "mocha")
    tokens = _recolor(source, {mocha[n].lower(): palette[n] for n in mocha}, flavor)
    tokens["palette"]["flavor"] = flavor
    return tokens


def spec(source=None, fonts=None):
    """The personal package as a builder Spec. FONTS is JetBrains Mono's truetype folder; without it the spec
    names no font files (enough for a Ctx, not for a build)."""
    source = source if source is not None else source_tokens()
    files, license = (), None
    if fonts is not None:
        fonts = Path(fonts)
        files = tuple(fonts / name for name in FONT_FILES)
        license = fonts / "OFL.txt" if (fonts / "OFL.txt").is_file() else LICENSE
    mocha = flavor_palette(source, "mocha")

    def extras(dest, flavor):
        build_art(dest, flavor.palette)
        build_signature(dest, flavor.name, flavor.palette, mocha)

    flavors = []
    for name, f in FLAVORS.items():
        palette = flavor_palette(source, name)
        flavors.append(builder.Flavor(
            name=name, dark=f["dark"], theme={k: palette[v] for k, v in THEME.items()},
            page={k: palette[v] for k, v in PAGE.items()}, tokens=flavor_tokens(source, name),
            scheme=f"Catppuccin {name.title()}", palette=palette))
    return builder.Spec(name="personal", title="Personal",
                        fonts=builder.Fonts(heading=FONT, body=FONT, files=files, license=license,
                                            cap_height=CAP_HEIGHT),
                        flavors=flavors, design=lambda flavor: design_yaml(flavor.name), extras=extras)


def Ctx(flavor, palette):
    """The builder's Ctx for one flavor of this package, with PALETTE as ctx.palette."""
    ctx = builder.Ctx(spec(), flavor)
    ctx.palette = palette
    return ctx


def _compositions():
    """The compositions package the kit is made from (brokkr/compositions/)."""
    return builder.compositions()


def build(dest=HERE, fonts=None):
    """Write mocha/ and latte/ into DEST; returns DEST. FONTS is JetBrains Mono's truetype folder
    (default: JETBRAINS_MONO_DIR); it is never fetched. The fonts and the libraries are checked first, and
    each flavor is written beside the old one and swapped in when it is whole, so a failing build leaves what
    is committed as it was."""
    fonts = check_fonts(fonts or os.environ.get("JETBRAINS_MONO_DIR"))
    return builder.build(spec(source_tokens(), fonts), dest)


def render_kits(dest=HERE, dpi=64):
    """Write library/renders/personal/slide-NNN.png for every slide of each flavor's kit, through
    `brokkr deck render` (needs podman, the Document Builder and pdftoppm). Returns the number of PNGs."""
    return builder.render_kits(dest, spec(), dpi=dpi)


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--renders" in args:
        args.remove("--renders")
        if len(args) > 1:
            sys.exit(__doc__)
        print(render_kits(args[0] if args else HERE), "renders")
        sys.exit(0)
    fonts = None
    if "--fonts" in args:
        i = args.index("--fonts")
        fonts = args[i + 1] if i + 1 < len(args) else sys.exit(__doc__)
        del args[i:i + 2]
    if len(args) > 1:
        sys.exit(__doc__)
    print(build(args[0] if args else HERE, fonts))

