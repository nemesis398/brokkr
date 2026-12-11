"""The shared package builder: a design package's master, kit, library and page templates from a Spec.

A package's build script describes itself in a Spec (its name, its fonts, its type scale and its flavors, each
flavor with its theme colors by place and its page colors by role) and calls build(spec, dest). The builder
writes one complete package per flavor into DEST/<flavor>/:

    master.pptx              16:9, twenty-four layouts (master.layouts) and the spec's own (Spec.layouts), the
                             theme in the flavor's colors and the spec's heading and body fonts
    kits/<kit>.pptx          one slide per composition of brokkr/compositions/, and library/index.json
    library/pictograms/index.json   empty
    tokens.json              the flavor's own tokens plus name, slide, theme, type_scale and layouts
    design.yaml              the spec's design(flavor), or a default made from the flavor's roles
    doc-template.docx, sheet-template.xltx   the page templates (office.py)
    fonts/                   the spec's font files and their license

and whatever the spec's extras(dest, flavor) writes (art, a signature). Every file is repeatable: a rebuild gives
the same bytes. Renders of the kits are a separate step, render_kits(dest, spec).

A package may also bring a style (Spec.style, builder/style.py: rounded cards with a shadow, pills, an eyebrow
above the titles, a script subtitle) and compositions of its own (Spec.compositions), which join the kit after
the shared ones. It may add layouts of its own (Spec.layouts, a master.Layout each) after brokkr's, and a logo
(Flavor.logo) that the master and every layout carry top right. Without them the files are what they always
were, byte for byte.

Nothing here names a package, a color or a font: they all come from the Spec.
"""
import copy
import dataclasses
import importlib.util
import json
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .kit import Ctx, build_kit, compositions  # noqa: F401  (Ctx and compositions are part of the interface)
from .master import (EYEBROW_IDX, FURNITURE_KINDS, GROUNDS, LAYOUT_NAME, LAYOUT_TYPE, LOGO_FLOOR, LOGO_GAP, Layout,
                     build_master, layouts, logo_box, logo_problem, theme_colors)
from .office import OPTIONAL_PAGE_ROLES, PAGE_ROLES, PALETTE_PAGE_ROLES, build_doc_template, build_sheet_template, table_style_name
from .shapes import CW, H, M, W  # noqa: F401
from .style import SCRIPT_FLOOR, THEME_SLOTS, Eyebrow, Script, Shadow, Style
from ..package import PackageError, hex_color

DESIGN_ROLES = ("ink", "accent", "accent_soft", "ground", "on_ground", "number_on_light", "number_on_dark")


@dataclass
class TypeScale:
    """Sizes in points. Slides: title, body by level (deeper levels take the caption; no level larger than the
    one above it, none below the caption), caption, the display number, the quote and the agenda's numbers. Pages: the doc template's body, headings, title, subtitle and
    caption, and its Script subtitle style (only with the page role script, SCRIPT_FLOOR or more)."""
    title: float = 36
    body: dict = field(default_factory=lambda: {1: 20, 2: 18, 3: 16})
    caption: float = 14
    display: float = 72
    quote: float = 28
    number: float = 28
    page_body: int = 11
    page_h1: int = 20
    page_h2: int = 16
    page_h3: int = 13
    page_title: int = 28
    page_subtitle: int = 14
    page_caption: int = 10
    page_script: int = 24

    @staticmethod
    def hp(pt):
        """Points in the hundredths of a point a slide's XML takes."""
        return int(round(pt * 100))


