"""The XML pieces the master, its layouts and the kit's compositions are drawn with, in scheme colors only.

Every measure is in EMU on a 16:9 slide; a size is in hundredths of a point; a color is a scheme color name
(bg1, tx1, bg2, tx2, accent1 to accent6), so one drawing serves every flavor of every package; only a style's
palette color, resolved per flavor, comes as #RRGGBB.
"""
import re

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
W, H = 12192000, 6858000
M, CW = 600000, 10992000  # the side margin and the width between the margins
BOLD = ' b="1"'  # the attribute of a bold run or list level


def _xfrm(x, y, cx, cy, tag="a:xfrm", extra=""):
    return f'<{tag}{extra}><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></{tag}>'


def _clr(color, inner=""):
    """A color element: a scheme slot's name, or a style's palette color resolved to #RRGGBB."""
    if color.startswith("#"):
        return f'<a:srgbClr val="{color[1:].upper()}">{inner}</a:srgbClr>' if inner else f'<a:srgbClr val="{color[1:].upper()}"/>'
    return f'<a:schemeClr val="{color}">{inner}</a:schemeClr>' if inner else f'<a:schemeClr val="{color}"/>'


def _fill(color):
    return f"<a:solidFill>{_clr(color)}</a:solidFill>" if color else ""


def _latin(font):
    return f'<a:latin typeface="{font}"/>' if font else ""


def _lst(sizes, color=None, bold=False, plain=False, algn=None, font=None, rpr="", ppr=""):
    """A list style: one level per size; plain levels have no bullet and no indent; `font` sets the typeface;
    `rpr` adds run attributes (an eyebrow's cap and spc), `ppr` paragraph properties before the bullet's."""
    if not sizes:
        return "<a:lstStyle/>"
    lv = ""
    for n, sz in enumerate(sizes, 1):
        attrs = (' marL="0" indent="0"' if plain else "") + (f' algn="{algn}"' if algn else "")
        lv += (f'<a:lvl{n}pPr{attrs}>{ppr}{"<a:buNone/>" if plain else ""}'
               f'<a:defRPr sz="{sz}"{BOLD if bold else ""}{rpr}>{_fill(color)}{_latin(font)}</a:defRPr>'
               f'</a:lvl{n}pPr>')
    return f"<a:lstStyle>{lv}</a:lstStyle>"


def ph(sid, name, kind, idx, box, sizes=(), color=None, bold=False, plain=False, algn=None, anchor=None,
       autofit=False, font=None, rpr="", ppr=""):
    """A layout placeholder: kind is title, ctrTitle, subTitle, body, ftr or sldNum; `rpr` adds run attributes
    to its levels, `ppr` paragraph properties."""
    attrs = (f' type="{kind}"' if kind != "obj" else "") + (f' idx="{idx}"' if idx is not None else "")
    inner = "<a:spAutoFit/>" if autofit else ""
    anchor_attr = f' anchor="{anchor}"' if anchor else ""
    body = f"<a:bodyPr{anchor_attr}>{inner}</a:bodyPr>" if (anchor or autofit) else "<a:bodyPr/>"
    if kind == "sldNum":
        para = ('<a:p><a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum">'
                '<a:rPr lang="en-US"/><a:t>&#8249;#&#8250;</a:t></a:fld></a:p>')
    else:
        para = "<a:p/>"
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            f'<p:nvPr><p:ph{attrs}/></p:nvPr></p:nvSpPr><p:spPr>{_xfrm(*box)}</p:spPr>'
            f'<p:txBody>{body}{_lst(sizes, color, bold, plain, algn, font, rpr, ppr)}{para}</p:txBody></p:sp>')


