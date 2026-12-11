"""The master: twenty-four layouts drawn in scheme colors, the theme's colors and fonts from the package's spec.

A layout names colors by their place in the theme (bg1 is the ground, tx1 the text, bg2 a panel, tx2 the muted
text, accent1 the accent); each flavor's theme fills those places, and its color map decides whether bg1 is the
dark or the light slot. Sizes come from the spec's type scale.

A package may add layouts of its own (Spec.layouts, a Layout each), which follow brokkr's, and a logo
(Flavor.logo), which the master and every layout carry top right inside the margin, in the image of the ground
it sits on; every text placeholder that would run under it ends LOGO_GAP left of it.
"""
import re
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Optional

from .shapes import BOLD, CW, H, M, NS, W, _fill, _xfrm, content_box, eyebrow_rpr, ph, picture, rect
from .stable import save

_IMG_W, _GAP = 5300000, 600000  # the width of a picture beside text, and of a half-width column
EYEBROW_IDX = 16  # the eyebrow placeholder of the title and chapter layouts, when the style has an eyebrow
_INSETS = 91440  # a text box's top and bottom insets together
_LINE = 1.3  # a line's height over its type size, with room to spare, for a one-line placeholder's height

LOGO_TOP = 380000  # the logo's top edge: the title's
LOGO_GAP = 200000  # the room between the logo and a text box left of it
LOGO_FLOOR = 1640000  # the title rule: the logo ends above it
LOGO_ID = 95  # the logo's shape id on the master and on a layout
GROUNDS = ("ground", "accent")  # what a layout's logo sits on: the flavor's ground (bg1) or the accent
LOGO_ONS = GROUNDS + ("light", "dark")  # what ctx.logo's logo sits on: a layout's ground, or a light or dark photo
ACCENT_LOGO = ("Title Accent", "Chapter Accent", "Quote Accent", "Quote Band")  # brokkr's layouts whose logo sits on the accent
FURNITURE_KINDS = ("footer", "number")
LAYOUT_NAME = re.compile(r"[A-Za-z0-9]+(?: [A-Za-z0-9]+)*")
LAYOUT_TYPE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class Layout:
    """A layout of the package's own (Spec.layouts): it joins the master after brokkr's and design.yaml's
    layouts.types, and holds no placeholder but its furniture, so a kit drawing (a hero, a cover) sits on it.

    name       the layout's name, words of letters and digits; none of brokkr's own
    ground     "ground", the flavor's ground (bg1), or "accent", accent1 over the whole slide; the logo takes
               the image of that ground
    furniture  which of "footer" and "number" (the slide number) it carries, in their usual places
    color      the footer's and the number's color: a theme slot or a color of the flavor's palette; None keeps
               the master's (tx2) on the ground and takes bg1 on the accent
    type       the slide type design.yaml registers it under (slots []); default the name in lower case, its
               words joined by "-"
    """
    name: str
    ground: str = "ground"
    furniture: tuple = FURNITURE_KINDS
    color: Optional[str] = None
    type: Optional[str] = None

    @property
    def kind(self):
        return self.type if self.type is not None else "-".join(str(self.name).lower().split())

    def shapes(self):
        return rect(2, "Ground", (0, 0, W, H), fill="accent1") if self.ground == "accent" else ""

    def furniture_args(self):
        """The keywords of _furniture for this layout."""
        args = {k: False for k in FURNITURE_KINDS if k not in self.furniture}
        color = self.color or ("bg1" if self.ground == "accent" else None)
        return args | ({"color": color} if color else {})


def logo_box(logo):
    """(x, y, cx, cy) of the logo (a Flavor's Logo): LOGO_TOP from the top, its right edge on the right margin,
    LOGO.width wide and as high as its image's aspect gives."""
    from pptx.parts.image import Image
    px, py = Image.from_file(str(logo.on_light)).size
    cy = round(logo.width * py / px)
    return (W - M - logo.width, LOGO_TOP, logo.width, cy)


def logo_key(dark, on="ground"):
    """Which of a Logo's images sits on a ground (one of LOGO_ONS). On "ground", the flavor's, DARK says which. On
    "accent" it follows the text the layouts write there, bg1, the flavor's ground: a light ground's text is light
    on the accent and takes on_dark, a dark ground's is dark and takes on_light. "light" and "dark" name the
    ground outright (a photo)."""
    if on == "accent":
        dark = not dark
    elif on in ("light", "dark"):
        dark = on == "dark"
    return "on_dark" if dark else "on_light"