@dataclass
class Fonts:
    """Font family names, and the files that go into the package's fonts/ folder.

    heading     the theme's major font: slide titles, doc title and headings, the sheet theme's major font
    body        the theme's minor font: body text, bullets, cells
    display     optional: the script line (the subtitle of the Title, Title Band and Title Accent layouts)
    code        optional: design.yaml's code font, which needs code_em; None falls back to the body font
    files       paths of the font files copied into fonts/ (every family the package names)
    license     the path of the fonts' license, copied to fonts/<license_name>, or None; the default design.yaml
                embeds the fonts in an artifact only when the package carries a license
    license_name   the license's name in fonts/, default OFL.txt
    cap_height  the body font's cap height in em (a capital's height over the type size), design.yaml's
                sizes.cap_height; the default design.yaml needs it
    code_em     the em width of every glyph of the code font (0.6 for most fixed-width type), design.yaml's
                code.em. Required with a code font. Without one the code is set in the body font and takes the
                spec's char_em when the body is fixed-width; a proportional body gets no code.em, so a code box
                is measured like any text, not counted as fixed-width type
    """
    heading: str
    body: str
    display: Optional[str] = None
    code: Optional[str] = None
    files: tuple = ()
    license: Optional[Path] = None
    license_name: str = "OFL.txt"
    code_em: Optional[float] = None
    cap_height: Optional[float] = None

    @property
    def code_font(self):
        return self.code or self.body


LOGO_ASPECT = 0.01  # how far apart the aspects of a logo's two images may be


@dataclass(frozen=True)
class Logo:
    """A package's logo, which the master and every layout carry top right inside the margin.

    on_light   the path of a PNG or JPEG of the logo for a light ground
    on_dark    the same logo for a dark ground: every layout of a dark flavor, and on the accent wherever the
               text there (bg1) is light, that is the accent layouts of a light flavor; ctx.logo(on=) picks
               either for a photo
    width      its width, EMU; its height follows from on_light's aspect (on_dark's is within 1 % of it), and
               it ends above the title rule and the top of every band, and leaves every text placeholder it
               cuts at least half its width
    """
    on_light: Path
    on_dark: Path
    width: int


@dataclass
class Flavor:
    """One flavor of a package.

    name     the folder and the package name's suffix ("<spec.name>-<name>")
    dark     whether the ground is dark: the master's color map puts bg1 and bg2 in the dark slots
    theme    {slot: "#hex"} for every slot of THEME_SLOTS: bg1 ground, tx1 text, bg2 panel, tx2 muted text,
             accent1 to accent6, hlink and folHlink
    page     {role: "#hex"} for every role of office.PAGE_ROLES, for the doc and sheet templates, and optionally
             for office.OPTIONAL_PAGE_ROLES: heading (every doc heading level, instead of accent, text and
             secondary), title_rule (a rule under the doc title; none without it), header_band (a band across
             the top of every doc page, with the mark on it), eyebrow and script (the doc's Eyebrow and Script
             subtitle styles, each only with its role), table_head (the table's head row and the sheet's Table
             Head, instead of panel) and table_border (every line of the doc table, instead of rule and rule_soft);
             these five (office.PALETTE_PAGE_ROLES) may name a palette color instead of a hex
    tokens   the flavor's own tokens.json content (brand.colors and whatever the package keeps there); the
             builder adds name, slide, theme, type_scale and layouts
    roles    for the default design.yaml: token color names (keys of tokens' brand.colors) for DESIGN_ROLES,
             and optionally panel (the code ground) and muted
    scheme   the theme's color scheme name; default "<spec.title> <Name>"
    palette  {name: "#hex"}: the flavor's named colors, handed to compositions as ctx.palette
    title_slot   the theme slot of the master's title style, which every slide title takes that sits on the
             ground (a title on an accent band or ground stays bg1); default tx1
    mark     optional: the path of a PNG or JPEG of the package's mark, centered on the doc's header band (needs
             the page role header_band)
    logo     optional: a Logo, on the master and on every layout of the slides, in the image of the ground under
             it; every text box that would run under it ends left of it
    """
    name: str
    dark: bool
    theme: dict
    page: dict
    tokens: dict = field(default_factory=dict)
    roles: dict = field(default_factory=dict)
    scheme: Optional[str] = None
    palette: dict = field(default_factory=dict)
    title_slot: str = "tx1"
    mark: Optional[Path] = None
    logo: Optional[Logo] = None