def rect(sid, name, box, fill=None, geom="rect", line=None, paras=(), txbox=False, algn=None, ppr="",
         anchor=None, nowrap=False, av="", effects="", rpr="", font=None, ext=""):
    """A drawn shape. paras are (text, size in hundredths of a point[, bold[, scheme color]]); nowrap keeps the
    text on one line (a number in a small circle). av is the geometry's adjust values (a:gd elements), effects
    the shape's a:effectLst, rpr more attributes for every run (an eyebrow's cap and spc), font the typeface of
    every run (a script line's display font), ext an a:extLst for its drawing properties (PILL_EXT)."""
    ln = f'<a:ln w="12700">{_fill(line)}</a:ln>' if line else ("<a:ln><a:noFill/></a:ln>" if fill else "")
    av_lst = f"<a:avLst>{av}</a:avLst>" if av else "<a:avLst/>"
    sp_pr = f'<p:spPr>{_xfrm(*box)}<a:prstGeom prst="{geom}">{av_lst}</a:prstGeom>' + (
        _fill(fill) if fill else ("<a:noFill/>" if txbox else "")) + f"{ln}{effects}</p:spPr>"
    tx = ""
    if paras or not txbox:
        ps = ""
        for text, sz, *rest in paras:
            bold, color = (rest + [False, None])[:2]
            p_pr = (f'<a:pPr algn="{algn}">{ppr}</a:pPr>' if algn else (f"<a:pPr>{ppr}</a:pPr>" if ppr else ""))
            ps += (f'<a:p>{p_pr}<a:r><a:rPr lang="en-US" sz="{sz}"{BOLD if bold else ""}{rpr}>'
                   f'{_fill(color)}{_latin(font)}</a:rPr><a:t>{text}</a:t></a:r><a:endParaRPr lang="en-US" sz="{sz}"/></a:p>')
        body = ('wrap="none"' if nowrap else 'wrap="square"') + (f' anchor="{anchor}"' if anchor else "")
        tx = f'<p:txBody><a:bodyPr {body}/><a:lstStyle/>{ps or "<a:p/>"}</p:txBody>'
    nv = '<p:cNvSpPr txBox="1"/>' if txbox else "<p:cNvSpPr/>"
    cnv = f'<p:cNvPr id="{sid}" name="{name}">{ext}</p:cNvPr>' if ext else f'<p:cNvPr id="{sid}" name="{name}"/>'
    return f'<p:sp><p:nvSpPr>{cnv}{nv}<p:nvPr/></p:nvSpPr>{sp_pr}{tx}</p:sp>'


def text(sid, name, box, paras, algn=None, ppr="", anchor=None, rpr="", font=None):
    return rect(sid, name, box, paras=paras, txbox=True, algn=algn, ppr=ppr, anchor=anchor, rpr=rpr, font=font)


def picture(sid, name, box, rid, user_drawn=False):
    """A picture of the image at relationship RID, stretched to BOX; user_drawn marks a layout's or a master's
    own picture, which a slide shows and does not take over."""
    nv = '<p:nvPr userDrawn="1"/>' if user_drawn else "<p:nvPr/>"
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/>'
            f'</p:cNvPicPr>{nv}</p:nvPicPr><p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/>'
            f'</a:stretch></p:blipFill><p:spPr>{_xfrm(*box)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'</p:spPr></p:pic>')


def group(sid, name, children):
    boxes = [tuple(int(v) for v in re.search(r'<a:off x="(\d+)" y="(\d+)"/><a:ext cx="(\d+)" cy="(\d+)"/>',
                                              c).groups()) for c in children]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    ext = f'<a:off x="{x0}" y="{y0}"/><a:ext cx="{x1 - x0}" cy="{y1 - y0}"/>'
    return (f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm>{ext}<a:chOff x="{x0}" y="{y0}"/><a:chExt cx="{x1 - x0}" cy="{y1 - y0}"/>'
            f'</a:xfrm></p:grpSpPr>{"".join(children)}</p:grpSp>')


def content_box(x=M, cx=CW):
    """(x, y, cx, cy) of the content placeholder: the area under the title rule."""
    return (x, 1800000, cx, 3950000)


# --- the style hooks (builder/style.py): every helper draws exactly rect() when the style is None ---------------