def logo_image(logo, dark, on="ground"):
    """The path of the logo's image for a ground (logo_key)."""
    return getattr(logo, logo_key(dark, on))


_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _box_of(sp):
    """(x, y, cx, cy) of a shape element, or None without a box of its own."""
    xfrm = sp.find(f"{_P}spPr/{_A}xfrm")
    if xfrm is None:
        return None
    off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
    return int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))


def _logo_cuts(root, box):
    """(shape, its width, the width it keeps) for every text placeholder under ROOT that would run under the
    logo at BOX, which ends LOGO_GAP left of it."""
    lx, ly, lcx, lcy = box
    for sp in root.iter(f"{_P}sp"):
        kind = sp.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
        b = _box_of(sp)
        if kind is None or kind.get("type") in ("pic", "ftr", "sldNum", "dt") or b is None:
            continue
        x, y, cx, cy = b
        if x < lx and lx - LOGO_GAP < x + cx and y < ly + lcy and ly < y + cy:
            yield sp, cx, lx - LOGO_GAP - x


def clear_of_logo(root, box):
    """End every text placeholder under ROOT (a layout's or the master's element) that would run under the logo
    at BOX LOGO_GAP left of it."""
    for sp, _, keep in list(_logo_cuts(root, box)):
        sp.find(f"{_P}spPr/{_A}xfrm/{_A}ext").set("cx", str(keep))


def logo_problem(spec, box):
    """What the logo at BOX breaks on the master or a layout (all_layouts), in words naming it and the limit, or
    None: a drawn shape under it that starts below its top (a band) ends it, and a text placeholder it cuts
    keeps at least half its width."""
    from pptx.oxml import parse_xml
    lx, ly, lcx, lcy = box
    owners = [("the master", f"<p:spTree {NS}>{_master_shapes(_sizes(spec))}</p:spTree>")]
    owners += [(f"the layout {name!r}", layout_xml(spec, name, shapes(), furniture))
               for name, shapes, furniture, _ in all_layouts(spec)]
    for where, xml in owners:
        root = parse_xml(xml.encode())
        for sp in root.iter(f"{_P}sp"):
            b = _box_of(sp)
            if sp.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph") is not None or b is None:
                continue
            x, y, cx, _ = b
            if x < lx + lcx and lx < x + cx and ly < y < ly + lcy:
                name = sp.find(f"{_P}nvSpPr/{_P}cNvPr").get("name")
                return (f"reaches below the top of the {name!r} on {where}, {y} EMU from the top, where the logo "
                        f"has to end")
        for sp, cx, keep in _logo_cuts(root, box):
            if 2 * keep < cx:
                name = sp.find(f"{_P}nvSpPr/{_P}cNvPr").get("name")
                return (f"leaves the {name!r} placeholder of {where} {keep} EMU of its {cx}, less than the half "
                        f"it keeps at least")
    return None


def _sizes(spec):
    """The slide sizes the layouts use, in hundredths of a point, the display font, and the style's eyebrow (E)
    and script subtitle (S), each None without one."""
    s = spec.scale
    style = spec.style
    return SimpleNamespace(T=s.hp(s.title), B=s.hp(s.body[1]), C=s.hp(s.caption), Q=s.hp(s.quote),
                           N=s.hp(s.number), D=spec.fonts.display, E=style.eyebrow if style else None,
                           S=style.script if style else None)


def _one_line(size):
    """The height, EMU, of a placeholder that holds one line at SIZE hundredths of a point."""
    return _lines(size, 1)


def _lines(size, n):
    """The height, EMU, of a placeholder that holds N lines at SIZE hundredths of a point."""
    return int(n * size * _LINE * 127) + _INSETS