@dataclass
class Spec:
    """A design package for the builder.

    name     lower case, the package name's stem ("<name>-<flavor>") and the default kit name
    title    the name in the files' titles ("<title> <Flavor> master", "<title> Table", ...)
    fonts    Fonts
    flavors  the Flavors, built in this order
    scale    TypeScale
    kit      the kit's name (kits/<kit>.pptx); default name
    char_em  optional: design.yaml's sizes.char_em (the em width of every glyph of fixed-width type)
    design   optional design(flavor) -> design.yaml text; default: default_design(spec, flavor)
    extras   optional extras(dest, flavor): writes the package's own files (art, signature) into a flavor
    style    optional: a Style (builder/style.py), the hooks every composition and the master honor; None draws
             brokkr's plain shapes. Its colors are theme slots or names of every flavor's palette
    compositions   the package's own composition modules, each with compositions(ctx) as a module of
             brokkr/compositions/ has; their slides join the kit and the library after the shared ones, and a
             name a shared composition has is refused
    layouts  the package's own master.Layouts: each joins the master after brokkr's and design.yaml's
             layouts.types under its type, with slots []
    """
    name: str
    title: str
    fonts: Fonts
    flavors: tuple
    scale: TypeScale = field(default_factory=TypeScale)
    kit: Optional[str] = None
    char_em: Optional[float] = None
    design: Optional[Callable] = None
    extras: Optional[Callable] = None
    style: Optional[Style] = None
    compositions: tuple = ()
    layouts: tuple = ()

    def __post_init__(self):
        self.kit = self.kit or self.name
        self.flavors = tuple(self.flavors)
        self.compositions = tuple(self.compositions)
        self.layouts = tuple(self.layouts)

    def flavor(self, name):
        for fl in self.flavors:
            if fl.name == name:
                return fl
        raise KeyError(f"{self.name} has no flavor {name!r}; it has {[f.name for f in self.flavors]}")

    def _check_layouts(self):
        """A ValueError naming the first own layout that breaks its contract (master.Layout)."""
        own, types = {name for name, _ in layouts(self)}, {kind for kind, _, _ in LAYOUT_TYPES}
        names, kinds = set(), set()
        for lay in self.layouts:
            where = f"{self.name}: the layout {lay.name!r}"
            if not isinstance(lay.name, str) or not LAYOUT_NAME.fullmatch(lay.name):
                raise ValueError(f"{self.name}: the layout name {lay.name!r} is not words of letters and digits")
            if lay.name in own:
                raise ValueError(f"{where} is one of brokkr's own layouts; give yours another name")
            if lay.name in names:
                raise ValueError(f"{where} comes twice")
            if lay.ground not in GROUNDS:
                raise ValueError(f"{where}: its ground {lay.ground!r} is none of {GROUNDS}")
            bad = [k for k in lay.furniture if k not in FURNITURE_KINDS] if isinstance(lay.furniture, tuple) else [
                lay.furniture]
            if bad:
                raise ValueError(f"{where}: its furniture {bad} is none of {FURNITURE_KINDS}")
            if not isinstance(lay.kind, str) or not LAYOUT_TYPE.fullmatch(lay.kind) or lay.kind in types | kinds:
                raise ValueError(f"{where}: its type {lay.kind!r} is no word in lower case, or brokkr's or another "
                                 f"layout's slide type")
            names.add(lay.name)
            kinds.add(lay.kind)

    def _check_logo(self, fl):
        """A ValueError naming what is wrong with the flavor's logo."""
        where = f"{self.name}-{fl.name}"
        logo = fl.logo
        if isinstance(logo.width, bool) or not isinstance(logo.width, int) or logo.width <= 0:
            raise ValueError(f"{where}: logo.width {logo.width!r} is no whole number of EMU above 0")
        if logo.width > CW // 2 - LOGO_GAP:
            raise ValueError(f"{where}: logo.width {logo.width} takes more than half the width between the margins"
                             f" from the titles beside it")
        for key in ("on_light", "on_dark"):
            if not Path(getattr(logo, key)).is_file():
                raise ValueError(f"{where}: the logo's image logo.{key} {getattr(logo, key)} is not there")
        from pptx.parts.image import Image
        aspects = {}
        for key in ("on_light", "on_dark"):
            try:
                px, py = Image.from_file(str(getattr(logo, key))).size
                aspects[key] = px / py
            except Exception as e:  # python-pptx reads the image's size; anything it cannot read is refused here
                raise ValueError(f"{where}: the logo's image logo.{key} is no PNG or JPEG it can read: "
                                 f"{type(e).__name__}") from None
        wide, narrow = max(aspects.values()), min(aspects.values())
        if wide / narrow - 1 > LOGO_ASPECT:
            raise ValueError(f"{where}: the logo's images differ in aspect by more than {LOGO_ASPECT:.0%} (width over "
                             f"height {aspects['on_light']:.3f} and {aspects['on_dark']:.3f}); give both one shape")
        _, y, _, cy = logo_box(logo)
        if y + cy > LOGO_FLOOR:
            raise ValueError(f"{where}: the logo, {cy} EMU high at its width, reaches below the title rule "
                             f"({LOGO_FLOOR} EMU from the top); make it narrower")
        problem = logo_problem(self, logo_box(logo))
        if problem:
            raise ValueError(f"{where}: the logo, {logo.width} by {cy} EMU, {problem}; make it narrower")

    def check(self):
        """A ValueError naming what is missing or wrong, before anything is written."""
        if not self.flavors:
            raise ValueError(f"{self.name}: a spec needs at least one flavor")
        self._check_layouts()
        for fl in self.flavors:
            missing = [k for k in THEME_SLOTS if k not in fl.theme] + [k for k in PAGE_ROLES if k not in fl.page]
            if missing:
                raise ValueError(f"{self.name}-{fl.name}: the flavor's theme and page lack {missing}")
            # Every theme and page color reaches an XML attribute (the theme, a style), so each passes the check
            # every color passes.
            colors = [(f"theme.{k}", fl.theme[k]) for k in THEME_SLOTS]
            colors += [(f"page.{k}", fl.page[k]) for k in PAGE_ROLES + OPTIONAL_PAGE_ROLES
                       if k in fl.page and k not in PALETTE_PAGE_ROLES]
            for k in PALETTE_PAGE_ROLES:  # a hex, or the name of a palette color, which is checked below
                value = fl.page.get(k)
                if value is None or value in fl.palette:
                    continue
                try:
                    hex_color(value, f"page.{k}")
                except PackageError:
                    raise ValueError(f"{self.name}-{fl.name}: page.{k} is a color like #RRGGBB or a palette color of "
                                     f"the flavor, not {value!r}") from None
            if self.style is not None:
                problems = self.style.problems(THEME_SLOTS, self.fonts.display, fl.palette)
                if problems:
                    raise ValueError(f"{self.name}-{fl.name}: {problems[0]}")
            named = [v for _, v in self.style.colors() if v not in THEME_SLOTS] if self.style is not None else []
            named += [fl.page[k] for k in PALETTE_PAGE_ROLES if fl.page.get(k) in fl.palette]
            for lay in self.layouts:
                if lay.color is not None and lay.color not in THEME_SLOTS:
                    if lay.color not in fl.palette:
                        raise ValueError(f"{self.name}-{fl.name}: the layout {lay.name!r}'s color {lay.color!r} is no"
                                         f" theme slot of {THEME_SLOTS} and no palette color of the flavor")
                    named.append(lay.color)
            colors += [(f"palette.{v}", fl.palette[v]) for v in dict.fromkeys(named)]
            for key, value in colors:
                try:
                    hex_color(value, key)
                except PackageError:
                    raise ValueError(f"{self.name}-{fl.name}: {key} is a color like #RRGGBB, not {value!r}") from None
            if fl.title_slot not in THEME_SLOTS:
                raise ValueError(f"{self.name}-{fl.name}: the title slot {fl.title_slot!r} is not one of {THEME_SLOTS}")
            if "script" in fl.page and not self.fonts.display:
                raise ValueError(f"{self.name}-{fl.name}: the page role script needs the spec's display font, "
                                 f"fonts.display")
            if fl.mark is not None:
                if "header_band" not in fl.page:
                    raise ValueError(f"{self.name}-{fl.name}: the mark sits on the doc's header band; give the page "
                                     f"role header_band")
                if not Path(fl.mark).is_file():
                    raise ValueError(f"{self.name}-{fl.name}: the mark {fl.mark} is not there")
            if fl.logo is not None:
                self._check_logo(fl)
            if self.design is None:
                missing = [k for k in DESIGN_ROLES if k not in fl.roles]
                if missing:
                    raise ValueError(f"{self.name}-{fl.name}: the default design.yaml needs the roles {missing}")
        if self.design is None and self.fonts.cap_height is None:
            raise ValueError(f"{self.name}: the default design.yaml needs the body font's cap height, fonts.cap_height")
        if self.fonts.code is not None and self.fonts.code_em is None:
            raise ValueError(f"{self.name}: the code font {self.fonts.code!r} needs its em width, fonts.code_em")
        for n in (1, 2):
            if n not in self.scale.body:
                raise ValueError(f"{self.name}: the type scale needs body sizes for levels 1 and 2")
        sizes = [self.scale.body[n] for n in sorted(self.scale.body)]
        if any(deeper > upper for upper, deeper in zip(sizes, sizes[1:])):
            raise ValueError(f"{self.name}: the type scale's body sizes {self.scale.body} grow with the level")
        if min(sizes) < self.scale.caption:
            raise ValueError(f"{self.name}: the type scale's body sizes {self.scale.body} go below its caption, "
                             f"{self.scale.caption:g}")
        if any("script" in fl.page for fl in self.flavors) and self.scale.page_script < SCRIPT_FLOOR:
            raise ValueError(f"{self.name}: the doc's Script subtitle, {self.scale.page_script:g} pt, is below "
                             f"{SCRIPT_FLOOR} pt")
        for module in self.compositions:
            if not callable(getattr(module, "compositions", None)):
                raise ValueError(f"{self.name}: the composition module {getattr(module, '__name__', module)} has "
                                 f"no compositions(ctx)")


