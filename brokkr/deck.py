#!/usr/bin/env python3
"""One deck source (deck.yaml) to a pptx on a design package's own master and layouts.

The builder sets no size, color or font: every value comes from the layout and the
master, and every design value the code needs comes from the package's design.yaml.
Three element keys are the exceptions, each taken from the package: `icon` draws a
pictogram from the package's pictogram index (light or dark by the ground under it),
`code: true` sets the text in a box in the package's code colors and font at the
master's body size (with `lang:`, token by token in the package's syntax theme; with
`image: true`, as an image rendered by Charm's freeze, see code.py), and `emphasis: number` sets a short number at the package's
display-number size. A text that does not fit at the template's size is refused,
never shrunk.
Motion is written as XML: `click: true` fades an element in on its own click (`click:
with` on the click of the element before it), every
chapter slide after an agenda carries the agenda as a progress strip, and Morph glides
the agenda's items into that strip.
After the build, check_pptx() reads the result back and the build is refused when it
finds a run below its placeholder's size, a color outside the package's tokens, text
outside a placeholder or a layout that is not the master's.

  python3 -m brokkr deck build [--package DIR] DECK.yaml OUT.pptx
  python3 -m brokkr deck check [--package DIR] OUT.pptx
  python3 -m brokkr deck fields [--package DIR] KIT#SLIDE   (the text fields a kit composition fills)
  python3 -m brokkr deck render [--package DIR] OUT.pptx PNG_DIR   (needs podman and pdftoppm)
"""
import io
import math
import re
import shutil
import subprocess
import tempfile
import unicodedata
import uuid
from functools import lru_cache
from pathlib import Path

import copy

import yaml

from . import code as codelib
from . import morph_test
from .officefonts import office_fonts
from .package import LANGUAGES, PackageError, discover, yaml_problem  # noqa: F401  (PackageError: lint.py reads deck.PackageError)

DECK_KEYS = {"title", "mode", "language", "footer", "slides"}
SLIDE_KEYS = {"type", "claim", "elements", "notes", "library", "layout", "source", "eyebrow", "transition", "chart",
              "picture"}
CHART_KEYS = {"categories", "series", "name"}  # a slide's chart: its data, and which chart when it has more
SERIES_KEYS = {"name", "values"}
PICTURE_KEYS = {"path", "slot"}  # a slide's picture: its file, and which picture placeholder when it has more
PICTURE_SUFFIXES = {".png", ".jpg", ".jpeg", ".svg"}
PICTURE_DPI = 200  # an SVG picture is rendered for its placeholder at this density
SVG_LONG_SIDE = 8192  # px: an SVG picture's long side at most, cropped around its centre past it
SVG_PROBE = 256  # px: the side an SVG is first rendered at to learn its aspect ratio
ELEMENT_KEYS = {"text", "level", "slot", "detail", "icon", "code", "emphasis", "click", "lang", "image"}
EMPHASES = {"number"}
# A short number: digits with separators, an optional sign or comparison before and a
# unit after ("340+", "90 %", "22.000+", "4,5", "< 5 min"), ten characters at most.
SHORT_NUMBER = re.compile(r"(?:[<>≤≥~≈±+\-–]\s?)?\d[\d.,'\u00a0\u202f]*"
                          r"(?:[\s\u00a0]?(?:%|‰|\+|x|×|k|Mio\.?|Mrd\.?|€|\$|h|min|s|ms|d|TB|GB|MB))?")
SHORT_NUMBER_MAX = 10
TRANSITIONS = {"morph"}

# The package (design.yaml) holds every design value: layouts.types maps a slide type to
# its layout name and content placeholder idx per slot ("agenda" pairs a number
# placeholder with a text placeholder by geometry); a slide may name any other master
# layout with `layout:`, its slots are then its text placeholders in reading order.
_PACKAGE = None


def use(pkg):
    """Build with this package (a Package or a directory) from now on; None forgets it."""
    global _PACKAGE
    _PACKAGE = discover(pkg) if pkg is not None and not hasattr(pkg, "data") else pkg


def package():
    """The package in use: the one given to use(), else BROKKR_PACKAGE or the enclosing one."""
    global _PACKAGE
    if _PACKAGE is None:
        _PACKAGE = discover(None)
    return _PACKAGE


def _types():
    return {t: (spec["name"], spec["slots"]) for t, spec in package().get("layouts.types").items()}


def _source_idx():
    return package().get("layouts.source_idx")


def _eyebrow_idx():
    """The placeholder a slide's eyebrow goes into, or None in a package whose layouts carry none."""
    return package().get("layouts.eyebrow_idx", None)


def _line_idx():
    """The placeholders a slide's own keys fill (its source line and its eyebrow), never a slot."""
    return {_source_idx(), _eyebrow_idx()} - {None}


def _layouts_of(kind):
    """The layouts that are chapter or agenda slides: layouts.<kind>, else the type's own."""
    named = package().get(f"layouts.{kind}", None)
    return set(named) if named else {package().get(f"layouts.types.{kind}.name", None)} - {None}

# Morph as PowerPoint writes it, with a fade as the fallback;
# 0.7 s, fast, so the move carries the eye and does not hold up the talk.
MORPH = (
    '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
    '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
    '<p:transition spd="fast" p14:dur="700" '
    'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main">'
    '<p159:morph option="byObject"/></p:transition></mc:Choice>'
    '<mc:Fallback><p:transition spd="fast"><p:fade/></p:transition></mc:Fallback>'
    '</mc:AlternateContent>')

MORPH_PREFIX = "!!agenda-"  # Morph pairs shapes across slides by a name that starts with "!!"
SLIDE_ORDER = {"cSld": 0, "clrMapOvr": 1, "transition": 2, "AlternateContent": 2, "timing": 3, "extLst": 4}
FADE_MS = 300  # an entrance is a plain fade, 0.3 s
STRIP_URI = "{3F6A9C2E-1D47-4E8B-9A35-6C0B7E2D5F14}"  # a:ext on a progress strip item the builder drew
STRIP_NS = "urn:brokkr:strip"
STRIP_GAP = 360_000  # EMU between the chapter's subtitle and its strip, and between the strip and the footer
STRIP_PITCH = 2.0  # an item's row is twice its text size high
# The strip's size (sizes.strip_pt) and the opacity of the items that are not the chapter
# (sizes.strip_muted_pct) come from the package, which picks them so its accent and its
# muted ink pass WCAG contrast on its ground.

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
EMU_PER_PT = 12700


class DeckError(ValueError):
    """The deck source or the built deck leaves the template."""


def tokens():
    return package().tokens


def token_colors():
    """Every hex the tokens name (theme and brand), upper case without '#'."""
    found = set()

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str) and len(v) == 7 and v.startswith("#"):
            found.add(v[1:].upper())

    walk(tokens()["theme"]["colors"])
    walk(tokens().get("brand", {}).get("colors", {}))
    return found


def pictograms():
    """{name: {variant: svg path}} from the package's pictogram index. With rules.icon_source
    `any`, an icon may also name an SVG file of its own (both variants)."""
    return package().pictograms


def _pictogram(name):
    """{variant: svg path} for an icon, or None when the package does not allow it."""
    if name in pictograms():
        return pictograms()[name]
    if package().get("rules.icon_source") == "any" and str(name).lower().endswith(".svg"):
        path = Path(name).expanduser()
        if path.is_file():
            return {"light": path, "dark": path}
    return None


def library():
    return package().library


# --- the source ---------------------------------------------------------------

class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that refuses a key twice in one mapping (PyYAML keeps the last one silently)."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                continue
            key = self.construct_object(key_node, deep=True)
            try:
                if key in seen:
                    raise DeckError(f"line {key_node.start_mark.line + 1}: duplicate key {key!r} in a mapping; "
                                    f"a key may stand once, delete or rename one of them")
                seen.add(key)
            except TypeError:
                pass
        return super().construct_mapping(node, deep)


def load_yaml(text):
    """Parse a deck, doc or sheet source; a duplicate key in any mapping raises DeckError."""
    return yaml.load(text, Loader=_UniqueKeyLoader)


def read_source(path):
    """The deck, doc or sheet source at `path`, parsed; a file that is no UTF-8 text or no
    YAML is refused by its path in one line."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise DeckError(f"{path}: not UTF-8 text (byte {e.start})") from None
    try:
        return load_yaml(text)
    except yaml.YAMLError as e:
        raise DeckError(f"{path}: not valid YAML: {yaml_problem(e)}") from None


def _plain(value, where, key, allow=""):
    """Refuse control characters: a line break, tab or the like would leave the fit estimate.
    `allow` names the ones a field may hold (a code element keeps its line breaks)."""
    for c in value:
        if c not in allow and unicodedata.category(c) in ("Cc", "Zl", "Zp"):
            raise DeckError(f"{where}: {key} holds the control character {c!r}; a text field is one line "
                            f"of plain text (no line breaks, tabs or other control characters)")
    return value


def _element(el, where):
    if isinstance(el, str):
        el = {"text": el}
    if not isinstance(el, dict):
        raise DeckError(f"{where}: an element is a string or a mapping")
    extra = set(el) - ELEMENT_KEYS
    if extra:
        raise DeckError(f"{where}: unknown key {sorted(extra)}; sizes, colors and fonts come from the master")
    if not isinstance(el.get("text"), str) or not el["text"].strip():
        raise DeckError(f"{where}: an element needs a text")
    level, slot = el.get("level", 1), el.get("slot", 1)
    if not isinstance(level, int) or not 1 <= level <= 9:
        raise DeckError(f"{where}: level is 1 to 9")
    if not isinstance(slot, int) or slot < 1:
        raise DeckError(f"{where}: slot is 1 or more")
    detail = el.get("detail")
    if detail is not None and not (isinstance(detail, str) or (
            isinstance(detail, list) and detail and all(isinstance(d, str) and d.strip() for d in detail))):
        raise DeckError(f"{where}: detail is a string or a list of non-empty strings, one paragraph each")
    icon, code, emphasis = el.get("icon"), el.get("code", False), el.get("emphasis")
    if icon is not None and (not isinstance(icon, str) or _pictogram(icon) is None):
        raise DeckError(f"{where}: icon {icon!r} is not a pictogram in the package's pictogram index"
                        + ("" if package().get("rules.icon_source") == "any" else
                           "; the package allows no other icon set"))
    if not isinstance(code, bool):
        raise DeckError(f"{where}: code is true or false")
    click = el.get("click", False)
    if click is not True and click is not False and click != "with":
        raise DeckError(f"{where}: click is true or false, or 'with' for the click of the element before")
    if emphasis is not None and emphasis not in EMPHASES:
        raise DeckError(f"{where}: emphasis is 'number' (a short number set large), nothing else")
    if code and (icon or emphasis or detail):
        raise DeckError(f"{where}: a code element carries no icon, emphasis or detail; give them their own element")
    lang, image = _code_kind(el, code, where)
    _plain(el["text"], where, "text", allow="\n\x1b" if lang == codelib.ANSI else "\n" if code else "")
    details = [] if detail is None else [detail] if isinstance(detail, str) else detail
    for d in details:
        _plain(d, where, "detail")
    text = el["text"].strip("\n") if code else el["text"]
    if emphasis and not (len(text.strip()) <= SHORT_NUMBER_MAX and SHORT_NUMBER.fullmatch(text.strip())):
        raise DeckError(f"{where}: emphasis 'number' sets a short number (like 340+ or 90 %), not {text!r}; "
                        f"put the words in its detail")
    return {"text": text, "level": level, "slot": slot, "detail": details, "slot_given": "slot" in el,
            "icon": icon, "code": code, "emphasis": emphasis, "click": click, "lang": lang, "image": image}


def _code_kind(el, code, where):
    """(lang, image) of an element: lang a Pygments lexer name (or 'ansi' for terminal output
    with its own colors, image only), image true for freeze's picture; both for code only."""
    lang, image = el.get("lang"), el.get("image", False)
    if lang is not None and not code:
        raise DeckError(f"{where}: lang belongs to a code element (code: true)")
    if "image" in el and not code:
        raise DeckError(f"{where}: image belongs to a code element (code: true)")
    if not isinstance(image, bool):
        raise DeckError(f"{where}: image is true or false")
    if lang is None:
        return None, image
    if not isinstance(lang, str) or not lang.strip():
        raise DeckError(f"{where}: lang is a Pygments lexer name like yaml, python, bash or console")
    if lang == codelib.ANSI and not image:
        raise DeckError(f"{where}: lang {codelib.ANSI} is terminal output with its own colors; it needs image: true")
    try:
        if lang != codelib.ANSI:
            codelib.lexer(lang)
            codelib.syntax(package())
    except codelib.CodeError as e:
        raise DeckError(f"{where}: {e}") from None
    return lang, image


def _chart(chart, where):
    """A slide's `chart`: categories (strings), series ({name, values}, one number per category)
    and, for a slide with more than one chart, the name of the chart's shape."""
    where = f"{where}: chart"
    if not isinstance(chart, dict):
        raise DeckError(f"{where} is a mapping of categories, series and (on a slide with more charts) name")
    extra = set(chart) - CHART_KEYS
    if extra:
        raise DeckError(f"{where}: unknown key {sorted(extra)}; the kit's chart keeps its type, colors and formats")
    cats = chart.get("categories")
    if not isinstance(cats, list) or not cats or not all(isinstance(c, str) and c.strip() for c in cats):
        raise DeckError(f"{where}: categories is a list of non-empty strings; quote a number, "
                        f'as in ["2024", "2025"]')
    for c in cats:
        _plain(c, where, "a category")
    series = chart.get("series")
    if not isinstance(series, list) or not series:
        raise DeckError(f"{where}: series is a list of mappings with a name and values")
    out = []
    for k, ser in enumerate(series, 1):
        at = f"{where}, series {k}"
        if not isinstance(ser, dict):
            raise DeckError(f"{at}: a series is a mapping with a name and values")
        extra = set(ser) - SERIES_KEYS
        if extra:
            raise DeckError(f"{at}: unknown key {sorted(extra)}; the kit's chart keeps its colors and formats")
        if not isinstance(ser.get("name"), str) or not ser["name"].strip():
            raise DeckError(f"{at}: a series needs a name")
        _plain(ser["name"], at, "name")
        values = ser.get("values")
        if not isinstance(values, list) or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
            raise DeckError(f"{at}: values is a list of numbers")
        if len(values) != len(cats):
            raise DeckError(f"{at}: {len(values)} values for {len(cats)} categories; give one value per category")
        out.append({"name": ser["name"], "values": values})
    name = chart.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise DeckError(f"{where}: name is the name of the chart's shape, a string")
    return {"categories": cats, "series": out, "name": name}


def _picture(picture, where):
    """A slide's `picture`: a path relative to deck.yaml, or a mapping of path and slot, the
    picture placeholder counted from 1 in reading order."""
    if isinstance(picture, str):
        picture = {"path": picture}
    if not isinstance(picture, dict):
        raise DeckError(f"{where}: picture is a path, or a mapping of path and slot")
    extra = set(picture) - PICTURE_KEYS
    if extra:
        raise DeckError(f"{where}: picture: unknown key {sorted(extra)}; the placeholder sets size and crop")
    path, slot = picture.get("path"), picture.get("slot")
    if not isinstance(path, str) or not path.strip():
        raise DeckError(f"{where}: picture needs a path, relative to deck.yaml")
    if slot is not None and (not isinstance(slot, int) or isinstance(slot, bool) or slot < 1):
        raise DeckError(f"{where}: picture slot is 1 or more")
    return {"path": path, "slot": slot}