PILL = 50000  # a roundRect's largest adjust value: half the shorter side, a fully rounded end
PILL_URI = "{31A1CE44-7335-4E81-82B5-8604C1779BC8}"  # a:ext on a badge, tag or chip drawn as a pill
PILL_NS = "urn:brokkr:pill"
PILL_EXT = f'<a:extLst><a:ext uri="{PILL_URI}"><bp:pill xmlns:bp="{PILL_NS}"/></a:ext></a:extLst>'


def _round(radius, box):
    """The roundRect adjust value of RADIUS on BOX: the radius as a share of the shorter side, in 1/100000."""
    return min(PILL, round(radius * 100000 / max(1, min(box[2], box[3]))))


def _rounded(radius, box):
    return dict(geom="roundRect", av=f'<a:gd name="adj" fmla="val {_round(radius, box)}"/>') if radius else {}


def shadow_xml(shadow):
    """The a:effectLst of an outer shadow (style.Shadow): its blur, distance and direction, its color a scheme
    slot (or a resolved palette color) at its opacity."""
    alpha = f'<a:alpha val="{round(shadow.alpha * 100000)}"/>'
    return (f'<a:effectLst><a:outerShdw blurRad="{shadow.blur}" dist="{shadow.distance}" '
            f'dir="{round(shadow.direction * 60000)}" algn="t" rotWithShape="0">{_clr(shadow.slot, alpha)}'
            f'</a:outerShdw></a:effectLst>')


def card(sid, name, box, style, fill="bg2", **kw):
    """A card: the panel-colored sheet a text sits on. A style rounds it by card_radius, fills it in card_fill,
    draws a card_border around it and its shadow under it. A card in another fill than bg2 (an accent card with
    light text on it) keeps its fill."""
    if style is None:
        return rect(sid, name, box, fill=fill, **kw)
    extra = _rounded(style.card_radius, box)
    if style.shadow:
        extra["effects"] = shadow_xml(style.shadow)
    line = kw.pop("line", None)
    fill = style.card_fill if style.card_fill and fill == "bg2" else fill
    return rect(sid, name, box, fill=fill, line=style.card_border or line, **extra, **kw)


def panel(sid, name, box, style, fill="bg2", **kw):
    """A panel: a ground behind a column or a row. A style rounds it by panel_radius."""
    if style is None:
        return rect(sid, name, box, fill=fill, **kw)
    return rect(sid, name, box, fill=fill, **_rounded(style.panel_radius, box), **kw)


def bar(sid, name, box, style, fill="accent1", radius=None):
    """An accent bar along a card's edge (horizontal when wider than high). On a rounded card it keeps off the
    corners: it runs along the straight part of the edge, RADIUS in (default the card radius) at each end."""
    r = (style.card_radius if radius is None else radius) if style is not None else 0
    x, y, cx, cy = box
    if r and cx >= cy and cx > 2 * r:
        box = (x + r, y, cx - 2 * r, cy)
    elif r and cy > cx and cy > 2 * r:
        box = (x, y + r, cx, cy - 2 * r)
    return rect(sid, name, box, fill=fill)


def badge(sid, name, box, style, geom="rect", **kw):
    """A number badge, a circle or a square with a number. A style with pills draws it fully rounded and marks it
    (PILL_EXT), so deck check measures its text against the pill; a card or a panel as round is not one."""
    if style is not None and style.pills:
        return rect(sid, name, box, geom="roundRect", av=f'<a:gd name="adj" fmla="val {PILL}"/>', ext=PILL_EXT, **kw)
    return rect(sid, name, box, geom=geom, **kw)


def tag(sid, name, box, style, **kw):
    """A tag or a chip: a short label on a small ground. A style with pills draws it fully rounded."""
    return badge(sid, name, box, style, **kw)


def eyebrow_rpr(eyebrow, size):
    """The run attributes of an eyebrow (style.Eyebrow) at SIZE, in hundredths of a point: its capitals and its
    letter spacing, which a:rPr takes in hundredths of a point."""
    if eyebrow is None:
        return ""
    spc = round(eyebrow.spacing * size)
    return (' cap="all"' if eyebrow.caps else "") + (f' spc="{spc}"' if spc else "")