# The layouts section of design.yaml: tied to the master's layout names, so it lives with the master. Per slide
# type: its layout and the placeholder idx of each slot ("agenda" pairs numbers and texts by geometry).
LAYOUT_TYPES = (
    ("title", "Title", [1]), ("chapter", "Chapter", [1]), ("agenda", "Agenda", "agenda"),
    ("content", "Content", [10]), ("two-content", "Two Content", [1, 2]),
    ("three-content", "Three Content", [1, 2, 3]), ("quote", "Quote", [14, 15]), ("title-only", "Title Only", []),
    ("title-band", "Title Band", [1]), ("title-accent", "Title Accent", [1]), ("chapter-band", "Chapter Band", [1]),
    ("chapter-accent", "Chapter Accent", [1]), ("quote-band", "Quote Band", [14, 15]),
    ("quote-accent", "Quote Accent", [14, 15]), ("image-left", "Image Left", [1]),
    ("image-right", "Image Right", [1]), ("image-full", "Image Full", []), ("image-grid-2", "Image Grid 2", []),
    ("image-grid-3", "Image Grid 3", []), ("image-grid-4", "Image Grid 4", []),
    ("image-caption", "Image Caption", [1]))
SOURCE_IDX = 13  # the placeholder of a slide's source line


def _layouts_yaml(eyebrow_idx=None, own=()):
    """The layouts section from LAYOUT_TYPES and then OWN, the spec's own Layouts (no slots); EYEBROW_IDX, when
    given, names the placeholder a slide's eyebrow goes into, beside the source line's."""
    def slots(s):
        return s if isinstance(s, str) else "[" + ", ".join(str(n) for n in s) + "]"
    types = list(LAYOUT_TYPES) + [(lay.kind, lay.name, []) for lay in own]
    return ("layouts:\n  types:\n"
            + "".join(f"    {kind}: {{name: {name}, slots: {slots(s)}}}\n" for kind, name, s in types)
            + f"  source_idx: {SOURCE_IDX}\n"
            + (f"  eyebrow_idx: {eyebrow_idx}\n" if eyebrow_idx is not None else "")
            + "  # Chapter Accent has no progress strip (its ground is the accent, where the strip's colors would vanish),\n"
            "  # so it is a divider outside the agenda and not listed here.\n"
            "  chapter: [Chapter, Chapter Band]\n  agenda: [Agenda]\n  quote: [Quote, Quote Band, Quote Accent]\n")