def _one_line(e):
    return " ".join(str(e).split()) or type(e).__name__


def _picture_file(base, picture, where):
    """The slide's picture file, found from `base` (deck.yaml's folder) and checked: a PNG or JPEG
    Pillow opens, or an SVG cairosvg renders."""
    path = base / picture["path"]
    what = f"{where}: picture {picture['path']!r}"
    if not path.is_file():
        raise DeckError(f"{what} not found at {path}")
    suffix = path.suffix.lower()
    if suffix not in PICTURE_SUFFIXES:
        raise DeckError(f"{what} is no PNG, JPEG or SVG file")
    if suffix == ".svg":
        try:
            _svg_cover(path, 16, 16)
        except Exception as e:  # cairosvg raises what its XML parser or its drawing raises
            raise DeckError(f"{what} is not an SVG cairosvg can render: {_one_line(e)}") from None
        return path
    from PIL import Image
    try:
        with Image.open(path) as im:
            fmt = im.format
            im.verify()
    except Exception as e:  # Pillow raises more than UnidentifiedImageError for a broken file
        raise DeckError(f"{what}: Pillow cannot open it ({_one_line(e)})") from None
    if fmt not in ("PNG", "JPEG"):
        raise DeckError(f"{what} is a {fmt} file; a picture is a PNG, JPEG or SVG file")
    return path