def _heading(t, sid, kind, box, anchor=None, sizes=(), color=None):
    """A title placeholder. With the style's eyebrow, an eyebrow placeholder (idx EYEBROW_IDX, the caption size,
    capitals and spacing as the style says) sits right above the title's first line, and the title is set from
    its top. In a box with room for the eyebrow and two title lines (a band's), the two are centered in it as a
    block; otherwise the eyebrow sits on top of BOX and the title keeps all of it. On an accent band or ground
    (COLOR bg1) the eyebrow takes the title's color."""
    if t.E is None:
        return ph(sid, "Title", kind, None, box, sizes, color=color, anchor=anchor)
    x, y, cx, cy = box
    h = _one_line(t.C)
    room = cy - h - _lines(t.T, 2)
    top = y + room // 2 if room >= 0 else y - h
    title = (x, top + h, cx, y + cy - top - h) if room >= 0 else box
    return (ph(80, "Eyebrow", "body", EYEBROW_IDX, (x, top, cx, h), [t.C], color=color or t.E.slot,
               plain=True, anchor="b", rpr=eyebrow_rpr(t.E, t.C), ppr='<a:spcBef><a:spcPts val="0"/></a:spcBef>')
            + ph(sid, "Title", kind, None, title, sizes, color=color, anchor="t"))


def _subtitle(t, sid, box, color=None, autofit=False, font=None):
    """A subtitle placeholder (idx 1). With the style's script subtitle: the display font at the script size,
    in the script's slot unless COLOR (bg1 on an accent ground) is given, at least one script line high."""
    if t.S is None:
        return ph(sid, "Subtitle", "subTitle", 1, box, [t.B], color=color, plain=True, autofit=autofit, font=font)
    size = int(round(t.S.size * 100))
    x, y, cx, cy = box
    return ph(sid, "Subtitle", "subTitle", 1, (x, y, cx, max(cy, _one_line(size))), [size],
              color=color or t.S.slot, plain=True, autofit=autofit, font=t.D)


def _furniture(t, left=M, right=W - M, n=90, color=None, footer=True, number=True):
    """The footer, left, and the slide number, right, between `left` and `right`; `color` is for a ground;
    `footer` and `number` False leave either out."""
    return ((ph(n, "Footer", "ftr", 11, (left, 6380000, right - left - 1300000, 340000), [t.C], color=color,
                algn="l") if footer else "")
            + (ph(n + 1, "Slide Number", "sldNum", 12, (right - 1200000, 6380000, 1200000, 340000), [t.C],
                  color=color, algn="r") if number else ""))


def _title(t, n=2, x=M, cx=CW, color=None):
    return ph(n, "Title", "title", None, (x, 380000, cx, 1200000), [t.T] if color else (), color=color)


def _rule(n=3, x=M, cx=CW):
    """A hairline under the title, in the panel color."""
    return rect(n, "Rule", (x, 1640000, cx, 12700), fill="bg2")


def _source(t, n=4, x=M, cx=CW):
    return ph(n, "Source", "body", 13, (x, 5850000, cx, 380000), [t.C], color="tx2", plain=True)


def _picture(n, idx, box):
    """A picture placeholder over a panel-colored tile, so a layout reads right before its picture is placed."""
    return rect(n, "Picture ground", box, fill="bg2") + ph(n + 1, f"Picture {idx - 20}", "pic", idx, box)


def _quote(t, ground=False, band=False):
    """The quote layouts: the title, and the quote with its attribution. `ground` is the accent ground's name
    (everything on it is bg1), `band` an accent band behind the title."""
    ink = "bg1" if ground else None
    quote_y, quote_h, gap = 1900000, 2400000, 300000  # the attribution sits a clear gap below the quote's box
    top = (rect(2, "Ground", (0, 0, W, H), fill="accent1") if ground else
           rect(2, "Band", (0, 0, W, 1640000), fill="accent1") if band else "")
    return (top + _title(t, 3, color=ink or ("bg1" if band else None))
            + (rect(4, "Rule", (M, 1640000, CW, 12700), fill="bg1") if ground else "" if band else _rule(4))
            + rect(5, "Quote bar", (M, 1950000, 38100, 2300000), fill=ink or "accent1")
            + ph(6, "Quote", "body", 14, (M + 300000, quote_y, CW - 300000, quote_h), [t.Q], color=ink, plain=True)
            + ph(7, "Attribution", "body", 15, (M + 300000, quote_y + quote_h + gap, CW - 300000, 600000), [t.B],
                 color=ink or "tx2", plain=True))


def _chapter(t, ground=False):
    """The chapter layouts: a band (accent band behind the title) or an accent ground."""
    ink = "bg1"
    if ground:
        return (rect(2, "Ground", (0, 0, W, H), fill="accent1") + rect(3, "Stripe", (0, 0, 228600, H), fill="bg1")
                + _heading(t, 4, "title", (900000, 1900000, 9000000, 1250000), "b", [t.T], color=ink)
                + _subtitle(t, 5, (900000, 3350000, 6000000, 500000), color=ink, autofit=True))
    return (rect(2, "Band", (0, 1500000, W, 1900000), fill="accent1")
            + _heading(t, 3, "title", (900000, 1500000, 9000000, 1900000), "ctr", [t.T], color=ink)
            + _subtitle(t, 4, (900000, 3700000, 6000000, 500000), autofit=True))