LAYOUTS_YAML = _layouts_yaml()
NAMED_LAYOUTS = ("Title, Title Band, Title Accent, Chapter, Chapter Band, Chapter Accent, Agenda, Quote, Quote Band,"
                 " Quote Accent")


def layouts_yaml(spec):
    """The layouts section of design.yaml for the spec: with an eyebrow in its style, eyebrow_idx names the
    placeholder the title and chapter layouts carry for it, which a slide's eyebrow key fills. The spec's own
    layouts follow brokkr's types."""
    return _layouts_yaml(EYEBROW_IDX if spec.style is not None and spec.style.eyebrow is not None else None,
                         spec.layouts)


def default_design(spec, flavor):
    """design.yaml from the spec alone: the paths the builder writes, the master's layouts, the flavor's roles,
    the type scale, the code font and the doc and sheet styles the templates hold."""
    r = flavor.roles
    s = spec.scale
    char_em = f"  char_em: {spec.char_em}\n" if spec.char_em is not None else ""
    code_em = spec.fonts.code_em if spec.fonts.code is not None else spec.char_em
    code_em = f"  em: {code_em}\n" if code_em is not None else ""
    return (
        f"# The {spec.name} design package, {flavor.name} flavor. Written by brokkr.builder from the package's spec.\n"
        f"name: {spec.name}-{flavor.name}\n"
        "paths:\n  master: master.pptx\n  tokens: tokens.json\n  library_index: library/index.json\n"
        "  pictograms_index: library/pictograms/index.json\n  kits_dir: [kits]\n  doc_template: doc-template.docx\n"
        "  sheet_template: sheet-template.xltx\n  fonts: fonts\n"
        f"artifact: {{embed_fonts: {'true' if spec.fonts.license is not None else 'false'}}}\n"
        + layouts_yaml(spec)
        + "roles:\n" + "".join(f"  {k}: {r[k]}\n" for k in DESIGN_ROLES)
        + f"sizes:\n  strip_pt: {s.caption:g}\n  strip_muted_pct: 85\n  display_number_pt: {s.display:g}\n"
        f"  bullet_scale: 1.6\n  cap_height: {spec.fonts.cap_height:g}\n  top_margin: 400000\n" + char_em
        + f"code:\n  font: {spec.fonts.code_font}\n{code_em}  ground: {r.get('panel', r['ground'])}\n"
        f"  text: {r['ink']}\n  key: {r['accent_soft']}\n  syntax:\n    Keyword: {r['accent']}\n"
        f"    Comment: {r.get('muted', r['ink'])}\n"
        "styles:\n  footer: \"{title}\"\n  doc:\n    title: Title\n    subtitle: Subtitle\n"
        "    heading: \"Heading {level}\"\n    bullet: List Bullet\n    number: List Number\n    quote: Quote\n"
        f"    caption: Caption\n    table: {table_style_name(spec)}\n    table_text_floor_pt: 9\n"
        "  sheet:\n    title: Sheet Title\n    subtitle: Sheet Subtitle\n    info: Sheet Info\n    head: Table Head\n"
        "    total: Total Row\n    total_label: Total\n    columns:\n      text: {style: Cell}\n"
        "      int: {style: Cell, format: \"0\"}\n      number: {style: Cell, format: \"#,##0.00\"}\n"
        "      euro: {style: Money}\n      percent: {style: Share}\n      date: {style: Day}\n"
        "rules:\n  max_elements: 7\n  modes: [show, inform]\n  claim_end: \".?!\"\n  icon_source: any\n"
        f"  named_layouts: [{NAMED_LAYOUTS}]\n  chapter_is_agenda_item: true\n"
        "kits:\n  furniture: [Note, Sticker, Link]\n")