def _svg_cover(path, width, height):
    """The SVG as PNG bytes at least `width` x `height` pixels with its own aspect ratio, so the
    placeholder can crop it to fill. An SVG so long or so tall that covering would make its long
    side more than SVG_LONG_SIDE pixels (cairo refuses a surface past 32767) is rendered with that
    long side and cropped around its centre to the placeholder's aspect ratio."""
    import cairosvg
    from PIL import Image

    def render(**size):
        return cairosvg.svg2png(url=str(path), **size)

    try:  # a probe for the aspect ratio; across the short side, an extreme SVG would round to 0 px
        probe = render(output_width=SVG_PROBE)
    except Exception:
        probe = render(output_height=SVG_PROBE)
    with Image.open(io.BytesIO(probe)) as im:
        aspect = im.width / im.height
    wide = aspect >= width / height
    long_side = height * aspect if wide else width / aspect
    if long_side <= SVG_LONG_SIDE:
        return render(output_height=height) if wide else render(output_width=width)
    png = render(output_width=SVG_LONG_SIDE) if wide else render(output_height=SVG_LONG_SIDE)
    with Image.open(io.BytesIO(png)) as im:
        if wide:
            keep = max(1, min(im.width, round(im.height * width / height)))
            box = ((im.width - keep) // 2, 0, (im.width - keep) // 2 + keep, im.height)
        else:
            keep = max(1, min(im.height, round(im.width * height / width)))
            box = (0, (im.height - keep) // 2, im.width, (im.height - keep) // 2 + keep)
        out = io.BytesIO()
        im.crop(box).save(out, "PNG")
    return out.getvalue()


def _fill_picture(slide, picture, where):
    """Put the picture into the slide's picture placeholder (the slot-th in reading order when
    the layout has more), cropped by python-pptx to fill it without distortion. Returns the
    placeholder's idx."""
    phs = sorted((ph for ph in slide.placeholders if _ph_kind(ph) == "PICTURE"), key=lambda p: (p.top, p.left))
    name = slide.slide_layout.name
    if not phs:
        raise DeckError(f"{where}: picture, but layout {name!r} has no picture placeholder")
    slot = picture["slot"]
    if slot is None and len(phs) > 1:
        raise DeckError(f"{where}: layout {name!r} has {len(phs)} picture placeholders; give the picture "
                        f"a slot, 1 to {len(phs)} in reading order")
    if slot is not None and slot > len(phs):
        raise DeckError(f"{where}: picture slot {slot}, but layout {name!r} has {len(phs)} picture "
                        f"placeholder{'s' if len(phs) > 1 else ''}")
    ph = phs[(slot or 1) - 1]
    path = picture["file"]
    if path.suffix.lower() == ".svg":
        px = lambda emu: max(1, round(emu / 914400 * PICTURE_DPI))  # noqa: E731
        source = io.BytesIO(_svg_cover(path, px(ph.width), px(ph.height)))
    else:
        source = str(path)
    idx = ph.placeholder_format.idx
    ph.insert_picture(source)
    return idx


def _logo_pic(owner):
    """The logo picture (Flavor.logo) a master or a layout OWNER carries, an element, or None."""
    from .builder.master import LOGO_ID
    return next((pic for pic in owner.shapes._spTree.iter(f"{P}pic")
                 if pic.find(f"{P}nvPicPr/{P}cNvPr").get("id") == str(LOGO_ID)
                 and pic.find(f"{P}nvPicPr/{P}cNvPr").get("name") == "Logo"), None)


def _logo_over_picture(slide, idx):
    """When the slide's layout carries the package's logo and the picture in placeholder IDX reaches its spot,
    draw the logo again on top of it, in the image for a dark ground, as ctx.logo(on="dark") does. That image
    is the master's in a dark flavor and an accent layout's in a light one (builder.master.logo_key)."""
    from .builder.master import ACCENT_LOGO, logo_key
    from .builder.shapes import NS, picture
    from pptx.oxml import parse_xml
    layout = slide.slide_layout
    mark = _logo_pic(layout)
    ph = slide.placeholders[idx]
    if mark is None or not _overlap((ph.left, ph.top, ph.width, ph.height), _box(mark)):
        return
    master = layout.slide_master
    dark = master._element.find(f"{P}clrMap").get("bg1") == "dk1"
    owners = [(master, "ground")] + [(lay, "accent") for lay in master.slide_layouts if lay.name in ACCENT_LOGO]
    found = next(((owner, pic) for owner, on in owners if logo_key(dark, on) == "on_dark"
                  for pic in [_logo_pic(owner)] if pic is not None), None)
    if found is None:
        return
    owner, pic = found
    blob = owner.part.related_part(pic.find(f"{P}blipFill/{A}blip").get(f"{R}embed")).blob
    rid = slide.part.get_or_add_image_part(io.BytesIO(blob))[1]
    xml = picture(slide.shapes._next_shape_id, "Logo", _box(mark), rid)
    slide.shapes._spTree.append(parse_xml(f"<p:spTree {NS}>{xml}</p:spTree>")[0])


def validate(data):
    """Check a parsed deck.yaml and return it normalized; raise DeckError otherwise."""
    if not isinstance(data, dict):
        raise DeckError("a deck is a mapping")
    extra = set(data) - DECK_KEYS
    if extra:
        raise DeckError(f"deck: unknown key {sorted(extra)}")
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        raise DeckError("deck: title is missing")
    _plain(data["title"], "deck", "title")
    if data.get("footer") is not None:
        if not isinstance(data["footer"], str):
            raise DeckError("deck: footer is a string")
        _plain(data["footer"], "deck", "footer")
    modes = package().get("rules.modes")
    if data.get("mode") not in modes:
        raise DeckError(f"deck: mode is one of {sorted(modes)}")
    if data.get("language") not in LANGUAGES:
        raise DeckError(f"deck: language is one of {sorted(LANGUAGES)}")
    slides = data.get("slides")
    if not isinstance(slides, list) or not slides:
        raise DeckError("deck: slides are missing")
    names = {l["name"] for l in tokens()["layouts"]}
    types, max_elements = _types(), package().get("rules.max_elements")
    out = []
    for n, s in enumerate(slides, 1):
        where = f"slide {n}"
        if not isinstance(s, dict):
            raise DeckError(f"{where}: a slide is a mapping")
        extra = set(s) - SLIDE_KEYS
        if extra:
            raise DeckError(f"{where}: unknown key {sorted(extra)}; sizes, colors and fonts come from the master")
        if not isinstance(s.get("type"), str):
            raise DeckError(f"{where}: type is missing")
        for key in ("claim", "notes", "source", "eyebrow", "layout", "library"):
            if s.get(key) is not None and not isinstance(s[key], str):
                raise DeckError(f"{where}: {key} is a string")
        for key in ("claim", "notes", "source", "eyebrow"):
            if s.get(key):
                _plain(s[key], where, key)
        entry = None
        if s.get("library"):
            entry = library().get(s["library"])
            if entry is None:
                raise DeckError(f"{where}: library reference {s['library']!r} is not in the package's "
                                f"library index (kit#slide)")
        layout = s.get("layout") or (types[s["type"]][0] if s["type"] in types else None) \
            or (entry["layout"] if entry else None)
        if layout is None:
            raise DeckError(f"{where}: type {s['type']!r} has no layout of its own; give layout or library")
        if layout not in names:
            raise DeckError(f"{where}: layout {layout!r} is not a layout of the package's master")
        elements = s.get("elements") or []
        if not isinstance(elements, list):
            raise DeckError(f"{where}: elements is a list")
        if len(elements) > max_elements:
            raise DeckError(f"{where}: {len(elements)} elements, more than {max_elements}; split the slide")
        for i, e in enumerate(elements, 1):
            if isinstance(e, dict) and e.get("click") == "with" and (
                    i == 1 or not isinstance(elements[i - 2], dict) or not elements[i - 2].get("click")):
                raise DeckError(f"{where}, element {i}: click 'with' joins the click of the element before, "
                                f"and that one has no click; give it click: true")
        if s.get("transition") is not None and s["transition"] not in TRANSITIONS:
            raise DeckError(f"{where}: transition is one of {sorted(TRANSITIONS)}")
        own = s["type"] in types and not s.get("layout")
        out.append({
            "type": s["type"], "layout": layout, "claim": s.get("claim"),
            "slots": types[s["type"]][1] if own else None,
            "elements": [_element(e, f"{where}, element {i}") for i, e in enumerate(elements, 1)],
            "notes": s.get("notes"), "source": s.get("source"), "eyebrow": s.get("eyebrow"),
            "library": s.get("library"),
            "transition": s.get("transition"),
            "chart": None if s.get("chart") is None else _chart(s["chart"], where),
            "picture": None if s.get("picture") is None else _picture(s["picture"], where),
        })
    return {"title": data["title"], "mode": data["mode"], "language": data["language"],
            "footer": data.get("footer") or package().get("styles.footer").format(title=data["title"]),
            "slides": out}


# --- the build ----------------------------------------------------------------

def _ph_kind(ph):
    return str(ph.placeholder_format.type).split()[0].split(".")[-1]


def _generic_slots(layout):
    skip = {"TITLE", "CENTER_TITLE", "FOOTER", "SLIDE_NUMBER", "DATE", "PICTURE"}
    phs = [ph for ph in layout.placeholders
           if _ph_kind(ph) not in skip and ph.placeholder_format.idx not in _line_idx()]
    return [ph.placeholder_format.idx for ph in sorted(phs, key=lambda p: (p.top, p.left))]


def _agenda_pairs(layout):
    """(number idx, text idx) per agenda row: column by column, top to bottom."""
    body = [ph for ph in layout.placeholders if _ph_kind(ph) == "BODY"]
    numbers = [ph for ph in body if ph.width < 1_000_000]
    texts = [ph for ph in body if ph.width >= 1_000_000]
    pairs = []
    for num in sorted(numbers, key=lambda p: (round(p.left / 1_000_000), p.top)):
        row = [t for t in texts if abs(t.top - num.top) < 150_000 and t.left > num.left]
        if row:
            text = min(row, key=lambda t: t.left - num.left)
            pairs.append((num.placeholder_format.idx, text.placeholder_format.idx))
    return pairs


def _write(ph, paragraphs, lang):
    """paragraphs: (text, level from 0). Only text and level; nothing else is set. Returns
    the paragraphs written."""
    tf = ph.text_frame
    out = []
    for i, (text, level) in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if level:
            p.level = level
        r = p.add_run()
        r.text = text
        r._r.get_or_add_rPr().set("lang", lang)
        out.append(p)
    return out


def _element_paragraphs(el):
    out = [(el["text"], el["level"] - 1)]
    out += [(d, min(el["level"], 8)) for d in el["detail"]]
    return out


def _add_footer_and_number(slide, layout, footer, number, lang):
    """python-pptx leaves footer and slide number out of a new slide; clone the layout's."""
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls
    for lph in layout.placeholders:
        kind = _ph_kind(lph)
        if kind not in ("FOOTER", "SLIDE_NUMBER"):
            continue
        slide.shapes.clone_placeholder(lph)
        sp = slide.shapes._spTree[-1]
        if sp.find(f"{P}txBody") is None:
            sp.append(parse_xml(f"<p:txBody {nsdecls('a', 'p')}><a:bodyPr/><a:lstStyle/><a:p/></p:txBody>"))
        para = sp.find(f"{P}txBody/{A}p")
        if kind == "FOOTER":
            para.append(parse_xml(f'<a:r {nsdecls("a")}><a:rPr lang="{lang}"/><a:t></a:t></a:r>'))
            para.find(f"{A}r/{A}t").text = footer
        else:
            para.append(parse_xml(
                f'<a:fld {nsdecls("a")} id="{{{str(uuid.uuid4()).upper()}}}" type="slidenum">'
                f'<a:rPr lang="{lang}"/><a:t>{number}</a:t></a:fld>'))


def _fill(prs, s, layout, number, deck):
    lang = LANGUAGES[deck["language"]]
    where = f"slide {number}"
    kit = bool(s["library"]) and s["slots"] != "agenda" and (s["type"] == "title-only" or not (
        s["slots"] if s["slots"] is not None else _generic_slots(layout)))
    if kit:
        _kit_layout_matches(s["library"], layout, where)
    chapter = layout.name in _layouts_of("chapter")
    agenda = next((a for a in reversed(deck["slides"][:number - 1]) if _is_agenda(a)), None)
    items = [el["text"] for el in agenda["elements"]] if chapter and agenda else []
    if items and s["claim"] not in items:
        raise DeckError(f"{where}: the chapter {s['claim']!r} is not an agenda item word for word; a chapter "
                        f"slide repeats its agenda item, and its progress strip marks it")
    slide = prs.slides.add_slide(layout)
    phs = {ph.placeholder_format.idx: ph for ph in slide.placeholders}
    title = next((ph for ph in slide.placeholders if _ph_kind(ph) in ("TITLE", "CENTER_TITLE")), None)
    used = set()
    steps = {}  # element number -> the shapes its click fades in: (shape element, paragraph range or None)
    if title is not None:
        if not s["claim"]:
            raise DeckError(f"{where}: the layout has a title; give the claim title")
        _write(title, [(s["claim"], 0)], lang)
        used.add(title.placeholder_format.idx)
    elif s["claim"]:
        raise DeckError(f"{where}: layout {layout.name!r} has no title placeholder for the claim")

    if kit:
        ref = s["library"]
        kslide = _kit_slide(ref)
        drawn, kslots = len(_fields(_kit_drawing(kslide))), _kit_slots(kslide)
        by_slot = {}
        for i, el in enumerate(s["elements"], 1):  # `slot` past the drawn fields: the kit's placeholders
            if el["slot_given"] and el["slot"] > drawn:
                if el["slot"] > drawn + len(kslots):
                    raise DeckError(f"{where}, element {i}: slot {el['slot']}, but {ref} has {drawn} drawn fields "
                                    f"and {len(kslots)} placeholder(s) after them (deck.py fields {ref})")
                by_slot.setdefault(kslots[el["slot"] - drawn - 1], (el["slot"], []))[1].append((i, el))
        steps = _fill_kit(slide, s, where, lang, skip={i for _, els in by_slot.values() for i, _ in els})
        _fill_slots(slide, phs, by_slot, where, lang, False, steps, used)
    elif _is_agenda(s):
        pairs = _agenda_pairs(layout)
        if len(s["elements"]) > len(pairs):
            raise DeckError(f"{where}: {len(s['elements'])} agenda items, the layout holds {len(pairs)}")
        for k, (el, (num, txt)) in enumerate(zip(s["elements"], pairs), 1):
            if el["code"] or el["emphasis"]:
                raise DeckError(f"{where}, element {k}: an agenda item is a chapter name; code and emphasis "
                                f"belong on a content slide")
            _write(phs[num], [(f"{k:02d}", 0)], lang)
            written = _write(phs[txt], [(el["text"], 0)] + [(d, 1) for d in el["detail"]], lang)
            if el["icon"]:
                _picture_bullet(slide, phs[txt], written, el["icon"])
            _cnvpr(phs[txt]._element).set("name", f"{MORPH_PREFIX}{k}")  # Morph glides it into the strip
            if el["click"]:
                steps[k] = [(phs[txt]._element, None), (phs[num]._element, None)]
            used |= {num, txt}
    else:
        slots = s["slots"] if s["slots"] is not None else _generic_slots(layout)
        by_slot = {}
        for i, el in enumerate(s["elements"], 1):
            if el["slot"] > len(slots):
                raise DeckError(f"{where}: slot {el['slot']}, but layout {layout.name!r} has {len(slots)}")
            by_slot.setdefault(slots[el["slot"] - 1], (el["slot"], []))[1].append((i, el))
        _fill_slots(slide, phs, by_slot, where, lang, chapter, steps, used)
        icons = [(i, el) for i, el in enumerate(s["elements"], 1) if el["icon"]]
        if chapter and len(icons) > 1:
            raise DeckError(f"{where}: a chapter slide carries one pictogram, it has {len(icons)}")
        if chapter and icons:
            i, el = icons[0]
            pic = _chapter_pictogram(slide, title, el["icon"], where)
            if i in steps:
                steps[i].append((pic, None))
    if items:
        _progress_strip(slide, layout, items, items.index(s["claim"]), lang, where)
    if s["chart"]:
        _fill_chart(slide, s["chart"], where)
    if s["picture"]:
        idx = _fill_picture(slide, s["picture"], where)
        _logo_over_picture(slide, idx)
        used.add(idx)

    if s["source"]:
        source = _source_idx()
        if source not in phs or _ph_kind(phs[source]) != "BODY":
            raise DeckError(f"{where}: layout {layout.name!r} has no source line")
        _write(phs[source], [(s["source"], 0)], lang)
        used.add(source)
    if s["eyebrow"]:
        eyebrow = _eyebrow_idx()
        if eyebrow not in phs or _ph_kind(phs[eyebrow]) != "BODY":
            raise DeckError(f"{where}: layout {layout.name!r} has no eyebrow placeholder; an eyebrow sits above "
                            f"the title of a title or chapter layout in a package whose style has one")
        _write(phs[eyebrow], [(s["eyebrow"], 0)], lang)
        used.add(eyebrow)

    for ph in list(slide.placeholders):  # empty placeholders would show their prompt text
        if ph.placeholder_format.idx not in used:
            ph._element.getparent().remove(ph._element)
    _add_footer_and_number(slide, layout, deck["footer"], number, lang)

    if s["notes"]:
        slide.notes_slide.notes_text_frame.text = s["notes"]
    if s["transition"] == "morph" or chapter:
        _slide_put(slide._element, _parse(MORPH))
    if steps:
        clicks = []
        for i in sorted(steps):
            if s["elements"][i - 1]["click"] == "with" and clicks:
                clicks[-1] = clicks[-1] + steps[i]
            else:
                clicks.append(steps[i])
        _slide_put(slide._element, _timing(clicks))
    return slide


CH = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _shapes_in(shapes):
    """The shapes, those in groups too."""
    for sh in shapes:
        if sh.shape_type == 6:  # MSO_SHAPE_TYPE.GROUP
            yield from _shapes_in(sh.shapes)
        else:
            yield sh


def _fill_chart(slide, chart, where):
    """Replace the data of the slide's chart (the one chart.name names, when there are more).
    python-pptx's replace_data rewrites the series in the XML cache and the embedded workbook;
    the chart's type, colors and formats stay, a series added takes the look of the kit's last
    series, and the values keep the number format the kit's first series has."""
    from pptx.chart.data import CategoryChartData
    frames = [sh for sh in _shapes_in(slide.shapes) if getattr(sh, "has_chart", False)]
    names = ", ".join(repr(sh.name) for sh in frames)
    if not frames:
        raise DeckError(f"{where}: chart, but the slide holds no chart; a chart comes with a kit composition "
                        f"(library:) that has one")
    if chart["name"] is not None:
        named = [sh for sh in frames if sh.name == chart["name"]]
        if len(named) != 1:
            raise DeckError(f"{where}: chart.name {chart['name']!r} names {len(named) or 'no'} chart"
                            f"{'s' if len(named) > 1 else ''} of the slide; its charts are {names}")
        frames = named
    elif len(frames) > 1:
        raise DeckError(f"{where}: the slide holds {len(frames)} charts ({names}); give chart.name to say which")
    target = frames[0].chart
    space = target._chartSpace
    if next(space.iter(f"{CH}scatterChart", f"{CH}bubbleChart"), None) is not None:
        raise DeckError(f"{where}: chart {frames[0].name!r} is an XY or bubble chart; deck.yaml fills a chart "
                        f"with categories (column, bar, line, pie, area)")
    rId = space.xlsx_part_rId
    if rId is not None and target.part.rels[rId].is_external:
        raise DeckError(f"{where}: chart {frames[0].name!r} takes its data from an outside workbook "
                        f"({_one_line(target.part.rels[rId].target_ref)}); deck.yaml fills a chart whose "
                        f"workbook is embedded, so embed it in the kit")
    fmt = space.find(f".//{CH}ser/{CH}val/{CH}numRef/{CH}numCache/{CH}formatCode")
    data = CategoryChartData(number_format=fmt.text if fmt is not None and fmt.text else "General")
    data.categories = chart["categories"]
    for ser in chart["series"]:
        data.add_series(ser["name"], ser["values"])
    target.replace_data(data)


def _fill_slots(slide, phs, by_slot, where, lang, chapter, steps, used):
    """Write each placeholder's elements: idx -> (slot number, [(element number, element)]).
    Text first, as paragraphs with their display numbers and picture bullets, then the code
    boxes stacked under it; `steps` gets each clicked element's shapes, `used` the idx."""
    for idx, (n, els) in by_slot.items():
        n_code = sum(el["code"] for _, el in els)
        if any(el["code"] for _, el in els[:len(els) - n_code]):
            raise DeckError(f"{where}: text after the code in slot {n}; a code box closes "
                            f"its slot, so put that text before the code or in another slot")
        texts, codes = els[:len(els) - n_code], els[len(els) - n_code:]
        if texts:
            written = _write(phs[idx], [p for _, el in texts for p in _element_paragraphs(el)], lang)
            used.add(idx)
            paras = list(phs[idx]._element.find(f"{P}txBody").iterfind(f"{A}p"))
            for i, el in texts:
                own, written = written[:1 + len(el["detail"])], written[1 + len(el["detail"]):]
                if el["emphasis"]:
                    _display_number(slide, phs[idx], own[0])
                if el["icon"] and not chapter:
                    _picture_bullet(slide, phs[idx], own, el["icon"])
                if el["click"]:
                    steps[i] = [(phs[idx]._element, (paras.index(own[0]._p), paras.index(own[-1]._p)))]
        after = None
        for i, el in codes:
            draw = _code_image if el["image"] else _code_box
            box = draw(slide, phs[idx], el, lang, f"{where}, element {i}", below_text=bool(texts), after=after)
            _, y, _, cy = _box(box)
            after = y + cy
            if el["click"]:
                steps[i] = [(box, None)]


# --- motion -------------------------------------------------------------------
#
# Builds, the chapter's progress strip and Morph, written as PowerPoint writes them, in
# the slide's schema order: cSld, clrMapOvr, the transition (or the mc:AlternateContent
# that holds it), timing, extLst. An entrance is a plain fade, nothing else.

def _is_agenda(s):
    return s["slots"] == "agenda" or (s["slots"] is None and s["layout"] in _layouts_of("agenda"))


def _xml(blob):
    """A package part's XML, parsed without resolving an entity or reaching the network."""
    from lxml import etree
    return etree.fromstring(blob, etree.XMLParser(resolve_entities=False, no_network=True))


def _parse(xml):
    from pptx.oxml import parse_xml
    return parse_xml(xml)


def _slide_put(sld, el):
    """Put a transition or timing element into the slide in schema order."""
    rank = SLIDE_ORDER[_local(el)]
    for c in sld:
        if SLIDE_ORDER.get(_local(c), -1) > rank:
            c.addprevious(el)
            return
    sld.append(el)


def _timing(steps):
    """p:timing for one click per step, in order; a step is (shape element, paragraph range
    or None) per shape it fades in, the first on the click and the others with it. A shape
    an earlier click brought is not faded in again."""
    ids, seen, bld, pars = iter(range(3, 1_000_000)), [], {}, []
    for step in steps:
        step = [(el, rng) for el, rng in step if not any(el is e and rng == r for e, r in seen)]
        seen += step
        if not step:
            continue
        outer, inner = next(ids), next(ids)  # the click's pars come before their effects in the XML
        effects = []
        for k, (el, rng) in enumerate(step):
            sid = _cnvpr(el).get("id")
            txel = "" if rng is None else f'<p:txEl><p:pRg st="{rng[0]}" end="{rng[1]}"/></p:txEl>'
            tgt = f'<p:tgtEl><p:spTgt spid="{sid}">{txel}</p:spTgt></p:tgtEl>'
            effects.append(
                f'<p:par><p:cTn id="{next(ids)}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" '
                f'grpId="0" nodeType="{"withEffect" if k else "clickEffect"}"><p:stCondLst><p:cond delay="0"/>'
                f'</p:stCondLst><p:childTnLst>'
                f'<p:set><p:cBhvr><p:cTn id="{next(ids)}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/>'
                f'</p:stCondLst></p:cTn>{tgt}<p:attrNameLst><p:attrName>style.visibility</p:attrName>'
                f'</p:attrNameLst></p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set>'
                f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{next(ids)}" dur="{FADE_MS}"/>'
                f'{tgt}</p:cBhvr></p:animEffect></p:childTnLst></p:cTn></p:par>')
            if _local(el) == "sp":  # a text shape: by paragraph, or whole with its fill
                bld.setdefault(sid, 'build="p"' if rng is not None else 'animBg="1"')
        pars.append(f'<p:par><p:cTn id="{outer}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/>'
                    f'</p:stCondLst><p:childTnLst><p:par><p:cTn id="{inner}" fill="hold"><p:stCondLst>'
                    f'<p:cond delay="0"/></p:stCondLst><p:childTnLst>{"".join(effects)}</p:childTnLst></p:cTn>'
                    f'</p:par></p:childTnLst></p:cTn></p:par>')
    blds = "".join(f'<p:bldP spid="{sid}" grpId="0" {attr}/>' for sid, attr in bld.items())
    return _parse(
        '<p:timing xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:tnLst><p:par>'
        '<p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
        '<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
        f'{"".join(pars)}</p:childTnLst></p:cTn>'
        '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
        '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
        f'</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst>'
        f'{f"<p:bldLst>{blds}</p:bldLst>" if blds else ""}</p:timing>')


def _progress_strip(slide, layout, items, current, lang, where):
    """The agenda's items as a column in the white area under the chapter's subtitle: the
    current one in the accent and bold, the others regular in the muted ink, all at the
    package's strip size (never below the master's smallest size), each named for Morph like
    its agenda item."""
    from xml.sax.saxutils import escape
    heads = {_ph_kind(ph): ph for ph in layout.placeholders}
    ref = heads.get("SUBTITLE") or heads.get("CENTER_TITLE") or heads.get("TITLE")
    above = [ph for k, ph in heads.items() if k in ("SUBTITLE", "CENTER_TITLE", "TITLE")]
    top = max(ph.top + ph.height for ph in above) + STRIP_GAP
    prs = slide.part.package.presentation_part.presentation
    footer = heads.get("FOOTER")
    bottom = (footer.top if footer is not None else prs.slide_height) - STRIP_GAP
    floor = _template_floor(prs) or 800
    sz = max(int(package().get("sizes.strip_pt") * 100), floor)
    pitch = min(sz / 100 * STRIP_PITCH * EMU_PER_PT, (bottom - top) / len(items))
    if pitch < sz / 100 * 1.2 * EMU_PER_PT:
        raise DeckError(f"{where}: {len(items)} agenda items do not fit the chapter's progress strip; "
                        f"shorten the agenda")
    lins = int(_body_attr(ref, "lIns", 91440))
    for k, text in enumerate(items):
        if _lines(text, sz / 100, (ref.width - lins) / EMU_PER_PT) > 1:
            raise DeckError(f"{where}: the agenda item {text!r} is longer than a line of the chapter's progress "
                            f"strip; shorten it")
        if k == current:
            color = f'<a:srgbClr val="{package().color("accent")}"/>'
        else:
            muted = int(package().get("sizes.strip_muted_pct") * 1000)
            color = f'<a:srgbClr val="{package().color("ink")}"><a:alpha val="{muted}"/></a:srgbClr>'
        sid = _next_id(slide)
        slide.shapes._spTree.append(_parse(
            f'<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:nvSpPr>'
            f'<p:cNvPr id="{sid}" name="{MORPH_PREFIX}{k + 1}"><a:extLst><a:ext uri="{STRIP_URI}">'
            f'<bs:strip xmlns:bs="{STRIP_NS}"/></a:ext></a:extLst></p:cNvPr><p:cNvSpPr txBox="1"/><p:nvPr/>'
            f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="{ref.left}" y="{int(top + k * pitch)}"/>'
            f'<a:ext cx="{ref.width}" cy="{int(pitch)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'<a:noFill/></p:spPr><p:txBody><a:bodyPr wrap="none" lIns="{lins}" tIns="0" rIns="0" bIns="0" '
            f'anchor="ctr" rtlCol="0"><a:noAutofit/></a:bodyPr><a:lstStyle/><a:p><a:pPr marL="0" indent="0" '
            f'algn="l"><a:buNone/></a:pPr><a:r><a:rPr lang="{lang}" sz="{sz}" b="{int(k == current)}" '
            f'dirty="0"><a:solidFill>{color}</a:solidFill></a:rPr><a:t>{escape(text)}</a:t></a:r></a:p>'
            f'</p:txBody></p:sp>'))


def _is_marked(shape, uri):
    cnv = _cnvpr(shape._element)
    return cnv is not None and any(e.get("uri") == uri for e in cnv.iter(f"{A}ext"))


def _timing_problems(where, slide):
    """A build that points at no shape of its own on the slide (a hand edit, a lost id)."""
    tree = slide.shapes._spTree
    top = {_cnvpr(el).get("id") for el in tree if _local(el) in SHAPE_TAGS and _cnvpr(el) is not None}
    return [f"{where}: a build points at shape {t.get('spid')}, which is no shape of its own on the slide"
            for t in slide._element.iter(f"{P}spTgt") if t.get("spid") not in top]


# --- pictograms, code boxes and display numbers -------------------------------
#
# A pictogram comes from the package's pictogram index, as SVG with a PNG fallback: a:blip
# embeds the PNG, its asvg:svgBlip extension the SVG, so PowerPoint 2019 and later draw
# the vector and older players the PNG. The variant follows the ground under it: the
# dark one on a dark area, the light one elsewhere.
# On a placeholder the pictogram is the paragraph's picture bullet, so the renderer sets
# it at the height of the first line and the text starts right of it.

SVG_URI = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
ASVG = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
CODE_URI = "{5D3C8E21-9A47-4B6F-B2E0-7C1F3A9D4E62}"  # a:ext on a code box the builder drew
CODE_NS = "urn:brokkr:code"
PICTOGRAM_PX = 256  # the PNG fallback's edge: sharp up to the chapter size at 200 dpi
ICON_GAP = 0.5  # the gap between pictogram and text, in the text's size
CHAPTER_ICON = 1_080_000  # EMU (1.18 in): the chapter pictogram, about three title lines high
CHAPTER_GAP = 180_000  # EMU between the chapter pictogram and the title
BADGE_PICTOGRAM = 1.3  # a pictogram in place of a badge, in cap heights of its field's first line
DARK = 0.179  # relative luminance below which white text reads better than black (WCAG)
# The package gives the sizes (sizes.*: picture bullet scale, cap height, display number,
# the master's top margin in EMU), the display number's scheme colors on a light and a dark
# ground (roles.number_on_light, roles.number_on_dark) and the code box (code.*: font, the
# advance per character in em, ground, text and key colors).
CODE_INSET = 144_000  # EMU around the code in its box
CODE_GAP = 152_400  # EMU (12 pt) between the text above a code box and the box
KIT_REF = re.compile(r"^(.+)#([1-9][0-9]*)$")  # "basics#2": a kit and its slide, counted from 1
CODE_KEY = re.compile(r"^(\s*(?:-\s+)?)([^\s:#][^:#]*?)(:)(?=\s|$)")  # "  - name:" and "ok:"
PPR_ORDER = ("lnSpc", "spcBef", "spcAft", "buClrTx", "buClr", "buSzTx", "buSzPct", "buSzPts", "buFontTx",
             "buFont", "buNone", "buAutoNum", "buChar", "buBlip", "tabLst", "defRPr", "extLst")
BULLET_KINDS = ("buNone", "buAutoNum", "buChar", "buBlip")


def _pkg_size(key):
    return package().get(f"sizes.{key}")


@lru_cache(maxsize=None)
def _svg_png(path):
    return codelib.png(Path(path).read_bytes(), PICTOGRAM_PX, PICTOGRAM_PX)


def _pictogram_blip(slide, name, dark):
    """An a:blip for the pictogram: the PNG embedded, the SVG in its svgBlip extension."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls
    variant = "dark" if dark else "light"
    part = slide.part
    source = _pictogram(name)[variant]
    try:
        fallback = _svg_png(str(source))
    except codelib.CodeError as e:
        raise DeckError(f"pictogram {name!r} ({source}) does not render: {e}") from None
    _, png = part.get_or_add_image_part(io.BytesIO(fallback))
    svgs = part.package.__dict__.setdefault("_svg_parts", {})
    if source not in svgs:
        svgs[source] = Part(part.package.next_partname("/ppt/media/image%d.svg"), "image/svg+xml",
                            part.package, source.read_bytes())
    svg = part.relate_to(svgs[source], RT.IMAGE)
    return parse_xml(f'<a:blip {nsdecls("a", "r")} r:embed="{png}"><a:extLst><a:ext uri="{SVG_URI}">'
                     f'<asvg:svgBlip xmlns:asvg="{ASVG}" r:embed="{svg}"/></a:ext></a:extLst></a:blip>')


def _next_id(slide):
    ids = [int(c.get("id")) for c in slide.shapes._spTree.iter(f"{P}cNvPr") if c.get("id", "").isdigit()]
    return max(ids + [1]) + 1


def _shape_name(name):
    """A pictogram's name for its shape: the library name whole, an own SVG by its file name."""
    return name if name in pictograms() else Path(name).name


def _add_pictogram(slide, name, box):
    """A picture of the pictogram in `box` (slide EMU), on top of the slide's shapes."""
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls
    x, y, cx, cy = (int(round(v)) for v in box)
    dark = _dark_at(slide, (x, y, cx, cy))
    sid = _next_id(slide)
    pic = parse_xml(
        f'<p:pic {nsdecls("p", "a", "r")}><p:nvPicPr><p:cNvPr id="{sid}" name=""/>'
        f'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        f'<p:blipFill><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    # the name through lxml, which escapes it: a pictogram may be called "R&D" or 'rack "east"'
    pic.find(f"{P}nvPicPr/{P}cNvPr").set("name", f"Pictogram {_shape_name(name)} {sid}")
    pic.find(f"{P}blipFill").insert(0, _pictogram_blip(slide, name, dark))
    slide.shapes._spTree.append(pic)
    return pic


def _ppr_put(ppr, child):
    """Set a paragraph property child in schema order, replacing its kind (one bullet kind)."""
    name = _local(child)
    kinds = BULLET_KINDS if name in BULLET_KINDS else (name,)
    for old in [c for c in ppr if _local(c) in kinds]:
        ppr.remove(old)
    rank = PPR_ORDER.index(name)
    for c in ppr:
        if _local(c) in PPR_ORDER and PPR_ORDER.index(_local(c)) > rank:
            c.addprevious(child)
            return
    ppr.append(child)


def _indent(lvl):
    return None if lvl.get("indent") is None else int(lvl.get("indent"))


def _ph_dark(slide, ph):
    return _dark_at(slide, (ph.left, ph.top, min(ph.width, 360000), min(ph.height, 360000)))


def _picture_bullet(slide, ph, paragraphs, name):
    """The element's pictogram as its first paragraph's picture bullet; its text and detail
    move right by the pictogram's width plus a gap."""
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls
    first = paragraphs[0]  # the bullet scales with its first run, so a display number takes its own size
    size = (_para_size(first._p) or _nearest_size(ph, first.level, True) or 1800) / 100
    scale = _pkg_size("bullet_scale")
    shift = int(size * (scale + ICON_GAP) * EMU_PER_PT)
    for k, p in enumerate(paragraphs):
        margin = _level_value(ph, p.level, _margin, True) or 0
        indent = _level_value(ph, p.level, _indent, True) or 0
        ppr = p._p.get_or_add_pPr()
        if k == 0:  # the bullet stays where the level's bullet sits, the text moves right
            ppr.set("marL", str(margin + indent + shift))
            ppr.set("indent", str(-shift))
        else:
            ppr.set("marL", str(margin + shift))
    ppr = first._p.get_or_add_pPr()
    _ppr_put(ppr, parse_xml(f'<a:buSzPct {nsdecls("a")} val="{int(round(scale * 100000))}"/>'))
    bu = parse_xml(f'<a:buBlip {nsdecls("a")}/>')
    bu.append(_pictogram_blip(slide, name, _ph_dark(slide, ph)))
    _ppr_put(ppr, bu)


def _chapter_pictogram(slide, title, name, where):
    """The chapter's pictogram, large in the white area above the title, aligned with its text."""
    size = min(CHAPTER_ICON, title.top - CHAPTER_GAP - _pkg_size("top_margin"))
    if size < CHAPTER_ICON // 2:
        raise DeckError(f"{where}: the chapter layout leaves no room above the title for the pictogram")
    left = title.left + int(_body_attr(title, "lIns", 91440))
    return _add_pictogram(slide, name, (left, title.top - CHAPTER_GAP - size, size, size))


def _display_number(slide, ph, paragraph):
    """Set the element's text as a display number: the package's size, not bold, in its
    number color for a light or a dark ground, at single line spacing so the large figure
    is not clipped."""
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls
    color = package().get("roles.number_on_dark" if _ph_dark(slide, ph) else "roles.number_on_light")
    for r in paragraph.runs:
        rpr = r._r.get_or_add_rPr()
        rpr.set("sz", str(int(_pkg_size("display_number_pt") * 100)))
        rpr.set("b", "0")
        rpr.insert(0, parse_xml(f'<a:solidFill {nsdecls("a")}><a:schemeClr val="{color}"/></a:solidFill>'))
    _ppr_put(paragraph._p.get_or_add_pPr(),
             parse_xml(f'<a:lnSpc {nsdecls("a")}><a:spcPct val="100000"/></a:lnSpc>'))


def _master_body_size(slide):
    """The master's body size (level 1 of its body style), in hundredths of a point."""
    master = slide.slide_layout.slide_master if hasattr(slide, "slide_layout") else slide.slide_master
    d = master._element.find(f"{P}txStyles/{P}bodyStyle/{A}lvl1pPr/{A}defRPr")
    return int(d.get("sz")) if d is not None and d.get("sz") else 1800


def _code_runs(line):
    """(text, is key) parts of one code line: a YAML key or a field name before its colon."""
    m = CODE_KEY.match(line)
    if not m:
        return [(line, False)] if line else []
    parts = [(m.group(1), False), (m.group(2), True), (m.group(3), False), (line[m.end():], False)]
    return [(text, key) for text, key in parts if text]


def _code_size(lines, size_pt):
    """(width, height) in EMU a code box needs for these lines at this size: with the package's code.em
    (fixed-width code type) each character is that many em wide, without it each line is measured like text."""
    fixed = package().get("code.em", None)
    if fixed is not None:
        width = max((len(line) for line in lines), default=0) * fixed * size_pt * EMU_PER_PT
    else:
        width = max((sum(_em(c) for c in line) for line in lines), default=0) * size_pt * EMU_PER_PT
    return width + 2 * CODE_INSET, len(lines) * size_pt * 1.2 * EMU_PER_PT + 2 * CODE_INSET


def _code_lines(el):
    """[[(text, hex)]] per line of a code element: with lang, each token in the package's
    syntax theme; without, the text color with keys in the key color."""
    if el.get("lang"):
        return codelib.runs(el["text"], el["lang"], package())
    white, key = (package().color(package().get(f"code.{k}")) for k in ("text", "key"))
    return [[(text, key if is_key else white) for text, is_key in _code_runs(line)]
            for line in el["text"].split("\n")]


def _code_top(ph, below_text, after):
    """Where a code box or image starts: the top of the slot, under the slot's text, or
    under the code that ends at `after`."""
    if after is not None:
        return after + CODE_GAP
    if below_text:
        return ph.top + _insets(ph)["tIns"] + int((_text_total(ph) or 0) * EMU_PER_PT) + CODE_GAP
    return ph.top


def _code_box(slide, ph, el, lang, where, below_text, after=None):
    """The code element in a box across its slot, in the package's code ground, font and
    text color at the master's body size, keys in its key color (with lang, each token in
    the syntax theme's color). It starts at the top of the slot, under the slot's
    text when the slot has text before it, or under the code box that ends at `after`,
    and must end inside the slot. Returns the box."""
    from xml.sax.saxutils import escape
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls
    sz = _master_body_size(slide)
    lines = el["text"].split("\n")
    need_w, need_h = _code_size(lines, sz / 100)
    if need_w > ph.width:
        longest = max(len(line) for line in lines)
        raise DeckError(f"{where}: a code line of {longest} characters does not fit its slot at {sz / 100:g} pt; "
                        f"shorten it or break it")
    top = _code_top(ph, below_text, after)
    if top + need_h > ph.top + ph.height:
        raise DeckError(f"{where}: {len(lines)} lines of code do not fit their slot at {sz / 100:g} pt; shorten it")
    code = package().get("code")
    white, ground = (package().color(code[k]) for k in ("text", "ground"))
    # pitchFamily 49 (fixed pitch, modern) lets a player without the font pick another monospace font
    face = escape(code["font"], {'"': "&quot;"})
    font = f'<a:latin typeface="{face}" pitchFamily="49"/><a:cs typeface="{face}" pitchFamily="49"/>'
    paras = []
    for line in _code_lines(el):
        runs = "".join(f'<a:r><a:rPr lang="{lang}" sz="{sz}" b="0" dirty="0"><a:solidFill><a:srgbClr '
                       f'val="{color}"/></a:solidFill>{font}</a:rPr>'
                       f'<a:t>{escape(text)}</a:t></a:r>' for text, color in line)
        paras.append(f'<a:p><a:pPr marL="0" indent="0" algn="l"><a:lnSpc><a:spcPct val="100000"/></a:lnSpc>'
                     f'<a:spcBef><a:spcPts val="0"/></a:spcBef><a:spcAft><a:spcPts val="0"/></a:spcAft>'
                     f'<a:buNone/></a:pPr>{runs}<a:endParaRPr lang="{lang}" sz="{sz}" b="0" dirty="0">'
                     f'<a:solidFill><a:srgbClr val="{white}"/></a:solidFill>{font}</a:endParaRPr></a:p>')
    sid = _next_id(slide)
    box = parse_xml(
        f'<p:sp {nsdecls("p", "a")}><p:nvSpPr><p:cNvPr id="{sid}" name="Code {sid}"><a:extLst>'
        f'<a:ext uri="{CODE_URI}"><bc:code xmlns:bc="{CODE_NS}"/></a:ext></a:extLst></p:cNvPr>'
        f'<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{ph.left}" y="{top}"/><a:ext cx="{ph.width}" cy="{int(need_h)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{ground}"/></a:solidFill>'
        f'<a:ln><a:noFill/></a:ln></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="none" lIns="{CODE_INSET}" tIns="{CODE_INSET}" rIns="{CODE_INSET}" '
        f'bIns="{CODE_INSET}" anchor="t" rtlCol="0"><a:noAutofit/></a:bodyPr><a:lstStyle/>'
        f'{"".join(paras)}</p:txBody></p:sp>')
    slide.shapes._spTree.append(box)
    return box


CODE_IMAGE_DPI = 200  # the code image's PNG fallback: sharp on a slide shown at 200 dpi


def _code_image(slide, ph, el, lang, where, below_text, after=None):
    """The code element as Charm's freeze draws it: a window in the package's code ground
    and font, the code at the master's body size in the syntax theme's colors (terminal
    output in its own ANSI colors), embedded like a pictogram, its SVG with a PNG fallback.
    It starts where a code box would and must fit its slot at that size. Returns the picture."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls
    sz = _master_body_size(slide)
    source = el["text"] if el["lang"] == codelib.ANSI else codelib.to_ansi(_code_lines(el))
    try:
        svg, w, h = codelib.freeze_svg(source, package(), sz / 100, CODE_INSET / EMU_PER_PT)
    except codelib.CodeError as e:
        raise DeckError(f"{where}: {e}") from None
    cx, cy = int(round(w * EMU_PER_PT)), int(round(h * EMU_PER_PT))
    lines = el["text"].split("\n")
    if cx > ph.width:
        raise DeckError(f"{where}: the code image of {max(len(line) for line in lines)} characters a line does "
                        f"not fit its slot at {sz / 100:g} pt; shorten it or break it")
    top = _code_top(ph, below_text, after)
    if top + cy > ph.top + ph.height:
        raise DeckError(f"{where}: the code image of {len(lines)} lines does not fit its slot at {sz / 100:g} pt; "
                        f"shorten it")
    scale = CODE_IMAGE_DPI / 72
    try:
        png = codelib.png(svg, int(round(w * scale)), int(round(h * scale)))
    except codelib.CodeError as e:
        raise DeckError(f"{where}: {e}") from None
    part = slide.part
    _, png_rid = part.get_or_add_image_part(io.BytesIO(png))
    svg_rid = part.relate_to(Part(part.package.next_partname("/ppt/media/image%d.svg"), "image/svg+xml",
                                  part.package, svg), RT.IMAGE)
    sid = _next_id(slide)
    pic = parse_xml(
        f'<p:pic {nsdecls("p", "a", "r")}><p:nvPicPr><p:cNvPr id="{sid}" name="Code image {sid}"><a:extLst>'
        f'<a:ext uri="{CODE_URI}"><bc:code xmlns:bc="{CODE_NS}"/></a:ext></a:extLst></p:cNvPr>'
        f'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        f'<p:blipFill><a:blip r:embed="{png_rid}"><a:extLst><a:ext uri="{SVG_URI}">'
        f'<asvg:svgBlip xmlns:asvg="{ASVG}" r:embed="{svg_rid}"/></a:ext></a:extLst></a:blip>'
        f'<a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr><a:xfrm><a:off x="{ph.left}" y="{top}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    slide.shapes._spTree.append(pic)
    return pic


def _is_code(shape):
    return _is_marked(shape, CODE_URI)


def _in_code(el):
    """Whether an element sits inside a code box the builder drew."""
    return any(_is_marked(_Shape(sp), CODE_URI) for sp in el.iterancestors(f"{P}sp"))


def _on_code_run(el):
    """Whether a color element is the fill of a run (or a paragraph end) in a code box the
    builder drew; the box's own fill and line are not."""
    fill = el.getparent()
    holder = fill.getparent() if fill is not None else None
    return (fill is not None and fill.tag == f"{A}solidFill" and holder is not None
            and holder.tag in (f"{A}rPr", f"{A}endParaRPr") and _in_code(el))


class _Shape:  # the one attribute _is_marked reads
    def __init__(self, el):
        self._element = el


def _code_fits(shape):
    paras = shape.text_frame.paragraphs
    sizes = [int(r.get("sz")) for r in shape._element.iter(f"{A}rPr", f"{A}endParaRPr") if r.get("sz")]
    if not sizes:
        return False
    need_w, need_h = _code_size([p.text for p in paras], max(sizes) / 100)
    return need_w <= shape.width * 1.05 and need_h <= shape.height * 1.05


# The ground under a box: the topmost filled shape under its center (slide, layout, then
# master), else the background, a picture background sampled under the box itself.

def _scheme_colors(master):
    """Scheme color name (bg1, tx2, accent1 ...) to (r, g, b) through the master's color map."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    theme = _xml(master.part.part_related_by(RT.THEME).blob)
    base = {}
    for el in theme.find(f".//{A}clrScheme"):
        c = el[0]
        hexv = c.get("val") if c.tag.endswith("srgbClr") else c.get("lastClr", "000000")
        base[_local(el)] = tuple(int(hexv[i:i + 2], 16) for i in (0, 2, 4))
    out = dict(base)
    cmap = master._element.find(f"{P}clrMap")
    for k, v in ({} if cmap is None else cmap.attrib).items():
        if v in base:
            out[k] = base[v]
    return out


def _luminance(rgb):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _color_rgb(c, scheme):
    if c is None:
        return None
    if _local(c) == "srgbClr":
        v = c.get("val")
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    if _local(c) == "schemeClr":
        return scheme.get(c.get("val"))
    return None


def _fill_luminance(holder, scheme, sample=None):
    """Luminance of a solid, gradient or (with `sample`) picture fill; None for no fill."""
    if holder is None:
        return None
    solid = holder.find(f"{A}solidFill")
    if solid is not None and len(solid):
        rgb = _color_rgb(solid[0], scheme)
        return None if rgb is None else _luminance(rgb)
    grad = holder.find(f"{A}gradFill")
    if grad is not None:
        lums = [_luminance(rgb) for gs in grad.iter(f"{A}gs") if len(gs)
                for rgb in [_color_rgb(gs[0], scheme)] if rgb is not None]
        return sum(lums) / len(lums) if lums else None
    blip = holder.find(f"{A}blipFill/{A}blip")
    if blip is not None and sample is not None:
        return sample(blip)
    return None


def _dark_at(slide, box):
    """True when the ground under `box` (slide EMU) is dark."""
    from PIL import Image, ImageStat
    layout = slide.slide_layout
    master = layout.slide_master
    scheme = _scheme_colors(master)
    point = _center(box)
    owners = [slide, layout] + ([master] if layout._element.get("showMasterSp") != "0" else [])
    for owner in owners:
        for el in reversed(list(owner.shapes._spTree.iter(f"{P}sp"))):
            if el.find(f"./{P}nvSpPr/{P}nvPr/{P}ph") is not None or _is_line(el):
                continue
            b = _box(el)
            if b is None or not _contains(b, point):
                continue
            sppr = el.find(f"{P}spPr")
            if sppr is not None and sppr.find(f"{A}noFill") is not None:
                continue
            lum = _fill_luminance(sppr, scheme)
            ref = el.find(f"{P}style/{A}fillRef")
            if lum is None and ref is not None and ref.get("idx") != "0" and len(ref):
                rgb = _color_rgb(ref[0], scheme)
                lum = None if rgb is None else _luminance(rgb)
            if lum is not None:
                return lum < DARK
    prs = slide.part.package.presentation_part.presentation
    for owner in (slide, layout, master):
        bg = owner._element.find(f"{P}cSld/{P}bg")
        if bg is None:
            continue

        def sample(blip, part=owner.part):
            img = Image.open(io.BytesIO(part.related_part(blip.get(f"{R}embed")).blob)).convert("RGB")
            sx, sy = img.width / prs.slide_width, img.height / prs.slide_height
            x, y, cx, cy = box
            crop = img.crop((int(x * sx), int(y * sy), max(int((x + cx) * sx), int(x * sx) + 1),
                             max(int((y + cy) * sy), int(y * sy) + 1)))
            return _luminance(ImageStat.Stat(crop).mean[:3])

        pr, ref = bg.find(f"{P}bgPr"), bg.find(f"{P}bgRef")
        lum = _fill_luminance(pr, scheme, sample)
        if lum is None and ref is not None and len(ref):
            rgb = _color_rgb(ref[0], scheme)
            lum = None if rgb is None else _luminance(rgb)
        if lum is not None:
            return lum < DARK
    return False


def _kit_pictograms(slide, copies, heads):
    """Each element's icon on a kit slide: in place of the number badge that belongs to its
    field (the nearest badge whose nearest field it is), else left of the field's text, which
    moves right by the pictogram's width plus a gap."""
    live = [(sp, icon) for sp, icon in heads if any(sp is e for top in copies if top.getparent() is not None
                                                     for e in top.iter(f"{P}sp"))]
    pictures = []
    if not any(icon for _, icon in live):
        return pictures
    badges = [sp for top in copies if top.getparent() is not None for sp in top.iter(f"{P}sp")
              if _text(sp).strip() and BADGE.fullmatch(_text(sp).strip())]

    def dist(a, b):
        (ax, ay), (bx, by) = _center(_box(a)), _center(_box(b))
        return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5

    owner = {id(b): min(live, key=lambda h: dist(b, h[0]))[0] for b in badges} if live else {}
    for sp, icon in live:
        if not icon:
            continue
        mine = [b for b in badges if owner[id(b)] is sp]
        if mine:
            badge = min(mine, key=lambda b: dist(b, sp))
            x, y, cx, cy = _box(badge)
            para = _text_paras(badge)[0]
            text_pt = (_para_size(_text_paras(sp)[0]) or 1800) / 100  # the field's own first line
            size = max(min(cx, cy), text_pt * _pkg_size("cap_height") * BADGE_PICTOGRAM * EMU_PER_PT)
            bp = badge.find(f"{P}txBody/{A}bodyPr")
            lins = int(bp.get("lIns", 91440)) if bp is not None else 91440
            rins = int(bp.get("rIns", 91440)) if bp is not None else 91440
            ppr = para.find(f"{A}pPr")
            algn = "l" if ppr is None else ppr.get("algn", "l")
            left = (x + (cx - size) / 2 if algn == "ctr" else x + cx - rins - size if algn == "r" else x + lins)
            for d in [badge] + [d for top in copies for d in top.iter(f"{P}sp")
                                if d is not badge and _badge_part(d, (x, y, cx, cy))]:
                if d.getparent() is not None:
                    d.getparent().remove(d)
            pictures.append((sp, _add_pictogram(slide, icon, (left, y + (cy - size) / 2, size, size))))
        else:
            x, y, cx, cy = _box(sp)
            body = sp.find(f"{P}txBody")
            bp = body.find(f"{A}bodyPr")
            if bp is None:
                bp = etree_sub(body, "bodyPr", 0)
            lins = int(bp.get("lIns", 91440))
            tins, bins = int(bp.get("tIns", 45720)), int(bp.get("bIns", 45720))
            text_pt = (_para_size(_text_paras(sp)[0]) or 1800) / 100
            size = text_pt * 1.2 * EMU_PER_PT
            bp.set("lIns", str(int(lins + size + text_pt * ICON_GAP * EMU_PER_PT)))
            anchor = bp.get("anchor", "t")
            height = (_text_height(body, cx - int(bp.get("lIns")) - int(bp.get("rIns", 91440)),
                                   bp.get("wrap") == "none") or text_pt * 1.2) * EMU_PER_PT
            inner = cy - tins - bins
            top = y + tins + ((inner - height) / 2 if anchor == "ctr" else inner - height if anchor == "b" else 0)
            pictures.append((sp, _add_pictogram(slide, icon, (x + lins, max(top, y + tins), size, size))))
    return pictures


def _badge_part(sp, badge):
    """Whether a textless shape is drawn as part of a number badge (its circle, ground, fill or
    number field), so it goes with the badge: centred on the badge within a twentieth of its
    size, and each side between half and one and a half times the badge's. A line, a path or a
    face of a drawing that merely runs through the badge is thin, long or off centre and stays.
    The half admits a number field drawn inside the circle (a buoy with a number on a drawn marker)."""
    box = _box(sp)
    if _text(sp).strip() or box is None:
        return False
    (bx, by), (sx, sy) = _center(badge), _center(box)
    return (abs(sx - bx) <= badge[2] / 20 and abs(sy - by) <= badge[3] / 20
            and all(b / 2 <= side <= 1.5 * b for side, b in zip(box[2:], badge[2:])))


def etree_sub(parent, local, index):
    from lxml import etree
    el = etree.Element(f"{A}{local}")
    parent.insert(index, el)
    return el


# --- kit compositions ---------------------------------------------------------
#
# Almost every kit composition is drawn on a title-only layout: boxes,
# arrows, groups, connectors and pictograms, with the text in drawn text boxes. A slide
# whose layout has no content placeholder and that names `library: kit#slide` gets a
# copy of that drawing. Its text fields, in the kit's own order (`deck.py fields`), take
# the slide's elements: `text` fills a field, `detail` the field's second style (a shape
# whose last paragraph is set smaller) or else the next field, a list of details one
# paragraph each in the kit's own paragraph style, and `slot: n` jumps to
# field n. Every run keeps the kit's size, color and font; a text that does not fit its
# box at that size is refused. A field left unfilled leaves the slide with the drawing
# that belongs to it: its group, the frame it sat in, and the lines that touched it.

KIT_URI = "{7B3E2A10-5C4D-4F6E-8A9B-0C1D2E3F4A5B}"  # a:ext on a copied shape: where it came from
KIT_NS = "urn:brokkr:kit"
# kits.furniture: the name prefixes of a kit's own shapes (its note, sample sticker and
# navigation) that never come along.
BADGE = re.compile(r"0?\d")  # a one-digit number is the drawing's numbering, not a field
SHAPE_TAGS = ("sp", "grpSp", "cxnSp", "pic", "graphicFrame")
RECT_GEOMETRIES = {"rect", "roundRect", "snip1Rect", "snip2SameRect", "round1Rect", "round2SameRect",
                   "flowChartProcess", "flowChartAlternateProcess", "wedgeRectCallout"}
NARROW_TEXT = 0.75  # the share of the width a hexagon, chevron or freeform leaves for text
TOUCH = 91440  # 0.1 in: a line ending this close to a removed box belonged to it


def _local(el):
    return el.tag.split("}")[-1] if isinstance(el.tag, str) else ""


def _cnvpr(el):
    """An element's own cNvPr (the first in document order)."""
    return next(el.iter(f"{P}cNvPr"), None)


def _text(el):
    return "".join(t.text or "" for t in el.iter(f"{A}t"))


def kit_source(kit):
    """The pptx a library entry's kit name points at, in the package's kits_dir."""
    dirs = package().paths("kits_dir")
    for base in dirs:
        path = base / f"{kit}.pptx"
        if path.exists():
            return path
    raise FileNotFoundError(f"kit {kit!r} not found under {', '.join(map(str, dirs))} (paths.kits_dir)")


@lru_cache(maxsize=None)
def _kit_deck(path):
    from pptx import Presentation
    return Presentation(path)


def _kit_slide(ref):
    m = KIT_REF.match(ref) if isinstance(ref, str) else None
    if not m:
        raise DeckError(f"{ref!r} names no kit slide; give KIT#SLIDE, the slide counted from 1")
    kit, n = m.group(1), int(m.group(2))
    slides = _kit_deck(str(kit_source(kit))).slides
    if n > len(slides):
        raise DeckError(f"{ref!r}: kit {kit!r} has {len(slides)} slides")
    return slides[n - 1]


def _kit_drawing(slide):
    """The kit slide's drawn shapes at the top level: no placeholder and no kit furniture."""
    out = []
    for el in slide.shapes._spTree:
        if _local(el) not in SHAPE_TAGS or el.find(f"./*/{P}nvPr/{P}ph") is not None:
            continue
        if _cnvpr(el).get("name", "").split(" ")[0] in package().get("kits.furniture"):
            continue
        out.append(el)
    return out


def _text_paras(sp):
    body = sp.find(f"{P}txBody")
    return [] if body is None else [p for p in body.findall(f"{A}p") if _text(p).strip()]


def _is_field(sp):
    paras = _text_paras(sp)
    return (_local(sp) == "sp" and bool(paras)
            and not BADGE.fullmatch(" ".join(_text(p).strip() for p in paras)))


def _para_size(p):
    sizes = [int(r.get("sz")) for r in p.iter(f"{A}rPr", f"{A}endParaRPr") if r.get("sz")]
    return max(sizes) if sizes else None


def _styles(sp):
    """(first paragraph, second style or None): a shape whose last paragraph has another size
    holds a text and its detail."""
    paras = _text_paras(sp)
    first, last = paras[0], paras[-1]
    return first, (last if len(paras) > 1 and _para_size(last) != _para_size(first) else None)


def _fields(elements):
    return [sp for el in elements for sp in el.iter(f"{P}sp") if _is_field(sp)]


def _kit_slots(kslide):
    """The placeholders a kit composition writes in besides its drawing, such as the dark
    panel of a layout with a side panel, by idx in reading order. On the slide they are
    the fields after the drawn ones, reached with `slot`."""
    skip = {"TITLE", "CENTER_TITLE", "FOOTER", "SLIDE_NUMBER", "DATE", "PICTURE"}
    phs = [ph for ph in kslide.placeholders if _ph_kind(ph) not in skip and ph.placeholder_format.idx not in _line_idx()
           and ph.has_text_frame and ph.text_frame.text.strip()]
    return [ph.placeholder_format.idx for ph in sorted(phs, key=lambda ph: (ph.top, ph.left))]


def kit_fields(ref):
    """The text fields of a kit composition in fill order: what the slide's elements fill.
    The drawn fields come first, then the placeholders the kit writes in (part "placeholder")."""
    out = []
    for top in _kit_drawing(_kit_slide(ref)):
        for sp in _fields([top]):
            first, second = _styles(sp)
            out.append({"n": len(out) + 1, "part": _cnvpr(top).get("name"), "name": _cnvpr(sp).get("name"),
                        "text": _text(first).strip() if second is not None
                        else " ".join(_text(q).strip() for q in _text_paras(sp)),
                        "size": (_para_size(first) or 0) / 100,
                        "detail": None if second is None else _text(second).strip(),
                        "detail_size": None if second is None else (_para_size(second) or 0) / 100})
    kslide = _kit_slide(ref)
    phs = {ph.placeholder_format.idx: ph for ph in kslide.placeholders}
    for idx in _kit_slots(kslide):
        ph = phs[idx]
        out.append({"n": len(out) + 1, "part": "placeholder", "name": ph.name,
                    "text": " ".join(p.text.strip() for p in ph.text_frame.paragraphs if p.text.strip()),
                    "size": (placeholder_size(ph, 1) or 0) / 100, "detail": None, "detail_size": None})
    return out


def _kit_layout_matches(ref, layout, where):
    kit_layout = _kit_slide(ref).slide_layout.name
    if kit_layout != layout.name:
        raise DeckError(f"{where}: the kit composition {ref} is drawn on {kit_layout!r}, the slide is on "
                        f"{layout.name!r}; give layout: {kit_layout!r}")


def _set_text(sp, paragraphs, lang):
    """Replace a field's text: each (text, template paragraph) keeps the template's paragraph
    and run properties, so size, color and font stay the kit's."""
    from lxml import etree
    body = sp.find(f"{P}txBody")
    new = []
    for text, template in paragraphs:
        p = copy.deepcopy(template)
        run = next((c for c in p if _local(c) in ("r", "fld")), None)
        rpr = None if run is None else run.find(f"{A}rPr")
        end = p.find(f"{A}endParaRPr")
        for c in list(p):
            if _local(c) != "pPr":
                p.remove(c)
        r = etree.SubElement(p, f"{A}r")
        rpr = copy.deepcopy(rpr) if rpr is not None else etree.Element(f"{A}rPr")
        rpr.set("lang", lang)
        r.append(rpr)
        etree.SubElement(r, f"{A}t").text = text
        if end is not None:
            p.append(end)
        new.append(p)
    for p in body.findall(f"{A}p"):
        body.remove(p)
    body.extend(new)


def _xfrm(el):
    for path in (f"./{P}spPr/{A}xfrm", f"./{P}grpSpPr/{A}xfrm", f"./{P}xfrm"):
        x = el.find(path)
        if x is not None:
            return x
    return None


def _box(el):
    """(x, y, cx, cy) of an element in slide coordinates, through its groups' transforms."""
    xf = _xfrm(el)
    if xf is None or xf.find(f"{A}off") is None:
        return None
    off, ext = xf.find(f"{A}off"), xf.find(f"{A}ext")
    x, y, cx, cy = (int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy")))
    for g in el.iterancestors(f"{P}grpSp"):
        gx = _xfrm(g)
        if gx is None or gx.find(f"{A}chOff") is None:
            continue
        o, e, co, ce = (gx.find(f"{A}{k}") for k in ("off", "ext", "chOff", "chExt"))
        sx = int(e.get("cx")) / int(ce.get("cx")) if int(ce.get("cx")) else 1.0
        sy = int(e.get("cy")) / int(ce.get("cy")) if int(ce.get("cy")) else 1.0
        x, y = int(o.get("x")) + (x - int(co.get("x"))) * sx, int(o.get("y")) + (y - int(co.get("y"))) * sy
        cx, cy = cx * sx, cy * sy
    return x, y, cx, cy


def _contains(box, point, pad=0):
    x, y, cx, cy = box
    return x - pad <= point[0] <= x + cx + pad and y - pad <= point[1] <= y + cy + pad


def _center(box):
    return box[0] + box[2] / 2, box[1] + box[3] / 2


def _is_line(el):
    geom = el.find(f"./{P}spPr/{A}prstGeom")
    return _local(el) == "cxnSp" or (geom is not None and (geom.get("prst") == "line"
                                                           or geom.get("prst", "").endswith("Connector1")))


def _ends(el):
    x, y, cx, cy = _box(el)
    xf = _xfrm(el)
    fx, fy = xf.get("flipH") == "1", xf.get("flipV") == "1"
    return (x + (cx if fx else 0), y + (cy if fy else 0)), (x + (0 if fx else cx), y + (0 if fy else cy))


def _orphans(copies, fields, kept):
    """The shapes that leave with the fields not in `kept`: those fields, the groups and
    frames that hold only such fields, and the lines that touch any of them."""
    centers = {id(sp): _center(_box(sp)) for sp in fields}
    # lxml hands out a new proxy for a node nobody holds, so keep the elements, not their id()
    groups = [(g, [sp for sp in fields if g in sp.iterancestors()]) for top in copies
              for g in top.iter(f"{P}grpSp")]
    drawings = [el for top in copies for el in top.iter(*(f"{P}{t}" for t in SHAPE_TAGS))
                if not _fields([el]) and not _is_line(el)]
    framed = [(d, [sp for sp in fields if _contains(_box(d), centers[id(sp)])])
              for d in drawings if _box(d) is not None]
    gone = [sp for sp in fields if not any(sp is k for k in kept)]
    for el, holds in list(reversed(groups)) + framed:
        if holds and not any(sp is k for sp in holds for k in kept):
            gone.append(el)
    boxes = [b for b in map(_box, gone) if b is not None]
    for top in copies:
        for el in [e for e in top.iter(f"{P}cxnSp", f"{P}sp") if _is_line(e)]:
            if any(_contains(b, end, TOUCH) for end in _ends(el) for b in boxes):
                gone.append(el)
    return gone


def _prune(copies, fields, filled):
    """Remove the unfilled fields and the drawing that belongs only to them."""
    for el in _orphans(copies, fields, list(filled)):
        if el.getparent() is not None:
            el.getparent().remove(el)


SHARED_PARTS = ("image/", "audio/", "video/")  # media the deck may hold once for every slide that shows it


def _relink(el, kit_part, slide_part, shared):
    """Carry the relationships a copied shape points at (pictures, charts) into the deck."""
    for node in el.iter():
        for key, rid in list(node.attrib.items()):
            if not key.startswith(R):
                continue
            rel = kit_part.rels.get(rid)
            if rel is None:
                del node.attrib[key]
                continue
            node.set(key, _carry(rel, slide_part, shared))


def _carry(rel, owner, shared):
    """The rId in `owner` for a copy of a kit relationship's target. A copy is keyed by the kit's
    part itself, not its name (two kits both have an image9.png). Media is copied once per deck;
    any other part (a chart) once per slide, with every relationship of its own (its workbook),
    as the part class python-pptx gives it on reading, so a chart's data can be replaced."""
    from lxml import etree
    from pptx.opc.package import Part, PartFactory, XmlPart
    from pptx.oxml import parse_xml
    if rel.is_external:
        return owner.relate_to(rel.target_ref, rel.reltype, is_external=True)
    src = rel.target_part
    share = src.content_type.startswith(SHARED_PARTS)
    if share and src in shared:
        return owner.relate_to(shared[src], rel.reltype)
    tmpl = re.sub(r"\d*(?=\.\w+$)", "%d", str(src.partname), count=1)
    part = (Part if share else PartFactory)(owner.package.next_partname(tmpl), src.content_type, owner.package,
                                            src.blob)
    if share:
        shared[src] = part
    rid = owner.relate_to(part, rel.reltype)  # reachable before its own parts take their names
    if len(src.rels):
        ids = {r: _carry(sub, part, shared) for r, sub in src.rels.items()}
        root = _xml(src.blob)
        for node in root.iter():
            for key, value in list(node.attrib.items()):
                if key.startswith(R):
                    if value in ids:
                        node.set(key, ids[value])
                    else:
                        del node.attrib[key]
        blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        if isinstance(part, XmlPart):
            part._element = parse_xml(blob)
        else:
            part._blob = blob
    return rid


def _mark(sp, ref, sid):
    from lxml import etree
    cnv = _cnvpr(sp)
    lst = cnv.find(f"{A}extLst")
    if lst is None:
        lst = etree.SubElement(cnv, f"{A}extLst")
    ext = etree.SubElement(lst, f"{A}ext")
    ext.set("uri", KIT_URI)
    mark = etree.SubElement(ext, f"{{{KIT_NS}}}kit", nsmap={"bk": KIT_NS})
    mark.set("ref", ref)
    mark.set("id", sid)


def _fill_kit(slide, s, where, lang, skip=()):
    """Copy the kit's drawing and fill its fields from the elements, all but those in `skip`
    (the elements for the kit's placeholders). Returns the shapes each click fades in."""
    ref = s["library"]
    kslide = _kit_slide(ref)
    drawing = _kit_drawing(kslide)
    for el in drawing:
        frames = [el] if _local(el) == "graphicFrame" else list(el.iter(f"{P}graphicFrame"))
        if any(_text(f).strip() for f in frames):
            raise DeckError(f"{where}: the kit composition {ref} holds a table; deck.py fills no table, "
                            f"choose another composition")
    copies = [copy.deepcopy(el) for el in drawing]
    tree = slide.shapes._spTree
    for el in copies:
        tree.append(el)
    fields = _fields(copies)
    if fields and not s["elements"]:
        raise DeckError(f"{where}: the kit composition {ref} has {len(fields)} text fields and the slide "
                        f"fills none, so it would render blank; give its elements (deck.py fields {ref})")
    filled, k, heads, own = {}, 0, {}, {}
    kslots = _kit_slots(kslide)

    def take(n, i, what):
        if n >= len(fields):
            after = (f"; its placeholder{'s' if len(kslots) > 1 else ''} after them take{'' if len(kslots) > 1 else 's'} "
                     f"slot: {len(fields) + 1}" + (f" to {len(fields) + len(kslots)}" if len(kslots) > 1 else "")
                     if kslots else "")
            raise DeckError(f"{where}, element {i}: the kit composition {ref} has {len(fields)} text fields, "
                            f"none left for {what!r}{after} (deck.py fields {ref})")
        if fields[n] in filled:
            raise DeckError(f"{where}, element {i}: field {n + 1} of {ref} is filled twice")
        return fields[n]

    for i, el in enumerate(s["elements"], 1):
        if i in skip:
            continue
        if el["level"] != 1:
            raise DeckError(f"{where}, element {i}: a level means nothing in a kit composition; the kit's "
                            f"field sets the style, so leave level out")
        if el["code"]:
            raise DeckError(f"{where}, element {i}: code means nothing on a kit field; the kit's field sets the "
                            f"style, so give the code a content slide of its own")
        if el["emphasis"]:
            raise DeckError(f"{where}, element {i}: emphasis means nothing in a kit composition; the kit's field "
                            f"sets the style, so leave emphasis out")
        if el["slot_given"]:
            k = el["slot"] - 1
        sp = take(k, i, el["text"])
        heads[i] = (sp, el["icon"])
        own[i] = [sp]
        first, second = _styles(sp)
        filled[sp] = [(el["text"], first)]
        k += 1
        if el["detail"]:
            if second is not None:
                filled[sp] += [(d, second) for d in el["detail"]]
            else:  # the next field, its n-th paragraph styling the n-th line (the last one the rest)
                nxt = take(k, i, el["detail"][0])
                styles = _text_paras(nxt)
                filled[nxt] = [(d, styles[min(j, len(styles) - 1)]) for j, d in enumerate(el["detail"])]
                own[i].append(nxt)
                k += 1
    for sp, paragraphs in filled.items():
        _set_text(sp, paragraphs, lang)
    _prune(copies, fields, filled)
    live = list(filled)
    clicked = {i: _orphans(copies, live, [f for f in live if not any(f is o for o in own[i])])
               for i, el in enumerate(s["elements"], 1) if el["click"] and i not in skip}
    for el in copies:
        for h in list(el.iter(f"{A}hlinkClick", f"{A}hlinkHover", f"{A}hlinkMouseOver")):
            h.getparent().remove(h)
        for sp in el.iter(f"{P}sp"):
            if _text(sp).strip():
                _mark(sp, ref, _cnvpr(sp).get("id"))
    taken = [int(c.get("id")) for c in tree.iter(f"{P}cNvPr")
             if not any(c in el.iter() for el in copies) and c.get("id", "").isdigit()]
    next_id = max(taken + [1]) + 1
    for el in copies:
        if el.getparent() is None:
            continue
        for c in el.iter(f"{P}cNvPr"):
            c.set("id", str(next_id))
            next_id += 1
        _relink(el, kslide.part, slide.part, slide.part.package.__dict__.setdefault("_kit_parts", {}))
    pictures = _kit_pictograms(slide, copies, list(heads.values()))
    steps = {}
    for i, shapes in clicked.items():
        shapes += [pic for sp, pic in pictures if sp is heads[i][0]]
        steps[i] = [(el, None) for el in _whole_shapes(tree, shapes, f"{where}, element {i}")]
    return steps


def _whole_shapes(tree, shapes, where):
    """The shapes a click fades in, as the top-level shapes of the slide that carry them:
    PowerPoint builds a whole shape or group, never a shape inside a group."""
    out = []
    for el in shapes:
        if not any(a is tree for a in el.iterancestors()):
            continue  # gone: a badge the pictogram replaced
        top = el
        while top.getparent() is not tree:
            top = top.getparent()
        if top is not el and not any(top is o for o in shapes):
            raise DeckError(f"{where}: its field sits in the group {_cnvpr(top).get('name')!r} with other "
                            f"fields, and PowerPoint builds only whole groups; leave click out here")
        if top is el and not any(el is o for o in out):
            out.append(el)
    return out


def _kit_original(shape):
    """The kit shape a copied shape came from, or None when it carries no kit mark."""
    cnv = _cnvpr(shape._element)
    ext = None if cnv is None else next((e for e in cnv.iter(f"{A}ext") if e.get("uri") == KIT_URI), None)
    mark = None if ext is None else ext.find(f"{{{KIT_NS}}}kit")
    if mark is None:
        return None
    if mark.get("ref") not in library():  # a mark is the deck's own text; open no file it names
        return False
    try:
        tree = _kit_slide(mark.get("ref")).shapes._spTree
    except (FileNotFoundError, IndexError, ValueError):
        return False
    return next((sp for sp in tree.iter(f"{P}sp") if _cnvpr(sp).get("id") == mark.get("id")), False)


def _spacing(ppr, tag):
    pts = None if ppr is None else ppr.find(f"{A}{tag}/{A}spcPts")
    return 0.0 if pts is None else int(pts.get("val")) / 100


def _visible(sp):
    """True when a shape draws a box of its own (a fill or an outline): its text stays inside it."""
    sppr = sp.find(f"{P}spPr")
    if sppr is None:
        return False
    if any(sppr.find(f"{A}{f}") is not None for f in ("solidFill", "gradFill", "blipFill", "pattFill")):
        return True
    ln = sppr.find(f"{A}ln")
    return ln is not None and ln.find(f"{A}noFill") is None and len(ln)


def _overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _inside(inner, outer, pad):
    return (outer[0] - pad <= inner[0] and inner[0] + inner[2] <= outer[0] + outer[2] + pad
            and outer[1] - pad <= inner[1] and inner[1] + inner[3] <= outer[1] + outer[3] + pad)


def _text_height(body, width, nowrap):
    """Points a text body needs at its own sizes in a box `width` EMU wide; None when a
    no-wrap body would break a line."""
    total, after = 0.0, 0.0
    for i, p in enumerate(body.findall(f"{A}p")):
        ppr = p.find(f"{A}pPr")
        size = (_para_size(p) or 1800) / 100
        margin = int(ppr.get("marL", 0)) if ppr is not None else 0
        lines = _lines(_text(p), size, (width - margin) / EMU_PER_PT)
        if nowrap and lines > 1:
            return None
        kind, value = (None if ppr is None else _line_spacing(ppr)) or ("pct", 1.0)
        total += lines * (value if kind == "pts" else size * 1.2 * value)
        if i:
            total += after + _spacing(ppr, "spcBef")
        after = _spacing(ppr, "spcAft")
    return total


PILL_ADJ = 50000  # a roundRect's adjust value at which its ends are half circles: a pill
ROUND_TEXT = 1 - math.cos(math.pi / 4)  # the share of a rounded corner's radius its text keeps off the edge


def _is_pill(sp):
    """True when the shape is a badge, tag or chip the builder drew as a pill (builder.shapes.PILL_URI): a fully
    rounded rectangle wider than high. A square one is a disc (a number badge), which the kit box check measures
    like any other; a card or a panel rounded as far is no pill."""
    from .builder.shapes import PILL_URI
    lst = _cnvpr(sp).find(f"{A}extLst")
    if lst is None or not any(e.get("uri") == PILL_URI for e in lst.findall(f"{A}ext")):
        return False
    geom = sp.find(f"{P}spPr/{A}prstGeom")
    box = _box(sp)
    if geom is None or geom.get("prst") != "roundRect" or box is None or box[2] <= box[3]:
        return False
    gd = geom.find(f"{A}avLst/{A}gd")
    val = re.fullmatch(r"val (\d+)", gd.get("fmla", "")) if gd is not None else None
    return val is not None and int(val.group(1)) >= PILL_ADJ


def pill_text_fits_width(text, size_pt, cx, cy, insets=2 * 91440):
    """True when TEXT at SIZE_PT stays on one line in a pill CX by CY EMU: the text of a fully rounded rectangle
    keeps ROUND_TEXT of its ends' radius (half the shorter side) off each end, and INSETS besides."""
    width = cx - 2 * ROUND_TEXT * min(cx, cy) / 2 - insets
    return width > 0 and _lines(text, size_pt, width / EMU_PER_PT) == 1


def pill_wraps(shape):
    """True when a paragraph of the pill SHAPE would break onto a second line."""
    sp = shape._element
    bp = sp.find(f"{P}txBody/{A}bodyPr")
    insets = sum(int(bp.get(k, 91440)) if bp is not None else 91440 for k in ("lIns", "rIns"))
    return any(_text(p).strip() and not pill_text_fits_width(_text(p), (_para_size(p) or 1800) / 100, shape.width,
                                                             shape.height, insets)
               for p in sp.findall(f"{P}txBody/{A}p"))


def kit_text_fits(shape, original=None):
    """True when a drawn text box holds its text at its own sizes (5% slack).

    A text that needs no more height than the kit's own text in that box (`original`, the
    kit shape) fits: the kit's design is the proof, even where the line model measures its
    sample a hair taller than the box. A shape that draws a box (a fill or an outline) must
    hold the text in that box. A bare text box may grow away from its anchor, as long as
    the grown box stays inside every shape it sat in, runs into no other text and stays
    above the footer."""
    sp = shape._element
    body = sp.find(f"{P}txBody")
    bp = body.find(f"{A}bodyPr")

    def inset(name, default):
        return int(bp.get(name, default)) if bp is not None else default

    width = shape.width - inset("lIns", 91440) - inset("rIns", 91440)
    height = (shape.height - inset("tIns", 45720) - inset("bIns", 45720)) / EMU_PER_PT
    prst = sp.find(f"{P}spPr/{A}prstGeom")
    rect = sp.find(f"{P}spPr/{A}custGeom/{A}rect")
    full = (prst is not None and prst.get("prst") in RECT_GEOMETRIES) or (
        rect is not None and (rect.get("l"), rect.get("t"), rect.get("r"), rect.get("b")) == ("l", "t", "r", "b"))
    if not full:
        width *= NARROW_TEXT
    nowrap = bp is not None and bp.get("wrap") == "none"
    total = _text_height(body, width, nowrap)
    if total is None:
        return False
    if total <= height * 1.05:
        return True
    kit_body = None if original is None else original.find(f"{P}txBody")
    if kit_body is not None and total <= (_text_height(kit_body, width, nowrap) or 0.0):
        return True
    if _visible(sp):
        return False
    box = _box(sp)
    grow = (total - height) * EMU_PER_PT
    anchor = "t" if bp is None else bp.get("anchor", "t")
    top = box[1] - (grow if anchor == "b" else grow / 2 if anchor == "ctr" else 0)
    grown = (box[0], top, box[2], box[3] + grow)
    tree = next(sp.iterancestors(f"{P}spTree"))
    _, bottom = _limits(shape) if shape.is_placeholder else (0, min(
        [f.top for f in shape.part.slide_layout.placeholders if _ph_kind(f) == "FOOTER"]
        + [shape.part.package.presentation_part.presentation.slide_height]))
    if grown[1] < 0 or grown[1] + grown[3] > bottom:
        return False
    for other in tree.iter(f"{P}sp", f"{P}pic"):
        b = None if other is sp else _box(other)
        if b is None or _is_line(other):
            continue
        if _inside(box, b, 0) and b[2] * b[3] > box[2] * box[3] and not _inside(grown, b, TOUCH / 2):
            return False  # it would grow out of the card it sits in
        if _text(other).strip() and not _overlap(box, b) and _overlap(grown, b):
            return False  # it would run into other text
    return True


def _drop_example_slides(prs):
    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids):
        prs.part.drop_rel(sld_id.rId)
        sld_ids.remove(sld_id)
    root = prs.part._element
    for ext in root.iter(f"{P}ext"):  # sections point at the dropped slides
        if any(el.tag.endswith("}sectionLst") for el in ext):
            ext.getparent().remove(ext)
    for csl in root.findall(f"{P}custShowLst"):
        root.remove(csl)


def _app_properties(prs):
    """docProps/app.xml still counts and names the master's example slides; count the built ones."""
    from lxml import etree
    for part in prs.part.package.iter_parts():
        if str(part.partname) != "/docProps/app.xml":
            continue
        root = _xml(part.blob)
        ns = root.tag[:-len("Properties")]
        for name in ("Words", "Paragraphs", "HeadingPairs", "TitlesOfParts"):  # optional, stale
            for el in root.findall(ns + name):
                root.remove(el)
        counts = {"Slides": len(prs.slides), "Notes": sum(s.has_notes_slide for s in prs.slides),
                  "HiddenSlides": 0}
        for name, value in counts.items():
            el = root.find(ns + name)
            if el is not None:
                el.text = str(value)
        part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def build_pptx(deck: Path, out: Path) -> None:
    """Build OUT from the deck source on the package's master; refuse what leaves the template."""
    from pptx import Presentation
    deck, out = Path(deck), Path(out)
    data = validate(read_source(deck))
    for n, s in enumerate(data["slides"], 1):
        if s["picture"]:
            s["picture"]["file"] = _picture_file(deck.parent, s["picture"], f"slide {n}")
    master = package().path("master")
    if not master.exists():
        raise FileNotFoundError(f"the package's master not found at {master} (paths.master)")
    prs = Presentation(str(master))
    _drop_example_slides(prs)
    layouts = {l.name: l for l in prs.slide_masters[0].slide_layouts}
    for n, s in enumerate(data["slides"], 1):
        _fill(prs, s, layouts[s["layout"]], n, data)
    cp = prs.core_properties
    cp.title, cp.language, cp.category = data["title"], LANGUAGES[data["language"]], data["mode"]
    _app_properties(prs)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    problems = check_pptx(out)
    if problems:
        out.unlink()
        raise DeckError("the deck leaves the template:\n" + "\n".join(problems))


# --- the check ----------------------------------------------------------------

def _chain(ph, include_self):
    """The shape elements a placeholder inherits from, nearest first, then the master style."""
    chain = [ph._element] if include_self else []
    base = getattr(ph, "_base_placeholder", None)
    while base is not None:
        chain.append(base._element)
        base = getattr(base, "_base_placeholder", None)
    return chain


def _master_style(ph):
    tx = ph.part.slide_layout.slide_master._element.find(f"{P}txStyles")
    kind = _ph_kind(ph)
    name = ("titleStyle" if kind in ("TITLE", "CENTER_TITLE")
            else "otherStyle" if kind in ("FOOTER", "SLIDE_NUMBER", "DATE") else "bodyStyle")
    return None if tx is None else tx.find(f"{P}{name}")


def _level_value(ph, level, get, include_self=False):
    tag = f"lvl{level + 1}pPr"
    for sp in _chain(ph, include_self):
        lvl = sp.find(f"{P}txBody/{A}lstStyle/{A}{tag}")
        v = None if lvl is None else get(lvl)
        if v is not None:
            return v
    style = _master_style(ph)
    lvl = None if style is None else style.find(f"{A}{tag}")
    return None if lvl is None else get(lvl)


def _size(lvl):
    d = lvl.find(f"{A}defRPr")
    return None if d is None or d.get("sz") is None else int(d.get("sz"))


def _line_spacing(lvl):
    """("pts", exact line height) or ("pct", factor of single spacing)."""
    pts = lvl.find(f"{A}lnSpc/{A}spcPts")
    if pts is not None:
        return ("pts", int(pts.get("val")) / 100)
    pct = lvl.find(f"{A}lnSpc/{A}spcPct")
    return None if pct is None else ("pct", int(pct.get("val")) / 100000)


def _space_before(lvl):
    pts = lvl.find(f"{A}spcBef/{A}spcPts")
    return None if pts is None else int(pts.get("val")) / 100


def _margin(lvl):
    return None if lvl.get("marL") is None else int(lvl.get("marL"))


def _body_attr(ph, name, default):
    for sp in _chain(ph, True):
        bp = sp.find(f"{P}txBody/{A}bodyPr")
        if bp is not None and bp.get(name) is not None:
            return bp.get(name)
    return default


def _autofit(ph):
    """The nearest autofit rule in the chain: noAutofit, normAutofit, spAutoFit or None."""
    for sp in _chain(ph, True):
        bp = sp.find(f"{P}txBody/{A}bodyPr")
        for child in [] if bp is None else bp:
            name = child.tag.split("}")[-1]
            if name in ("noAutofit", "normAutofit", "spAutoFit"):
                return name
    return None


def _nearest_size(ph, level, include_self):
    """The size of this level; a level the chain leaves out takes the nearest defined one."""
    for d in range(9):
        found = [v for lv in {level - d, level + d} if 0 <= lv <= 8
                 for v in [_level_value(ph, lv, _size, include_self)] if v is not None]
        if found:
            return max(found)
    return None


def placeholder_size(ph, level):
    """The size in hundredths of a point the layout and master give this level, or None."""
    return _nearest_size(ph, level, False)


def _em(c, fixed=None):
    """The width of a character in em: the package's sizes.char_em when it gives one (fixed-width
    type), else the table of character classes."""
    if fixed is not None:
        return fixed
    if c in " .,:;!|'iIl()[]":
        return 0.28
    if c in "mwMW":
        return 0.85
    if c.isupper() or c.isdigit():
        return 0.64
    return 0.52


def _lines(text, size_pt, width_pt):
    """Greedy word wrap with a conservative per-character width; a line break starts a line.

    With sizes.char_em every character and the gap between words are that many em wide."""
    parts = re.split(r"[\v\n\u2028]", text)
    if len(parts) > 1:
        return sum(_lines(part, size_pt, width_pt) for part in parts)
    if not text:
        return 1
    fixed = package().get("sizes.char_em", None)
    gap_em = 0.28 if fixed is None else fixed
    lines, used = 1, 0.0
    for word in text.split(" "):
        w = sum(_em(c, fixed) for c in word) * size_pt
        gap = gap_em * size_pt if used else 0.0
        if used and used + gap + w > width_pt:
            lines, used, gap = lines + 1, 0.0, 0.0
        used += gap + w
        while used > width_pt:  # a word longer than the line breaks inside
            lines, used = lines + 1, used - width_pt
    return lines


def _limits(ph):
    """(top, bottom) in EMU a growing box must stay in: the slide, and above the footer."""
    height = ph.part.package.presentation_part.presentation.slide_height
    footers = [f.top for f in ph.part.slide_layout.placeholders
               if _ph_kind(f) == "FOOTER" and f.top > ph.top]
    return 0, min(footers + [height])


def _insets(ph):
    return {k: int(_body_attr(ph, k, d)) for k, d in
            (("lIns", 91440), ("rIns", 91440), ("tIns", 45720), ("bIns", 45720))}


def _text_total(ph):
    """Points the placeholder's text needs at the template's sizes; None when a size is missing.
    A paragraph's own margin and line spacing (a picture bullet, a display number) count."""
    ins = _insets(ph)
    width = ph.width - ins["lIns"] - ins["rIns"]
    nowrap = _body_attr(ph, "wrap", "square") == "none"
    total = 0.0
    for i, p in enumerate(ph.text_frame.paragraphs):
        level, own = p.level, p._p.pPr
        sizes = [int(r._r.rPr.get("sz")) for r in p.runs if r._r.rPr is not None and r._r.rPr.get("sz")]
        size = max(sizes) if sizes else _nearest_size(ph, level, True)
        if size is None:
            return None
        size /= 100
        margin = (int(own.get("marL")) if own is not None and own.get("marL") is not None
                  else _level_value(ph, level, _margin, True) or 0)
        lines = 1 if nowrap else _lines(p.text, size, (width - margin) / EMU_PER_PT)
        kind, value = ((_line_spacing(own) if own is not None else None)
                       or _level_value(ph, level, _line_spacing, True) or ("pct", 1.0))
        total += lines * (value if kind == "pts" else size * 1.2 * value)
        if i:
            total += _level_value(ph, level, _space_before, True) or 0
    return total


def text_fits(ph):
    """True when the text fits the placeholder at the template's own sizes (5% slack).

    A box the template lets grow with its text (spAutoFit) fits while the grown box stays
    on the slide and above the footer; it grows away from its anchor edge."""
    ins = _insets(ph)
    height = (ph.height - ins["tIns"] - ins["bIns"]) / EMU_PER_PT
    total = _text_total(ph)
    if total is None:
        return False
    if _autofit(ph) != "spAutoFit":
        return total <= height * 1.05
    grown = max(ph.height, total * EMU_PER_PT + ins["tIns"] + ins["bIns"])
    anchor = _body_attr(ph, "anchor", "t")
    top, bottom = ph.top, ph.top + ph.height
    if anchor == "b":
        top = bottom - grown
    elif anchor == "ctr":
        top, bottom = (top + bottom - grown) / 2, (top + bottom + grown) / 2
    else:
        bottom = top + grown
    low, high = _limits(ph)
    slack = 0.05 * (ph.height - ins["tIns"] - ins["bIns"])
    return top >= low - slack and bottom <= high + slack


def _theme_colors(prs):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    theme = _xml(prs.slide_masters[0].part.part_related_by(RT.THEME).blob)
    scheme = theme.find(f".//{A}clrScheme")
    out = {}
    for el in scheme:
        c = el[0]
        out[el.tag.split("}")[1]] = "#" + (c.get("val") if c.tag.endswith("srgbClr") else c.get("lastClr", "")).upper()
    return out


def _text_bodies(shapes):
    """(shape, its txBody elements) for every shape with text: inside groups, and table cells."""
    from pptx.shapes.group import GroupShape
    for shape in shapes:
        if isinstance(shape, GroupShape):
            yield from _text_bodies(shape.shapes)
        elif getattr(shape, "has_table", False):
            yield shape, list(shape._element.iter(f"{A}txBody"))
        elif shape.has_text_frame:
            yield shape, [shape.text_frame._txBody]


def _template_floor(prs):
    """The smallest size the master and its layouts give any placeholder level: the floor
    for text that has no placeholder of its own."""
    master = prs.slide_masters[0]
    roots = [master._element.find(f"{P}txStyles")]
    roots += [ph._element for owner in [master, *master.slide_layouts] for ph in owner.placeholders]
    sizes = [int(d.get("sz")) for r in roots if r is not None for d in r.iter(f"{A}defRPr") if d.get("sz")]
    return min(sizes) if sizes else None


def _levels_of(el, body):
    """The paragraph levels a size element applies to."""
    parent = el.getparent()
    name = parent.tag[len(A):] if parent.tag.startswith(A) else ""
    if re.fullmatch(r"lvl\dpPr", name):
        return {int(name[3]) - 1}
    if name == "defPPr":  # the default of every level its list style leaves out
        own = {int(c.tag[len(A) + 3]) - 1 for c in parent.getparent() if re.fullmatch(r"lvl\dpPr", c.tag[len(A):])}
        used = {int(ppr.get("lvl", 0)) for ppr in body.iter(f"{A}pPr")} | {0}
        return used - own
    p = next(el.iterancestors(f"{A}p"), None)
    ppr = None if p is None else p.find(f"{A}pPr")
    return {int(ppr.get("lvl", 0)) if ppr is not None else 0}


def _body_problems(where, shape, body, floor):
    problems = []
    for fit in body.iter(f"{A}normAutofit"):
        if fit.attrib:
            problems.append(f"{where}: {shape.name!r} shrinks its text (normAutofit {' '.join(sorted(fit.attrib))})")
    for el in body.iter(f"{A}rPr", f"{A}defRPr", f"{A}endParaRPr"):
        if el.get("sz") is None:
            continue
        sz = int(el.get("sz"))
        for level in sorted(_levels_of(el, body)):
            least = placeholder_size(shape, level) if shape.is_placeholder else floor
            what = "its placeholder's" if shape.is_placeholder else "its kit's or the template's smallest"
            if least is None:
                problems.append(f"{where}: the template gives {shape.name!r} no size at level {level + 1}")
            elif sz < least:
                problems.append(f"{where}: {shape.name!r} has a run of {sz / 100:g} pt, "
                                f"below {what} {least / 100:g} pt")
    return problems


def _open_pptx(path):
    """The presentation at `path`; a file that is no pptx is refused by its path in one line."""
    import zipfile

    from lxml import etree
    from pptx import Presentation
    from pptx.exc import PackageNotFoundError
    if not Path(path).is_file():
        raise FileNotFoundError(f"{path}: no such file")
    try:
        return Presentation(str(path))
    except (PackageNotFoundError, zipfile.BadZipFile, KeyError, ValueError, etree.XMLSyntaxError) as e:
        raise DeckError(f"{path}: not a pptx file ({' '.join(str(e).split())[:200]})") from None


def check_pptx(pptx: Path) -> list:
    """Every way the built deck leaves the template, one line each; empty when it does not."""
    prs = _open_pptx(pptx)
    problems = []
    want = {k: v.upper() for k, v in tokens()["theme"]["colors"].items()}
    have = _theme_colors(prs)
    if have != want:
        problems.append(f"theme colors differ from the package's tokens: {have}")
    allowed = token_colors()
    syntax_colors = codelib.colors(package())  # a Pygments style's colors, inside code boxes only
    floor = _template_floor(prs)
    names = {l["name"] for l in tokens()["layouts"]}
    master_layouts = list(prs.slide_masters[0].slide_layouts)
    for n, slide in enumerate(prs.slides, 1):
        where = f"slide {n}"
        if slide.slide_layout not in master_layouts or slide.slide_layout.name not in names:
            problems.append(f"{where}: layout {slide.slide_layout.name!r} is not a layout of the package's master")
        for el in slide._element.iter():
            tag = el.tag.split("}")[-1] if isinstance(el.tag, str) else ""
            if (tag == "srgbClr" and el.get("val", "").upper() not in allowed
                    and not (el.get("val", "").upper() in syntax_colors and _on_code_run(el))):
                problems.append(f"{where}: color #{el.get('val')} is not in the package's tokens")
            elif tag in ("sysClr", "prstClr", "scrgbClr", "hslClr"):
                problems.append(f"{where}: color {tag} is not a token color")
        for shape, bodies in _text_bodies(slide.shapes):
            text = "".join(t.text or "" for b in bodies for t in b.iter(f"{A}t")).strip()
            least = floor
            if not shape.is_placeholder and text and _is_marked(shape, STRIP_URI):
                pass  # the chapter's progress strip: the template's smallest size is its floor
            elif not shape.is_placeholder and text and _is_code(shape):
                least = _master_body_size(slide)
                if not _code_fits(shape):
                    problems.append(f"{where}: the code in {shape.name!r} does not fit its box at "
                                    f"{least / 100:g} pt; shorten it")
            elif not shape.is_placeholder and text:
                original = _kit_original(shape)
                if original is None:
                    problems.append(f"{where}: text outside a placeholder in {shape.name!r}")
                elif original is False:
                    problems.append(f"{where}: {shape.name!r} points at a kit shape that is not in the kit")
                else:
                    sizes = [int(r.get("sz")) for r in original.iter(f"{A}rPr", f"{A}endParaRPr") if r.get("sz")]
                    least = min(sizes) if sizes else floor
                    if _text(shape._element).strip() != _text(original).strip() and not kit_text_fits(shape, original):
                        problems.append(f"{where}: the text in {shape.name!r} does not fit its kit box at the "
                                        f"kit's size; shorten it")
            if (not shape.is_placeholder and text and getattr(shape, "has_text_frame", False)
                    and _is_pill(shape._element) and pill_wraps(shape)):
                problems.append(f"{where}: the text in {shape.name!r} wraps in its pill; shorten it")
            for body in bodies:
                problems += _body_problems(where, shape, body, least)
            if shape.is_placeholder and shape.has_text_frame and text and not text_fits(shape):
                problems.append(f"{where}: the text in {shape.name!r} does not fit at the template's size; "
                                f"shorten it")
        problems += _timing_problems(where, slide)
    return problems


# --- the render ---------------------------------------------------------------

def _render_tools(error):
    """The paths of pdftoppm and podman, or `error` naming the one that is missing."""
    found = [shutil.which(n) for n in ("pdftoppm", "podman")]
    if not found[0]:
        raise error("pdftoppm is not on PATH (nix shell nixpkgs#poppler-utils)")
    if not found[1]:
        raise error("podman is not on PATH; the render runs Document Builder in a container")
    return found


def _last_line(text):
    lines = [l for l in (text or "").splitlines() if l.strip()]
    return lines[-1].strip()[:300] if lines else "no output"


def _pdf_to_png(pdftoppm, pdf, prefix, dpi, error):
    r = subprocess.run([pdftoppm, "-png", "-r", str(dpi), str(pdf), str(prefix)], capture_output=True, text=True)
    if r.returncode:
        raise error(f"pdftoppm failed (exit {r.returncode}): {_last_line(r.stderr)}")


def _x2t_failure(returncode: int, output: str, fmt: str) -> str:
    """One line naming the step of the x2t run that failed, from the step markers in its output."""
    marker = morph_test.X2T_STEP
    lines = (output or "").splitlines()
    steps = [i for i, l in enumerate(lines) if l.startswith(marker)]
    detail = _last_line("\n".join(lines[steps[-1] + 1:] if steps else lines))
    head = "Document Builder wrote no PDF: "
    if not steps:
        return head + f"podman could not run its container (exit {returncode}): {detail}"
    step = lines[steps[-1]][len(marker):].strip()
    if step == "fonts":
        return head + f"the font cache step (docbuilder) failed (exit {returncode}): {detail}"
    if returncode:
        return head + f"x2t failed to convert the {fmt} (exit {returncode}): {detail}"
    return head + f"x2t ended without one (exit 0): {detail}"


def builder_pdf(src: Path, fmt: str, out_pdf: Path, error=DeckError, params: str = "") -> Path:
    """The PDF of `src` (a pptx, docx or xlsx), written to `out_pdf` by the Document Builder release's x2t
    (docbuilder's own PDF carries an "Unregistered Version" stamp); no network in the container, the
    package's font folders (paths.fonts) mounted so the PDF can embed them. A failure is one line that
    names its step. `params` are more elements for x2t's task (a sheet's print options and locale)."""
    fonts = package().fonts()
    podman = shutil.which("podman")
    if not podman:
        raise error("podman is not on PATH; the render runs Document Builder in a container")
    with tempfile.TemporaryDirectory(prefix="brokkr-pdf-") as t:
        work = Path(t)
        shutil.copy(src, work / f"in.{fmt}")
        (work / "fonts.docbuilder").write_text("")
        (work / "params.xml").write_text(morph_test.X2T_PARAMS.format(fmt=fmt).replace(
            "</TaskQueueDataConvert>", params + "</TaskQueueDataConvert>"), encoding="utf-8")
        r = subprocess.run(morph_test.x2t_command(podman, work, fonts), capture_output=True, text=True)
        if r.returncode or not (work / "out.pdf").exists():
            raise error(_x2t_failure(r.returncode, r.stderr, fmt))
        out_pdf = Path(out_pdf)
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(work / "out.pdf", out_pdf)
    return out_pdf


# The theme font slots a document's template sets (its heading and body fonts) and a workbook's (the body font
# only: every cell style of the sheet template is in it); the display and the code font belong to the master's
# layouts and the kit, which neither uses.
OFFICE_FONT_SLOTS = ("major", "minor")
SHEET_FONT_SLOTS = ("minor",)


def token_fonts(slots=None) -> list:
    """The font names the package's tokens name (`fonts` and `theme.fonts`: a name, a list or a mapping), sorted.
    With `slots` and a `theme.fonts` mapping that holds at least one of them, only those slots: the fonts a doc
    or sheet template uses. Any other shape of the tokens names its fonts without slots: every font counts."""
    found = set()

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str) and v.strip():
            found.add(v.strip())

    tok = tokens()
    theme_fonts = tok["theme"].get("fonts")
    if slots is not None and isinstance(theme_fonts, dict) and any(k in theme_fonts for k in slots):
        walk([theme_fonts[k] for k in slots if k in theme_fonts])
        return sorted(found)
    walk(tok.get("fonts"))
    walk(theme_fonts)
    return sorted(found)


def pdf_pages(pdf: Path, error=DeckError) -> int:
    pdfinfo = shutil.which("pdfinfo")
    if not pdfinfo:
        raise error("pdfinfo is not on PATH (nix shell nixpkgs#poppler-utils)")
    r = subprocess.run([pdfinfo, str(pdf)], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    raise error(f"pdfinfo could not read the PDF (exit {r.returncode}): {_last_line(r.stderr)}")


def _font_key(name):
    return re.sub(r"[^a-z0-9]", "", name.split("+", 1)[-1].lower())


# A pdffonts row: the name (it may hold spaces, "JetBrains Mono") up to the font type poppler writes.
_PDFFONTS_NAME = re.compile(r"(.*?)\s+(?:unknown|(?:CID )?(?:Type [013]C?|TrueType)(?: \(OT\))?)\s")


def pdf_fonts(pdf: Path, error=DeckError) -> set:
    """The keys of the fonts embedded in the PDF, read with pdffonts."""
    pdffonts = shutil.which("pdffonts")
    if not pdffonts:
        raise error("pdffonts is not on PATH (nix shell nixpkgs#poppler-utils)")
    r = subprocess.run([pdffonts, str(pdf)], capture_output=True, text=True)
    if r.returncode:
        raise error(f"pdffonts failed (exit {r.returncode}): {_last_line(r.stderr)}")
    embedded = set()
    for line in r.stdout.splitlines()[2:]:
        cols = line.split()
        name = _PDFFONTS_NAME.match(line)
        if name and len(cols) >= 6 and cols[-5] == "yes":  # name type encoding emb sub uni object generation
            embedded.add(_font_key(name.group(1)))
    return embedded


def check_pdf(pdf: Path, error=DeckError, slides=None, slots=None, fonts=None) -> None:
    """The page count (the slides, or at least one) and the fonts, embedded: `fonts`, the ones a doc or sheet's
    styles name, when it has any; else the tokens' (for a doc or sheet the fonts `token_fonts` finds for the
    theme `slots` its template uses); `error` names what fails."""
    pages = pdf_pages(pdf, error)
    if slides is not None and pages != slides:
        raise error(f"the PDF has {pages} pages for {slides} slides")
    if pages < 1:
        raise error("the PDF has no page")
    wanted = list(fonts) if fonts else token_fonts(slots)
    if wanted:
        embedded = pdf_fonts(pdf, error)
        missing = [f for f in wanted if not any(_font_key(f) in e for e in embedded)]
        if missing:
            raise error("the PDF does not embed the font " + ", ".join(repr(f) for f in missing)
                        + (" the file's styles name" if fonts else " the package's tokens name"))


def write_pdf(src: Path, fmt: str, out_pdf: Path, error=DeckError, slides=None, slots=None, params: str = "") -> Path:
    """The builder's PDF of `src`, checked, then moved to `out_pdf`; a PDF that fails its check is not kept."""
    out_pdf = Path(out_pdf)
    with tempfile.TemporaryDirectory(prefix="brokkr-pdfcheck-") as t:
        tmp = builder_pdf(src, fmt, Path(t) / "out.pdf", error, params)
        check_pdf(tmp, error, slides, slots, office_fonts(src, fmt))
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(tmp, out_pdf)
    return out_pdf


def pdf(pptx: Path, out_pdf: Path) -> Path:
    """The deck as a PDF with one page per slide and the tokens' fonts embedded."""
    return write_pdf(pptx, "pptx", out_pdf, DeckError, slides=len(_open_pptx(pptx).slides))


def render(pptx: Path, out_dir: Path, dpi: int = 80) -> list:
    """One PNG per slide (out_dir/slide-N.png) through Document Builder, PDF and pdftoppm."""
    _open_pptx(pptx)
    pdftoppm, _ = _render_tools(DeckError)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("slide-*.png"):
        old.unlink()
    with tempfile.TemporaryDirectory(prefix="deck-render-") as t:
        builder_pdf(pptx, "pptx", Path(t) / "out.pdf", DeckError)
        _pdf_to_png(pdftoppm, Path(t) / "out.pdf", out_dir / "slide", dpi, DeckError)
    return sorted(out_dir.glob("slide-*.png"))