def layouts(spec):
    """[(name, shapes())] in the master's order. The title layouts' subtitle is the script line: it takes the
    spec's display font when there is one. A style's eyebrow puts an eyebrow placeholder above the title of the
    title and chapter layouts; its script subtitle sets their subtitles in the display font at its size."""
    t = _sizes(spec)
    return [
        ("Title", lambda: rect(2, "Rule", (M, 3150000, 914400, 38100), fill="accent1")
         + _heading(t, 3, "ctrTitle", (M, 1500000, CW, 1500000), "b")
         + _subtitle(t, 4, (M, 3350000, CW, 900000), font=t.D)),
        ("Title Band", lambda: rect(2, "Band", (0, 1300000, W, 2100000), fill="accent1")
         + _heading(t, 3, "ctrTitle", (M, 1400000, CW, 1900000), "ctr", [t.T], color="bg1")
         + _subtitle(t, 4, (M, 3700000, CW, 900000), font=t.D)),
        ("Title Accent", lambda: rect(2, "Ground", (0, 0, W, H), fill="accent1")
         + rect(3, "Rule", (M, 3150000, 914400, 38100), fill="bg1")
         + _heading(t, 4, "ctrTitle", (M, 1500000, CW, 1500000), "b", [t.T], color="bg1")
         + _subtitle(t, 5, (M, 3350000, CW, 900000), color="bg1", font=t.D)),
        ("Chapter", lambda: rect(2, "Stripe", (0, 0, 228600, H), fill="accent1")
         + _heading(t, 3, "title", (900000, 1900000, 9000000, 1250000), "b")
         + _subtitle(t, 4, (900000, 3350000, 6000000, 500000), autofit=True)),
        ("Chapter Band", lambda: _chapter(t)),
        ("Chapter Accent", lambda: _chapter(t, ground=True)),
        ("Agenda", lambda: _title(t) + _rule() + "".join(
            ph(10 + 2 * k, f"Number {k + 1}", "body", 20 + k, (M, 1900000 + k * 950000, 950000, 700000), [t.N],
               color="accent1", bold=True, plain=True)
            + ph(11 + 2 * k, f"Item {k + 1}", "body", 30 + k, (1650000, 1900000 + k * 950000, 9500000, 800000),
                 [t.B, t.C], plain=True) for k in range(4))),
        ("Content", lambda: _title(t) + _rule() + _source(t) + ph(5, "Content", "body", 10, content_box())),
        ("Two Content", lambda: _title(t) + _rule() + _source(t)
         + ph(5, "Left", "body", 1, content_box(M, 5300000)) + ph(6, "Right", "body", 2, content_box(6292000, 5300000))),
        ("Three Content", lambda: _title(t) + _rule() + _source(t) + "".join(
            ph(5 + k, f"Column {k + 1}", "body", 1 + k, content_box(M + k * 3746000, 3500000)) for k in range(3))),
        ("Quote", lambda: _quote(t)),
        ("Quote Band", lambda: _quote(t, band=True)),
        ("Quote Accent", lambda: _quote(t, ground=True)),
        ("Title Only", lambda: _title(t) + _rule() + _source(t)),
        ("Blank", lambda: ""),
        ("Content Left Panel", lambda: rect(2, "Panel ground", (0, 0, 4064000, H), fill="bg2")
         + _title(t, 3, x=4500000, cx=7092000) + _rule(4, x=4500000, cx=7092000)
         + ph(5, "Panel", "body", 20, (400000, 1800000, 3264000, 3950000), [t.B, spec.scale.hp(spec.scale.body[2])])
         + ph(6, "Content", "body", 1, content_box(4500000, 7092000))),
        ("Content Right Panel", lambda: rect(2, "Panel ground", (W - 4064000, 0, 4064000, H), fill="bg2")
         + _title(t, 3, cx=7000000) + _rule(4, cx=7000000)
         + ph(5, "Content", "body", 1, content_box(M, 7000000))
         + ph(6, "Panel", "body", 20, (W - 3664000, 1800000, 3264000, 3950000), [t.B, spec.scale.hp(spec.scale.body[2])])),
        # Picture layouts: a picture placeholder (idx 21 and up) over a tile. A deck built by brokkr drops an
        # unfilled placeholder, so the tile stays and the picture is placed by hand.
        ("Image Left", lambda: _picture(20, 21, (0, 0, _IMG_W, H))
         + _title(t, 3, x=5900000, cx=5692000) + _rule(4, x=5900000, cx=5692000) + _source(t, 5, x=5900000, cx=5692000)
         + ph(6, "Content", "body", 1, content_box(5900000, 5692000))),
        ("Image Right", lambda: _picture(20, 21, (W - _IMG_W, 0, _IMG_W, H))
         + _title(t, 3, cx=5692000) + _rule(4, cx=5692000) + _source(t, 5, cx=5692000)
         + ph(6, "Content", "body", 1, content_box(M, 5692000))),
        ("Image Full", lambda: _picture(20, 21, (0, 0, W, 4200000))
         + ph(3, "Title", "title", None, (M, 4350000, CW, 1300000), anchor="ctr") + _source(t)),
        ("Image Grid 2", lambda: _title(t) + _rule() + _source(t) + "".join(
            _picture(20 + 2 * k, 21 + k, (M + k * 5692000, 1800000, _IMG_W, 3950000)) for k in range(2))),
        ("Image Grid 3", lambda: _title(t) + _rule() + _source(t) + "".join(
            _picture(20 + 2 * k, 21 + k, (M + k * 3746000, 1800000, 3500000, 3950000)) for k in range(3))),
        ("Image Grid 4", lambda: _title(t) + _rule() + _source(t) + "".join(
            _picture(20 + 2 * (2 * r + c), 21 + 2 * r + c, (M + c * 5692000, 1800000 + r * 2050000, _IMG_W, 1900000))
            for r in range(2) for c in range(2))),
        ("Image Caption", lambda: _title(t) + _rule() + _source(t) + _picture(20, 21, (M, 1800000, CW, 3450000))
         + ph(6, "Caption", "body", 1, (M, 5330000, CW, 450000), [t.C], color="tx2", plain=True)),
    ]