def write_tokens(dest, spec, flavor):
    """tokens.json: the flavor's own tokens with the package name, the slide, the master's theme and layouts and
    the slide type scale."""
    from pptx import Presentation
    tokens = copy.deepcopy(flavor.tokens)
    prs = Presentation(dest / "master.pptx")
    found = []
    for layout in prs.slide_masters[0].slide_layouts:
        found.append({"name": layout.name, "placeholders": [
            {"idx": p._element.ph.get("idx"), "type": p._element.ph.get("type", "obj"),
             "x": p.left, "y": p.top, "cx": p.width, "cy": p.height} for p in layout.placeholders]})
    s = spec.scale
    fonts = {"major": spec.fonts.heading, "minor": spec.fonts.body}
    if spec.fonts.display:
        fonts["display"] = spec.fonts.display
    if spec.fonts.code:
        fonts["code"] = spec.fonts.code
    tokens["name"] = f"{spec.name}-{flavor.name}"
    tokens["slide"] = {"cx": W, "cy": H}
    tokens["theme"] = {"colors": theme_colors(flavor), "fonts": fonts}
    tokens["type_scale"] = {"slide": {"title": s.hp(s.title) / 100,
                                      "body": {str(k): s.hp(v) / 100 for k, v in s.body.items()},
                                      "caption": s.hp(s.caption) / 100, "display_number": s.hp(s.display) / 100}}
    tokens["layouts"] = found
    (dest / "tokens.json").write_text(json.dumps(tokens, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check_font_files(spec):
    """A SystemExit naming the first font file of the spec that is not there."""
    for path in spec.fonts.files:
        if not Path(path).is_file():
            raise SystemExit(f"{path} not found: the spec's fonts name it")
    if spec.fonts.license is not None and not Path(spec.fonts.license).is_file():
        raise SystemExit(f"{spec.fonts.license} not found: the spec's font license")


def build_fonts(dest, spec):
    """fonts/: the spec's font files and their license."""
    check_font_files(spec)
    out = Path(dest) / "fonts"
    out.mkdir(parents=True, exist_ok=True)
    for path in spec.fonts.files:
        shutil.copyfile(path, out / Path(path).name)
    if spec.fonts.license is not None:
        shutil.copyfile(spec.fonts.license, out / spec.fonts.license_name)


def for_flavor(spec, flavor):
    """(spec, flavor) with the palette colors resolved that the style, the own layouts and the page roles of
    PALETTE_PAGE_ROLES name: the style's and the layouts' to #RRGGBB (drawn as a:srgbClr), the page roles' to the
    hex the templates write. Both are the objects given when nothing names a palette color."""
    if spec.style is not None:
        style = spec.style.resolved(flavor.palette, THEME_SLOTS)
        if style is not spec.style:
            spec = dataclasses.replace(spec, style=style)
    own = tuple(dataclasses.replace(lay, color=flavor.palette[lay.color].upper())
                if lay.color is not None and lay.color not in THEME_SLOTS and lay.color in flavor.palette else lay
                for lay in spec.layouts)
    if own != spec.layouts:
        spec = dataclasses.replace(spec, layouts=own)
    page = {k: (flavor.palette[v] if k in PALETTE_PAGE_ROLES and v in flavor.palette else v)
            for k, v in flavor.page.items()}
    if page != flavor.page:
        flavor = dataclasses.replace(flavor, page=page)
    return spec, flavor


def build_flavor(dest, spec, flavor):
    """Write one complete package for FLAVOR (a Flavor or its name) into DEST."""
    dest = Path(dest)
    flavor = spec.flavor(flavor) if isinstance(flavor, str) else flavor
    spec, flavor = for_flavor(spec, flavor)
    dest.mkdir(parents=True, exist_ok=True)
    build_master(dest, spec, flavor)
    build_doc_template(dest, spec, flavor)
    build_sheet_template(dest, spec, flavor)
    build_fonts(dest, spec)
    if spec.extras:
        spec.extras(dest, flavor)
    write_tokens(dest, spec, flavor)
    entries = build_kit(dest, spec, Ctx(spec, flavor.name))
    (dest / "library" / "pictograms").mkdir(parents=True, exist_ok=True)
    index = {"renders_dir": "renders", "count": len(entries), "slides": entries}
    (dest / "library" / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    (dest / "library" / "pictograms" / "index.json").write_text(json.dumps({"pictograms": []}, indent=2) + "\n",
                                                                encoding="utf-8")
    design = spec.design(flavor) if spec.design else default_design(spec, flavor)
    (dest / "design.yaml").write_text(design, encoding="utf-8")
    return dest


def build(spec, dest):
    """Write DEST/<flavor>/ for every flavor of the spec; returns DEST. The spec, the fonts and the libraries are
    checked first, and each flavor is written beside the old one and swapped in when it is whole, so a failing
    build leaves what is there as it was. Renders already in a flavor's library/renders/ are kept."""
    dest = Path(dest)
    spec.check()
    check_font_files(spec)
    missing = [m for m in ("pptx", "docx", "openpyxl", "lxml") if importlib.util.find_spec(m) is None]
    if missing:
        raise SystemExit(f"the build needs {', '.join(missing)}: python-pptx, python-docx, openpyxl and lxml")
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest, prefix=".build-") as staging:
        for flavor in spec.flavors:
            build_flavor(Path(staging) / flavor.name, spec, flavor)
        for flavor in spec.flavors:
            old, new = dest / flavor.name, Path(staging) / flavor.name
            renders = old / "library" / "renders"  # written by render_kits, not here
            if renders.is_dir():
                shutil.move(renders, new / "library" / "renders")
            aside = Path(staging) / f"old-{flavor.name}"
            if old.exists():
                old.rename(aside)  # set aside, not deleted, until the new flavor is in place
            new.rename(old)
            shutil.rmtree(aside, ignore_errors=True)  # no file of an older build stays
    return dest


def render_kits(dest, spec, dpi=64):
    """Write library/renders/<kit>/slide-NNN.png for every slide of each flavor's kit, through
    `brokkr deck render` (needs podman, the Document Builder and pdftoppm). Returns the number of PNGs.
    Run after build(); a build keeps the renders and does not make them."""
    from .. import deck
    from ..package import load
    dest, total = Path(dest), 0
    previous = deck._PACKAGE
    try:
        for flavor in spec.flavors:
            root = dest / flavor.name
            deck.use(load(root))
            kits = json.loads((root / "library" / "index.json").read_text(encoding="utf-8"))
            out = root / "library" / kits["renders_dir"]
            for kit in sorted({e["kit"] for e in kits["slides"]}):
                with tempfile.TemporaryDirectory() as t:
                    pngs = deck.render(root / "kits" / f"{kit}.pptx", Path(t), dpi=dpi)
                    want = [e for e in kits["slides"] if e["kit"] == kit]
                    if len(pngs) != len(want):
                        raise SystemExit(f"{flavor.name}/{kit}: {len(pngs)} renders for {len(want)} index entries")
                    shutil.rmtree(out / kit, ignore_errors=True)
                    (out / kit).mkdir(parents=True)
                    for png, e in zip(pngs, want):
                        shutil.copyfile(png, out / e["render"])
                        total += 1
    finally:
        deck.use(previous)
    return total


__all__ = ["Spec", "Flavor", "Fonts", "TypeScale", "Ctx", "Logo", "Layout", "build", "build_flavor", "render_kits", "default_design",
           "Style", "Shadow", "Eyebrow", "Script", "SCRIPT_FLOOR", "EYEBROW_IDX", "layouts_yaml", "LAYOUTS_YAML",
           "THEME_SLOTS", "PAGE_ROLES", "OPTIONAL_PAGE_ROLES", "DESIGN_ROLES", "compositions", "layouts"]