ON_ACCENT = dict(color="bg1")  # footer and number on an accent ground
FURNITURE = {"Content Left Panel": dict(left=4500000), "Content Right Panel": dict(right=W - 4064000 - 300000),
             "Image Left": dict(left=5900000), "Image Right": dict(right=W - _IMG_W - 300000),
             "Title Accent": ON_ACCENT, "Chapter Accent": ON_ACCENT, "Quote Accent": ON_ACCENT}


def layout_xml(spec, name, shapes, furniture=None, logo=""):
    """A layout's XML: its shapes, LOGO (a picture's XML, which hides the master's shapes, the master's logo)
    and its furniture, FURNITURE's for the name unless given."""
    t = _sizes(spec)
    furniture = FURNITURE.get(name, {}) if furniture is None else furniture
    hide = ' showMasterSp="0"' if logo else ""
    return (f'<p:sldLayout {NS}{hide} preserve="1"><p:cSld name="{name}"><p:spTree>'
            f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
            f'<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/>'
            f'</a:xfrm></p:grpSpPr>{shapes}{logo}{_furniture(t, **furniture)}</p:spTree></p:cSld>'
            f'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')


def all_layouts(spec):
    """[(name, shapes(), furniture keywords, the logo's ground)]: brokkr's layouts (layouts(spec)), then the
    spec's own."""
    made = [(name, shapes, FURNITURE.get(name, {}), "accent" if name in ACCENT_LOGO else "ground")
            for name, shapes in layouts(spec)]
    return made + [(own.name, own.shapes, own.furniture_args(), own.ground) for own in spec.layouts]


_FONT_REF = '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/>'


def _master_ph(sid, name, ph_attrs, box, anchor, lst, prompt):
    anchor_attr = f' anchor="{anchor}"' if anchor else ""
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            f'<p:nvPr><p:ph {ph_attrs}/></p:nvPr></p:nvSpPr><p:spPr>{_xfrm(*box)}<a:prstGeom prst="rect"><a:avLst/>'
            f'</a:prstGeom></p:spPr><p:txBody><a:bodyPr vert="horz" lIns="91440" tIns="45720" rIns="91440" '
            f'bIns="45720" rtlCol="0"{anchor_attr}><a:noAutofit/>'
            f'</a:bodyPr>{lst}{prompt}</p:txBody></p:sp>')


def _master_shapes(t):
    furniture = lambda algn: (f'<a:lstStyle><a:lvl1pPr algn="{algn}"><a:defRPr sz="{t.C}">'  # noqa: E731
                              f'{_fill("tx2")}</a:defRPr></a:lvl1pPr></a:lstStyle>')
    prompts = "".join(f'<a:p><a:pPr lvl="{n}"/><a:r><a:rPr lang="en-US"/><a:t>{x}</a:t></a:r></a:p>'
                      for n, x in enumerate(("Click to edit Master text styles", "Second level", "Third level")))
    return (
        _master_ph(2, "Title Placeholder 1", 'type="title"', (M, 380000, CW, 1200000), "b", "<a:lstStyle/>",
                   '<a:p><a:r><a:rPr lang="en-US"/><a:t>Click to edit Master title style</a:t></a:r></a:p>')
        + _master_ph(3, "Text Placeholder 2", 'type="body" idx="1"', content_box(), None, "<a:lstStyle/>", prompts)
        + _master_ph(4, "Footer Placeholder 3", 'type="ftr" sz="quarter" idx="3"', (M, 6380000, 8000000, 340000),
                     "ctr", furniture("l"), "<a:p><a:endParaRPr lang=\"en-US\"/></a:p>")
        + _master_ph(5, "Slide Number Placeholder 4", 'type="sldNum" sz="quarter" idx="4"',
                     (W - M - 1200000, 6380000, 1200000, 340000), "ctr", furniture("r"),
                     '<a:p><a:fld id="{C1FF6DA9-008F-8B48-92A6-B652298478BF}" type="slidenum">'
                     '<a:rPr lang="en-US"/><a:t>&#8249;#&#8250;</a:t></a:fld></a:p>'))


def _tx_styles(spec, flavor):
    s = spec.scale
    bullet_font = spec.fonts.body

    def lvl(n, sz, extra="", ppr_extra="", bullet=True, color="tx1", bold=False):
        marl = 285750 * n  # a level without a bullet (the first) sits flush; the others hang from theirs
        pad = (f' marL="{marl}" indent="-285750"' if bullet and n > 0 else ' marL="0" indent="0"')
        bu = ('<a:buClr><a:schemeClr val="accent1"/></a:buClr><a:buFont typeface="' + bullet_font
              + '"/><a:buChar char="&#8226;"/>' if bullet else "<a:buNone/>")
        return (f'<a:lvl{n + 1}pPr{pad} algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" '
                f'hangingPunct="1">{ppr_extra}{bu}<a:defRPr sz="{sz}"{BOLD if bold else ""} '
                f'kern="1200">{_fill(color)}{_FONT_REF}</a:defRPr></a:lvl{n + 1}pPr>')
    title = ('<p:titleStyle>' + lvl(0, s.hp(s.title), bullet=False, bold=True, color=flavor.title_slot,
                                    ppr_extra='<a:lnSpc><a:spcPct val="100000"/></a:lnSpc>'
                                              '<a:spcBef><a:spcPct val="0"/></a:spcBef>')
             .replace(_FONT_REF, _FONT_REF.replace("mn", "mj")) + '</p:titleStyle>')
    floor = s.hp(s.caption)  # deeper levels take the caption size
    body = "<p:bodyStyle>" + "".join(
        lvl(n, s.hp(s.body[n + 1]) if n + 1 in s.body else floor, bullet=n > 0,
            ppr_extra=f'<a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="{1000 if n == 0 else 600}"/>'
                      f'</a:spcBef>') for n in range(9)) + "</p:bodyStyle>"
    other = "<p:otherStyle>" + "".join(lvl(n, floor, bullet=False) for n in range(9)) + "</p:otherStyle>"
    return f'<p:txStyles {NS}>{title}{body}{other}</p:txStyles>'


def theme_colors(flavor):
    """{slot: '#HEX'} for the theme's twelve color slots, in the theme's order. The flavor names its colors by
    place (bg1, tx1, bg2, tx2); a dark flavor puts its ground in the dark slots, a light one in the light ones."""
    th = flavor.theme
    grounds = ({"dk1": "bg1", "lt1": "tx1", "dk2": "bg2", "lt2": "tx2"} if flavor.dark else
               {"dk1": "tx1", "lt1": "bg1", "dk2": "tx2", "lt2": "bg2"})
    slots = {k: th[v] for k, v in grounds.items()} | {
        k: th[k] for k in ("accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink")}
    return {slot: value.upper() for slot, value in slots.items()}


def build_master(dest, spec, flavor):
    """DEST/master.pptx from python-pptx's default template: the theme, the color map, the master's shapes and
    text styles, and the layouts."""
    from pptx import Presentation
    from pptx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
    from pptx.opc.packuri import PackURI
    from pptx.oxml import parse_xml
    from pptx.parts.slide import SlideLayoutPart
    label = flavor.name.title()
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    master = prs.slide_masters[0]
    theme = master.part.part_related_by(RT.THEME)
    scheme = "".join(f'<a:{k}><a:srgbClr val="{v[1:].upper()}"/></a:{k}>' for k, v in theme_colors(flavor).items())
    blob = re.sub(rb"<a:clrScheme .*?</a:clrScheme>",
                  f'<a:clrScheme name="{flavor.scheme or spec.title + " " + label}">{scheme}</a:clrScheme>'.encode(),
                  theme.blob, flags=re.S)
    for side, font in (("major", spec.fonts.heading), ("minor", spec.fonts.body)):  # the scripts' own fonts stay
        blob = re.sub(rb'(<a:%sFont>\s*<a:latin typeface=")[^"]*(")' % side.encode(),
                      rb"\g<1>" + font.encode() + rb"\g<2>", blob)
    theme._blob = re.sub(rb'<a:theme ([^>]*)name="[^"]*"',
                         rb'<a:theme \g<1>name="' + f"{spec.title} {label}".encode() + b'"', blob)
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    root = master._element
    clr = root.find(f"{P}clrMap")
    pairs = {"bg1": "dk1", "tx1": "lt1", "bg2": "dk2", "tx2": "lt2"} if flavor.dark else {
        "bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
    for k, v in pairs.items():
        clr.set(k, v)
    tree = root.find(f"{P}cSld/{P}spTree")
    for sp in tree.findall(f"{P}sp"):
        tree.remove(sp)
    for el in parse_xml(f"<p:spTree {NS}>{_master_shapes(_sizes(spec))}</p:spTree>"):
        tree.append(el)
    logo = flavor.logo
    box = logo_box(logo) if logo is not None else None

    def logo_xml(part, on):
        """The logo's picture on PART for ON, its image related to the part; "" without a logo."""
        if logo is None:
            return ""
        rid = part.get_or_add_image_part(str(logo_image(logo, flavor.dark, on)))[1]
        return picture(LOGO_ID, "Logo", box, rid, user_drawn=True)

    if logo is not None:
        tree.append(parse_xml(f"<p:spTree {NS}>{logo_xml(master.part, 'ground')}</p:spTree>")[0])
        clear_of_logo(root, box)
    root.replace(root.find(f"{P}txStyles"), parse_xml(_tx_styles(spec, flavor)))
    ids = root.find(f"{P}sldLayoutIdLst")
    rids = [e.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id") for e in ids]
    made = all_layouts(spec)
    assert len(rids) <= len(made)  # the stock template's layouts are reused, the rest are made

    def fill(part, name, shapes, furniture, on):
        el = parse_xml(layout_xml(spec, name, shapes(), furniture, logo_xml(part, on)).encode())
        if logo is not None:
            clear_of_logo(el, box)
        part._element = el

    for rid, (name, shapes, furniture, on) in zip(rids, made):
        fill(master.part.related_part(rid), name, shapes, furniture, on)
    next_id = max(int(e.get("id")) for e in ids) + 1
    for n, (name, shapes, furniture, on) in enumerate(made[len(rids):], len(rids) + 1):
        part = SlideLayoutPart.load(PackURI(f"/ppt/slideLayouts/slideLayout{n}.xml"), CT.PML_SLIDE_LAYOUT,
                                    prs.part.package, layout_xml(spec, name, shapes(), furniture).encode())
        part.relate_to(master.part, RT.SLIDE_MASTER)
        if logo is not None:
            fill(part, name, shapes, furniture, on)
        entry = parse_xml(f'<p:sldLayoutId {NS} id="{next_id}" r:id="{master.part.relate_to(part, RT.SLIDE_LAYOUT)}"/>')
        ids.append(entry)
        next_id += 1
    save(prs, dest / "master.pptx", f"{spec.title} {label} master")
