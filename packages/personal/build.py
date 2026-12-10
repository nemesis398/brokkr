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

Each flavor gets, made from python-pptx's default template and the source alone:
master.pptx (16:9, JetBrains Mono, twenty-four layouts), kits/personal.pptx with its
compositions, library/index.json, an empty library/pictograms/index.json, tokens.json (the
source with the flavor's colors, the master's theme and layouts), design.yaml, doc-template.docx,
sheet-template.xltx, fonts/ (JetBrains Mono and its OFL.txt), art/mark.svg and signature.html and .txt.
Every file is repeatable: a rebuild gives the same bytes.

The kit's compositions are made by the modules in compositions/ (one per kind, see its __init__.py), and
library/index.json lists them with title, tags, kind and the path of their render. The renders (one PNG per
composition, library/renders/) are a separate step, `--renders`, because they need podman and the Document
Builder; a build keeps the ones that are there and the rebuild test leaves them out.

Both flavors share one drawing. It names colors by their place in the theme (bg1 is the
ground, tx1 the text, bg2 a panel, tx2 the muted text, accent1 the accent), and each
flavor's theme fills those places: Mocha's master maps them to its dark slots, Latte's to
its light ones. The type scale is the one ruled for slides: title 36 pt, body 20 pt,
caption 14 pt, display number 72 pt.
"""
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from copy import copy
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
W, H = 12192000, 6858000
FONT = "JetBrains Mono"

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

# What each flavor puts in the theme's four ground slots. The master's color map decides which
# of them is the ground: Mocha is dark, so bg1 is dk1; Latte is light, so bg1 is lt1.
FLAVORS = {
    "mocha": {"dk1": "base", "lt1": "text", "dk2": "surface0", "lt2": "subtext1", "dark": True,
              "code_ground": "surface0"},
    "latte": {"dk1": "text", "lt1": "base", "dk2": "subtext1", "lt2": "surface0", "dark": False,
              "code_ground": "mantle"},
}
# The theme's other slots, the same in both: the diagram categories' order (accent, blue, green, teal,
# pink, lavender), a link in blue and a followed link in the accent.
THEME_COLORS = {"accent1": "mauve", "accent2": "blue", "accent3": "green", "accent4": "teal", "accent5": "pink",
                "accent6": "lavender", "hlink": "blue", "folHlink": "mauve"}

# The slide type scale, in hundredths of a point.
TITLE_PT, CAPTION_PT, DISPLAY_PT, QUOTE_PT = 3600, 1400, 7200, 2800
BODY = {1: 2000, 2: 1800, 3: 1600}  # deeper levels take the caption size
BODY_FLOOR = CAPTION_PT
M, CW = 600000, 10992000  # the side margin and the width between the margins
BOLD = ' b="1"'  # the attribute of a bold run or list level
FIXED = datetime(2026, 1, 1)  # the date written into the files, so a rebuild is the same bytes


# --- XML pieces ---------------------------------------------------------------

def _xfrm(x, y, cx, cy, tag="a:xfrm", extra=""):
    return f'<{tag}{extra}><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></{tag}>'


def _fill(color):
    return f'<a:solidFill><a:schemeClr val="{color}"/></a:solidFill>' if color else ""


def _lst(sizes, color=None, bold=False, plain=False, algn=None):
    """A list style: one level per size; plain levels have no bullet and no indent."""
    if not sizes:
        return "<a:lstStyle/>"
    lv = ""
    for n, sz in enumerate(sizes, 1):
        attrs = (' marL="0" indent="0"' if plain else "") + (f' algn="{algn}"' if algn else "")
        lv += (f'<a:lvl{n}pPr{attrs}>{"<a:buNone/>" if plain else ""}'
               f'<a:defRPr sz="{sz}"{BOLD if bold else ""}>{_fill(color)}</a:defRPr>'
               f'</a:lvl{n}pPr>')
    return f"<a:lstStyle>{lv}</a:lstStyle>"


def ph(sid, name, kind, idx, box, sizes=(), color=None, bold=False, plain=False, algn=None, anchor=None,
       autofit=False):
    """A layout placeholder: kind is title, ctrTitle, subTitle, body, ftr or sldNum."""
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
            f'<p:txBody>{body}{_lst(sizes, color, bold, plain, algn)}{para}</p:txBody></p:sp>')


def rect(sid, name, box, fill=None, geom="rect", line=None, paras=(), txbox=False, algn=None, ppr="",
         anchor=None, nowrap=False):
    """A drawn shape. paras are (text, size in hundredths of a point[, bold[, scheme color]]); nowrap keeps the
    text on one line (a number in a small circle)."""
    ln = f'<a:ln w="12700">{_fill(line)}</a:ln>' if line else ("<a:ln><a:noFill/></a:ln>" if fill else "")
    sp_pr = f'<p:spPr>{_xfrm(*box)}<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom>' + (
        _fill(fill) if fill else ("<a:noFill/>" if txbox else "")) + f"{ln}</p:spPr>"
    tx = ""
    if paras or not txbox:
        ps = ""
        for text, sz, *rest in paras:
            bold, color = (rest + [False, None])[:2]
            p_pr = (f'<a:pPr algn="{algn}">{ppr}</a:pPr>' if algn else (f"<a:pPr>{ppr}</a:pPr>" if ppr else ""))
            ps += (f'<a:p>{p_pr}<a:r><a:rPr lang="en-US" sz="{sz}"{BOLD if bold else ""}>'
                   f'{_fill(color)}</a:rPr><a:t>{text}</a:t></a:r><a:endParaRPr lang="en-US" sz="{sz}"/></a:p>')
        body = ('wrap="none"' if nowrap else 'wrap="square"') + (f' anchor="{anchor}"' if anchor else "")
        tx = f'<p:txBody><a:bodyPr {body}/><a:lstStyle/>{ps or "<a:p/>"}</p:txBody>'
    nv = '<p:cNvSpPr txBox="1"/>' if txbox else "<p:cNvSpPr/>"
    return f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/>{nv}<p:nvPr/></p:nvSpPr>{sp_pr}{tx}</p:sp>'


def text(sid, name, box, paras, algn=None, ppr="", anchor=None):
    return rect(sid, name, box, paras=paras, txbox=True, algn=algn, ppr=ppr, anchor=anchor)


def group(sid, name, children):
    boxes = [tuple(int(v) for v in re.search(r'<a:off x="(\d+)" y="(\d+)"/><a:ext cx="(\d+)" cy="(\d+)"/>',
                                              c).groups()) for c in children]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    ext = f'<a:off x="{x0}" y="{y0}"/><a:ext cx="{x1 - x0}" cy="{y1 - y0}"/>'
    return (f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm>{ext}<a:chOff x="{x0}" y="{y0}"/><a:chExt cx="{x1 - x0}" cy="{y1 - y0}"/>'
            f'</a:xfrm></p:grpSpPr>{"".join(children)}</p:grpSp>')


# --- the master -----------------------------------------------------------------

def _furniture(left=M, right=W - M, n=90, color=None):
    """The footer, left, and the slide number, right, between `left` and `right`; `color` is for a ground."""
    return (ph(n, "Footer", "ftr", 11, (left, 6380000, right - left - 1300000, 340000), [CAPTION_PT], color=color,
               algn="l")
            + ph(n + 1, "Slide Number", "sldNum", 12, (right - 1200000, 6380000, 1200000, 340000), [CAPTION_PT],
                 color=color, algn="r"))


def _title(n=2, x=M, cx=CW, color=None):
    return ph(n, "Title", "title", None, (x, 380000, cx, 1200000), [TITLE_PT] if color else (), color=color)


def _rule(n=3, x=M, cx=CW):
    """A hairline under the title, in the panel color."""
    return rect(n, "Rule", (x, 1640000, cx, 12700), fill="bg2")


def _source(n=4, x=M, cx=CW):
    return ph(n, "Source", "body", 13, (x, 5850000, cx, 380000), [CAPTION_PT], color="tx2", plain=True)


def _content_box(x=M, cx=CW):
    return (x, 1800000, cx, 3950000)


def _picture(n, idx, box):
    """A picture placeholder over a panel-colored tile, so a layout reads right before its picture is placed."""
    return rect(n, "Picture ground", box, fill="bg2") + ph(n + 1, f"Picture {idx - 20}", "pic", idx, box)


def _quote(ground=False, band=False):
    """The quote layouts: the title, and the quote with its attribution. `ground` is the accent ground's name
    (everything on it is bg1), `band` an accent band behind the title."""
    ink = "bg1" if ground else None
    quote_y, quote_h, gap = 1900000, 2400000, 300000  # the attribution sits a clear gap below the quote's box
    top = (rect(2, "Ground", (0, 0, W, H), fill="accent1") if ground else
           rect(2, "Band", (0, 0, W, 1640000), fill="accent1") if band else "")
    return (top + _title(3, color=ink or ("bg1" if band else None))
            + (rect(4, "Rule", (M, 1640000, CW, 12700), fill="bg1") if ground else "" if band else _rule(4))
            + rect(5, "Quote bar", (M, 1950000, 38100, 2300000), fill=ink or "accent1")
            + ph(6, "Quote", "body", 14, (M + 300000, quote_y, CW - 300000, quote_h), [QUOTE_PT], color=ink, plain=True)
            + ph(7, "Attribution", "body", 15, (M + 300000, quote_y + quote_h + gap, CW - 300000, 600000), [2000],
                 color=ink or "tx2", plain=True))


def _chapter(ground=False):
    """The chapter layouts: a band (accent band behind the title) or an accent ground."""
    ink = "bg1"
    if ground:
        return (rect(2, "Ground", (0, 0, W, H), fill="accent1") + rect(3, "Stripe", (0, 0, 228600, H), fill="bg1")
                + ph(4, "Title", "title", None, (900000, 1900000, 9000000, 1250000), [TITLE_PT], color=ink, anchor="b")
                + ph(5, "Subtitle", "subTitle", 1, (900000, 3350000, 6000000, 500000), [2000], color=ink, plain=True,
                     autofit=True))
    return (rect(2, "Band", (0, 1500000, W, 1900000), fill="accent1")
            + ph(3, "Title", "title", None, (900000, 1500000, 9000000, 1900000), [TITLE_PT], color=ink, anchor="ctr")
            + ph(4, "Subtitle", "subTitle", 1, (900000, 3700000, 6000000, 500000), [2000], plain=True, autofit=True))


_IMG_W, _GAP = 5300000, 600000  # the width of a picture beside text, and of a half-width column


LAYOUTS = [
    ("Title", lambda: rect(2, "Rule", (M, 3150000, 914400, 38100), fill="accent1")
     + ph(3, "Title", "ctrTitle", None, (M, 1500000, CW, 1500000), anchor="b")
     + ph(4, "Subtitle", "subTitle", 1, (M, 3350000, CW, 900000), [2000], plain=True)),
    ("Title Band", lambda: rect(2, "Band", (0, 1300000, W, 2100000), fill="accent1")
     + ph(3, "Title", "ctrTitle", None, (M, 1400000, CW, 1900000), [TITLE_PT], color="bg1", anchor="ctr")
     + ph(4, "Subtitle", "subTitle", 1, (M, 3700000, CW, 900000), [2000], plain=True)),
    ("Title Accent", lambda: rect(2, "Ground", (0, 0, W, H), fill="accent1")
     + rect(3, "Rule", (M, 3150000, 914400, 38100), fill="bg1")
     + ph(4, "Title", "ctrTitle", None, (M, 1500000, CW, 1500000), [TITLE_PT], color="bg1", anchor="b")
     + ph(5, "Subtitle", "subTitle", 1, (M, 3350000, CW, 900000), [2000], color="bg1", plain=True)),
    ("Chapter", lambda: rect(2, "Stripe", (0, 0, 228600, H), fill="accent1")
     + ph(3, "Title", "title", None, (900000, 1900000, 9000000, 1250000), anchor="b")
     + ph(4, "Subtitle", "subTitle", 1, (900000, 3350000, 6000000, 500000), [2000], plain=True, autofit=True)),
    ("Chapter Band", lambda: _chapter()),
    ("Chapter Accent", lambda: _chapter(ground=True)),
    ("Agenda", lambda: _title() + _rule() + "".join(
        ph(10 + 2 * k, f"Number {k + 1}", "body", 20 + k, (M, 1900000 + k * 950000, 950000, 700000), [2800],
           color="accent1", bold=True, plain=True)
        + ph(11 + 2 * k, f"Item {k + 1}", "body", 30 + k, (1650000, 1900000 + k * 950000, 9500000, 800000),
             [2000, CAPTION_PT], plain=True) for k in range(4))),
    ("Content", lambda: _title() + _rule() + _source() + ph(5, "Content", "body", 10, _content_box())),
    ("Two Content", lambda: _title() + _rule() + _source()
     + ph(5, "Left", "body", 1, _content_box(M, 5300000)) + ph(6, "Right", "body", 2, _content_box(6292000, 5300000))),
    ("Three Content", lambda: _title() + _rule() + _source() + "".join(
        ph(5 + k, f"Column {k + 1}", "body", 1 + k, _content_box(M + k * 3746000, 3500000)) for k in range(3))),
    ("Quote", lambda: _quote()),
    ("Quote Band", lambda: _quote(band=True)),
    ("Quote Accent", lambda: _quote(ground=True)),
    ("Title Only", lambda: _title() + _rule() + _source()),
    ("Blank", lambda: ""),
    ("Content Left Panel", lambda: rect(2, "Panel ground", (0, 0, 4064000, H), fill="bg2")
     + _title(3, x=4500000, cx=7092000) + _rule(4, x=4500000, cx=7092000)
     + ph(5, "Panel", "body", 20, (400000, 1800000, 3264000, 3950000), [2000, 1800])
     + ph(6, "Content", "body", 1, _content_box(4500000, 7092000))),
    ("Content Right Panel", lambda: rect(2, "Panel ground", (W - 4064000, 0, 4064000, H), fill="bg2")
     + _title(3, cx=7000000) + _rule(4, cx=7000000)
     + ph(5, "Content", "body", 1, _content_box(M, 7000000))
     + ph(6, "Panel", "body", 20, (W - 3664000, 1800000, 3264000, 3950000), [2000, 1800])),
    # Picture layouts: a picture placeholder (idx 21 and up) over a tile. A deck built by brokkr drops an
    # unfilled placeholder, so the tile stays and the picture is placed by hand.
    ("Image Left", lambda: _picture(20, 21, (0, 0, _IMG_W, H))
     + _title(3, x=5900000, cx=5692000) + _rule(4, x=5900000, cx=5692000) + _source(5, x=5900000, cx=5692000)
     + ph(6, "Content", "body", 1, _content_box(5900000, 5692000))),
    ("Image Right", lambda: _picture(20, 21, (W - _IMG_W, 0, _IMG_W, H))
     + _title(3, cx=5692000) + _rule(4, cx=5692000) + _source(5, cx=5692000)
     + ph(6, "Content", "body", 1, _content_box(M, 5692000))),
    ("Image Full", lambda: _picture(20, 21, (0, 0, W, 4200000))
     + ph(3, "Title", "title", None, (M, 4350000, CW, 1300000), anchor="ctr") + _source()),
    ("Image Grid 2", lambda: _title() + _rule() + _source() + "".join(
        _picture(20 + 2 * k, 21 + k, (M + k * 5692000, 1800000, _IMG_W, 3950000)) for k in range(2))),
    ("Image Grid 3", lambda: _title() + _rule() + _source() + "".join(
        _picture(20 + 2 * k, 21 + k, (M + k * 3746000, 1800000, 3500000, 3950000)) for k in range(3))),
    ("Image Grid 4", lambda: _title() + _rule() + _source() + "".join(
        _picture(20 + 2 * (2 * r + c), 21 + 2 * r + c, (M + c * 5692000, 1800000 + r * 2050000, _IMG_W, 1900000))
        for r in range(2) for c in range(2))),
    ("Image Caption", lambda: _title() + _rule() + _source() + _picture(20, 21, (M, 1800000, CW, 3450000))
     + ph(6, "Caption", "body", 1, (M, 5330000, CW, 450000), [CAPTION_PT], color="tx2", plain=True)),
]
ON_ACCENT = dict(color="bg1")  # footer and number on an accent ground
FURNITURE = {"Content Left Panel": dict(left=4500000), "Content Right Panel": dict(right=W - 4064000 - 300000),
             "Image Left": dict(left=5900000), "Image Right": dict(right=W - _IMG_W - 300000),
             "Title Accent": ON_ACCENT, "Chapter Accent": ON_ACCENT, "Quote Accent": ON_ACCENT}


def _layout_xml(name, shapes):
    return (f'<p:sldLayout {NS} preserve="1"><p:cSld name="{name}"><p:spTree><p:nvGrpSpPr>'
            f'<p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
            f'<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/>'
            f'</a:xfrm></p:grpSpPr>{shapes}{_furniture(**FURNITURE.get(name, {}))}</p:spTree></p:cSld>'
            f'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')


_FONT_REF = '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/>'


def _master_ph(sid, name, ph_attrs, box, anchor, lst, prompt):
    anchor_attr = f' anchor="{anchor}"' if anchor else ""
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            f'<p:nvPr><p:ph {ph_attrs}/></p:nvPr></p:nvSpPr><p:spPr>{_xfrm(*box)}<a:prstGeom prst="rect"><a:avLst/>'
            f'</a:prstGeom></p:spPr><p:txBody><a:bodyPr vert="horz" lIns="91440" tIns="45720" rIns="91440" '
            f'bIns="45720" rtlCol="0"{anchor_attr}><a:noAutofit/>'
            f'</a:bodyPr>{lst}{prompt}</p:txBody></p:sp>')


def _master_shapes():
    furniture = lambda algn: (f'<a:lstStyle><a:lvl1pPr algn="{algn}"><a:defRPr sz="{CAPTION_PT}">'
                              f'{_fill("tx2")}</a:defRPr></a:lvl1pPr></a:lstStyle>')
    prompts = "".join(f'<a:p><a:pPr lvl="{n}"/><a:r><a:rPr lang="en-US"/><a:t>{t}</a:t></a:r></a:p>'
                      for n, t in enumerate(("Click to edit Master text styles", "Second level", "Third level")))
    return (
        _master_ph(2, "Title Placeholder 1", 'type="title"', (M, 380000, CW, 1200000), "b", "<a:lstStyle/>",
                   '<a:p><a:r><a:rPr lang="en-US"/><a:t>Click to edit Master title style</a:t></a:r></a:p>')
        + _master_ph(3, "Text Placeholder 2", 'type="body" idx="1"', _content_box(), None, "<a:lstStyle/>", prompts)
        + _master_ph(4, "Footer Placeholder 3", 'type="ftr" sz="quarter" idx="3"', (M, 6380000, 8000000, 340000),
                     "ctr", furniture("l"), "<a:p><a:endParaRPr lang=\"en-US\"/></a:p>")
        + _master_ph(5, "Slide Number Placeholder 4", 'type="sldNum" sz="quarter" idx="4"',
                     (W - M - 1200000, 6380000, 1200000, 340000), "ctr", furniture("r"),
                     '<a:p><a:fld id="{C1FF6DA9-008F-8B48-92A6-B652298478BF}" type="slidenum">'
                     '<a:rPr lang="en-US"/><a:t>&#8249;#&#8250;</a:t></a:fld></a:p>'))


def _tx_styles():
    def lvl(n, sz, extra="", ppr_extra="", bullet=True, color="tx1", bold=False):
        marl = 285750 * n  # a level without a bullet (the first) sits flush; the others hang from theirs
        pad = (f' marL="{marl}" indent="-285750"' if bullet and n > 0 else ' marL="0" indent="0"')
        bu = ('<a:buClr><a:schemeClr val="accent1"/></a:buClr><a:buFont typeface="'+FONT+'"/><a:buChar char="&#8226;"/>'
              if bullet else "<a:buNone/>")
        return (f'<a:lvl{n + 1}pPr{pad} algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" '
                f'hangingPunct="1">{ppr_extra}{bu}<a:defRPr sz="{sz}"{BOLD if bold else ""} '
                f'kern="1200">{_fill(color)}{_FONT_REF}</a:defRPr></a:lvl{n + 1}pPr>')
    title = ('<p:titleStyle>' + lvl(0, TITLE_PT, bullet=False, bold=True,
                                    ppr_extra='<a:lnSpc><a:spcPct val="100000"/></a:lnSpc>'
                                              '<a:spcBef><a:spcPct val="0"/></a:spcBef>')
             .replace(_FONT_REF, _FONT_REF.replace("mn", "mj")) + '</p:titleStyle>')
    body = "<p:bodyStyle>" + "".join(
        lvl(n, BODY.get(n + 1, BODY_FLOOR), bullet=n > 0,
            ppr_extra=f'<a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="{1000 if n == 0 else 600}"/>'
                      f'</a:spcBef>') for n in range(9)) + "</p:bodyStyle>"
    other = "<p:otherStyle>" + "".join(lvl(n, CAPTION_PT, bullet=False) for n in range(9)) + "</p:otherStyle>"
    return f'<p:txStyles {NS}>{title}{body}{other}</p:txStyles>'


def _stable_zip(data):
    """A zip's bytes again with a fixed date on every member, in the same order, without the stock thumbnail,
    the stock printer settings and their relationships. A workbook inside (the data
    of a chart) is made the same way, with its created and modified dates fixed too."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        names = zin.namelist()
        printers = [n for n in names if n.startswith("ppt/printerSettings/")]
        for item in zin.infolist():
            if item.filename == "docProps/thumbnail.jpeg" or item.filename in printers:
                continue  # python-pptx's stock picture and its stock printer settings, not this file's
            body = zin.read(item.filename)
            if item.filename == "_rels/.rels":
                body = re.sub(rb"<Relationship [^>]*metadata/thumbnail[^>]*/>", b"", body)
            elif item.filename == "ppt/_rels/presentation.xml.rels":
                body = re.sub(rb"<Relationship [^>]*relationships/printerSettings[^>]*/>", b"", body)
            elif item.filename == "[Content_Types].xml" and printers and not [
                    n for n in names if n.endswith(".bin") and n not in printers]:
                body = re.sub(rb'<Default Extension="bin"[^>]*/>', b"", body)
            elif item.filename.endswith(".xlsx"):
                body = _stable_zip(body)
            elif item.filename == "docProps/core.xml":
                body = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rb"\g<1>2026-01-01T00:00:00Z", body)
            info = zipfile.ZipInfo(item.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            zout.writestr(info, body)
    return out.getvalue()


def _stable(path):
    Path(path).write_bytes(_stable_zip(Path(path).read_bytes()))


def _save(prs, path, title):
    cp = prs.core_properties
    cp.title, cp.author, cp.last_modified_by, cp.revision = title, "brokkr", "brokkr", 1
    cp.created = cp.modified = FIXED
    prs.save(path)
    _stable(path)


def _theme_colors(flavor, palette):
    """{slot: '#hex'} for the theme's twelve color slots."""
    spec = FLAVORS[flavor]
    slots = {k: spec[k] for k in ("dk1", "lt1", "dk2", "lt2")} | THEME_COLORS
    return {slot: palette[name].upper() for slot, name in slots.items()}


def build_master(dest, flavor, palette):
    from pptx import Presentation
    from pptx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
    from pptx.opc.packuri import PackURI
    from pptx.oxml import parse_xml
    from pptx.parts.slide import SlideLayoutPart
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    master = prs.slide_masters[0]
    theme = master.part.part_related_by(RT.THEME)
    scheme = "".join(f'<a:{k}><a:srgbClr val="{v[1:].upper()}"/></a:{k}>' for k, v in
                     _theme_colors(flavor, palette).items())
    blob = re.sub(rb"<a:clrScheme .*?</a:clrScheme>",
                  f'<a:clrScheme name="Catppuccin {flavor.title()}">{scheme}</a:clrScheme>'.encode(), theme.blob,
                  flags=re.S)
    for side in ("major", "minor"):  # the one family; the scripts' own fonts stay
        blob = re.sub(rb'(<a:%sFont>\s*<a:latin typeface=")[^"]*(")' % side.encode(),
                      rb"\g<1>" + FONT.encode() + rb"\g<2>", blob)
    theme._blob = re.sub(rb'<a:theme ([^>]*)name="[^"]*"', rb'<a:theme \g<1>name="Personal ' + flavor.title().encode()
                         + b'"', blob)
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    root = master._element
    clr = root.find(f"{P}clrMap")
    pairs = {"bg1": "dk1", "tx1": "lt1", "bg2": "dk2", "tx2": "lt2"} if FLAVORS[flavor]["dark"] else {
        "bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
    for k, v in pairs.items():
        clr.set(k, v)
    tree = root.find(f"{P}cSld/{P}spTree")
    for sp in tree.findall(f"{P}sp"):
        tree.remove(sp)
    for el in parse_xml(f"<p:spTree {NS}>{_master_shapes()}</p:spTree>"):
        tree.append(el)
    root.replace(root.find(f"{P}txStyles"), parse_xml(_tx_styles()))
    ids = root.find(f"{P}sldLayoutIdLst")
    rids = [e.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id") for e in ids]
    assert len(rids) <= len(LAYOUTS)  # the stock template's layouts are reused, the rest are made
    for rid, (name, shapes) in zip(rids, LAYOUTS):
        part = master.part.related_part(rid)
        part._element = parse_xml(_layout_xml(name, shapes()).encode())
    next_id = max(int(e.get("id")) for e in ids) + 1
    for n, (name, shapes) in enumerate(LAYOUTS[len(rids):], len(rids) + 1):
        part = SlideLayoutPart.load(PackURI(f"/ppt/slideLayouts/slideLayout{n}.xml"), CT.PML_SLIDE_LAYOUT,
                                    prs.part.package, _layout_xml(name, shapes()).encode())
        part.relate_to(master.part, RT.SLIDE_MASTER)
        entry = parse_xml(f'<p:sldLayoutId {NS} id="{next_id}" r:id="{master.part.relate_to(part, RT.SLIDE_LAYOUT)}"/>')
        ids.append(entry)
        next_id += 1
    _save(prs, dest / "master.pptx", f"Personal {flavor.title()} master")


# --- the kits -------------------------------------------------------------------
#
# Compositions, drawn in the master's scheme colors, live in compositions/, one module per kind (see
# compositions/__init__.py). A card, a step and a rule hold a text and its detail in one shape (a first
# paragraph at 20 pt, the rest at 14 pt), so a kit slide takes at most seven elements of text.

class Ids:
    def __init__(self):
        self.n = 100

    def __call__(self):
        self.n += 1
        return self.n


NOTE = "Sample note: the kit's own remark, never part of a deck"
SPACED = '<a:spcAft><a:spcPts val="400"/></a:spcAft>'


def _note(i):
    return text(i(), "Note 1", (M, 5900000, 8000000, 340000), [(NOTE, CAPTION_PT, False, "tx2")])


class Ctx:
    """What a composition module gets, one per flavor: `compositions(ctx)` and every draw(slide, ctx).

    flavor, dark     "mocha" or "latte", and whether its ground is dark
    palette          {name: "#hex"}: the flavor's 26 colors under Catppuccin's names (for a test or a note; a
                     drawing names scheme colors instead, so one drawing serves both flavors)
    W, H, M, CW      the slide, the side margin and the width between the margins, in EMU
    TITLE_PT, CAPTION_PT, DISPLAY_PT, QUOTE_PT, BODY    the type scale in hundredths of a point (BODY by level)
    SPACED           an a:spcAft paragraph property, 4 pt, for the ppr of a shape that holds several paragraphs
    ids()            the next free shape id on the slide being drawn (build_kit resets it for each slide)
    rect(sid, name, box, fill=, geom=, line=, paras=, txbox=, algn=, ppr=, anchor=, nowrap=)   shape XML; box is
                     (x, y, cx, cy); paras are (text, size[, bold[, scheme color]])
    text(sid, name, box, paras, algn=, ppr=, anchor=)     a rect that is a text box
    group(sid, name, children)     children's shape XML grouped under one name (what deck.py treats as a part)
    note()           the kit's own note shape, named Note 1, which never comes along to a deck
    add(slide, xml)  append shape XML (one or several shapes) to the slide
    content_box()    (x, y, cx, cy) of the content placeholder: the area under the title rule
    """

    def __init__(self, flavor, palette):
        self.flavor, self.dark, self.palette = flavor, FLAVORS[flavor]["dark"], palette
        self.W, self.H, self.M, self.CW = W, H, M, CW
        self.TITLE_PT, self.CAPTION_PT, self.DISPLAY_PT, self.QUOTE_PT, self.BODY = (
            TITLE_PT, CAPTION_PT, DISPLAY_PT, QUOTE_PT, dict(BODY))
        self.SPACED = SPACED
        self.ids = Ids()
        self.rect, self.text, self.group = rect, text, group

    def note(self):
        return _note(self.ids)

    def content_box(self):
        return _content_box()

    def add(self, slide, xml):
        from pptx.oxml import parse_xml
        tree = slide.shapes._spTree
        for el in parse_xml(f"<p:spTree {NS}>{xml}</p:spTree>"):
            tree.append(el)


def _compositions():
    """The compositions package, loaded from this folder whatever the way build.py itself was loaded."""
    name = "personal_compositions"
    if name not in sys.modules:
        sys.dont_write_bytecode = True  # a source folder gets no __pycache__
        spec = importlib.util.spec_from_file_location(name, HERE / "compositions" / "__init__.py",
                                                      submodule_search_locations=[str(HERE / "compositions")])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


def build_kit(dest, kit, ctx):
    """Write kits/KIT.pptx from the registry and return the library entries, one per slide in order."""
    from pptx import Presentation
    prs = Presentation(dest / "master.pptx")
    layouts = {l.name: l for l in prs.slide_masters[0].slide_layouts}
    entries = []
    for n, comp in enumerate(_compositions().discover(ctx), 1):
        layout, keep = comp["layout"], comp.get("placeholders", {})
        slide = prs.slides.add_slide(layouts[layout])
        for p in list(slide.placeholders):
            idx = p.placeholder_format.idx
            if idx == 0:
                p.text_frame.text = comp.get("heading") or f"A {comp['name']} composition"
            elif idx in keep:
                p.text_frame.text = keep[idx]
            else:
                p._element.getparent().remove(p._element)
        ctx.ids = Ids()
        comp["draw"](slide, ctx)
        entries.append({"kit": kit, "slide": n, "title": comp["title"], "layout": layout, "kind": "kit",
                        "tags": list(comp["tags"]), "name": comp["name"], "hidden": bool(comp.get("hidden")),
                        "render": f"{kit}/slide-{n:03d}.png"})
    (dest / "kits").mkdir(exist_ok=True)
    _save(prs, dest / "kits" / f"{kit}.pptx", f"Personal {kit} kit")
    return entries


# --- documents, sheets, fonts, art and the signature ------------------------------------

WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
# The type scale for pages, in points: body 11, headings 20, 16 and 13; the title and the
# subtitle above and below the first heading, the caption and the quote below the body.
BODY_PT, H1_PT, H2_PT, H3_PT, DOC_TITLE_PT, SUBTITLE_PT, CAPTION_PT_DOC = 11, 20, 16, 13, 28, 14, 10
A4 = (11906, 16838)  # twips
MARGIN = 1418  # 2.5 cm
FONT_FILES = ("JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf", "JetBrainsMono-Italic.ttf",
              "JetBrainsMono-BoldItalic.ttf")
LICENSE = HERE / "OFL-JetBrainsMono.txt"  # the font's license; the nix package carries none
MARK_SOURCE = HERE / "art" / "ravnix-mark.svg"
MARK_COLOR = "#cdd6f4"  # the one color the mark is drawn in (Mocha's Text)


def _hex(palette, name):
    return palette[name].lstrip("#").upper()


def _rpr(palette, color, size, bold=False, italic=False):
    return (f'<w:rPr {WNS}><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>'
            f'{"<w:b/><w:bCs/>" if bold else ""}{"<w:i/><w:iCs/>" if italic else ""}'
            f'<w:color w:val="{_hex(palette, color)}"/><w:sz w:val="{size * 2}"/><w:szCs w:val="{size * 2}"/></w:rPr>')


def _ppr(before=0, after=0, line=None, keep=False, outline=None, extra=""):
    spacing = f'<w:spacing w:before="{before}" w:after="{after}"' + (f' w:line="{line}" w:lineRule="auto"' if line else "") + "/>"
    keeps = "<w:keepNext/><w:keepLines/>" if keep else ""
    level = "" if outline is None else '<w:outlineLvl w:val="%d"/>' % outline
    return f"<w:pPr {WNS}>{keeps}{extra}{spacing}{level}</w:pPr>"


def _restyle(d, name, ppr=None, rpr=None):
    """Replace a style's paragraph and run properties (its theme fonts and colors go with them)."""
    from docx.oxml import parse_xml
    el = d.styles[name].element
    for tag in ("w:pPr", "w:rPr"):
        for old in el.findall(tag, el.nsmap):
            el.remove(old)
    for xml in (ppr, rpr):
        if xml:
            el.append(parse_xml(xml))


def _table_style(palette):
    return (f'<w:style {WNS} w:type="table" w:customStyle="1" w:styleId="PersonalTable"><w:name w:val="Personal Table"/>'
            '<w:basedOn w:val="TableNormal"/><w:uiPriority w:val="59"/><w:qFormat/><w:tblPr><w:tblBorders>'
            f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{_hex(palette, "overlay0")}"/>'
            f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="{_hex(palette, "overlay0")}"/>'
            f'<w:insideH w:val="single" w:sz="2" w:space="0" w:color="{_hex(palette, "surface1")}"/></w:tblBorders>'
            '<w:tblCellMar><w:top w:w="40" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
            '<w:bottom w:w="40" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            '<w:tblStylePr w:type="firstRow"><w:rPr><w:b/><w:bCs/></w:rPr><w:tcPr><w:tcBorders>'
            f'<w:bottom w:val="single" w:sz="8" w:space="0" w:color="{_hex(palette, "mauve")}"/></w:tcBorders>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{_hex(palette, "surface0")}"/></w:tcPr></w:tblStylePr>'
            '<w:tblStylePr w:type="lastRow"><w:rPr><w:b/><w:bCs/></w:rPr><w:tcPr><w:tcBorders>'
            f'<w:top w:val="single" w:sz="8" w:space="0" w:color="{_hex(palette, "mauve")}"/></w:tcBorders></w:tcPr>'
            '</w:tblStylePr></w:style>')


def build_doc_template(dest, palette):
    """doc-template.docx: python-docx's default document restyled in JetBrains Mono on the flavor's colors,
    A4, the page itself in Base, and one table style. Every style the doc builder uses is set here, so the
    builder sets no size, color or font."""
    import docx
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    d = docx.Document()
    styles = d.styles.element
    defaults = styles.find(qn("w:docDefaults"))
    defaults.getparent().replace(defaults, parse_xml(
        f'<w:docDefaults {WNS}><w:rPrDefault><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" '
        f'w:cs="{FONT}"/><w:color w:val="{_hex(palette, "text")}"/><w:sz w:val="{BODY_PT * 2}"/>'
        f'<w:szCs w:val="{BODY_PT * 2}"/><w:lang w:val="de-DE" w:eastAsia="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault/></w:docDefaults>'))
    _restyle(d, "Normal", _ppr(after=120, line=300), _rpr(palette, "text", BODY_PT))
    _restyle(d, "Title", _ppr(after=60, keep=True), _rpr(palette, "mauve", DOC_TITLE_PT, bold=True))
    _restyle(d, "Subtitle", _ppr(after=280, keep=True), _rpr(palette, "subtext0", SUBTITLE_PT))
    for n, (size, color, before) in enumerate(((H1_PT, "mauve", 360), (H2_PT, "text", 280), (H3_PT, "subtext1", 200))):
        _restyle(d, f"Heading {n + 1}", _ppr(before=before, after=120, keep=True, outline=n),
                 _rpr(palette, color, size, bold=True))
    _restyle(d, "Quote", _ppr(before=120, after=160, line=300, extra=(
        f'<w:pBdr><w:left w:val="single" w:sz="18" w:space="10" w:color="{_hex(palette, "mauve")}"/></w:pBdr>'
        '<w:ind w:left="400"/>')), _rpr(palette, "subtext1", BODY_PT, italic=True))
    _restyle(d, "Caption", _ppr(before=60, after=200), _rpr(palette, "subtext0", CAPTION_PT_DOC))
    for name in ("List Bullet", "List Number"):  # the numbering and indent stay, the run properties come from Normal
        el = d.styles[name].element
        for old in el.findall("w:rPr", el.nsmap):
            el.remove(old)
    styles.append(parse_xml(_table_style(palette)))
    section = d.sections[-1]
    section.page_width, section.page_height = (docx.shared.Twips(v) for v in A4)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = docx.shared.Twips(MARGIN)
    # the page itself takes the flavor's Base: a background shape, shown by the settings
    d.element.insert(0, parse_xml(f'<w:background {WNS} w:color="{_hex(palette, "base")}"/>'))
    settings = d.settings.element
    zoom = settings.find(qn("w:zoom"))
    shape = parse_xml(f"<w:displayBackgroundShape {WNS}/>")
    if zoom is not None:
        zoom.addnext(shape)
    else:
        settings.insert(0, shape)
    cp = d.core_properties
    cp.title, cp.author, cp.last_modified_by, cp.revision = "Personal document template", "brokkr", "brokkr", 1
    cp.created = cp.modified = FIXED
    cp.comments = cp.keywords = cp.subject = ""
    path = Path(dest) / "doc-template.docx"
    d.save(str(path))
    _stable(path)


def _theme_font(path):
    """The workbook theme's two fonts, Calibri in openpyxl's default, made JetBrains Mono, so the builder
    measures a column width in the unit of the font the cells use."""
    path = Path(path)
    out = io.BytesIO()
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            body = zin.read(item.filename)
            if item.filename == "xl/theme/theme1.xml":
                body = re.sub(rb'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*', rb"\g<1>" + FONT.encode(), body)
            zout.writestr(item, body)
    path.write_bytes(out.getvalue())


SHEET_FORMATS = {"Money": '#,##0.00 "€"', "Share": "0%", "Day": "DD.MM.YYYY"}


def build_sheet_template(dest, palette, dark=False):
    """sheet-template.xltx: openpyxl's default workbook with the package's named cell styles, in JetBrains
    Mono on the flavor's colors. Used cells sit on Base; the head and total rows on Surface0. A dark flavor
    also gives every column of the example sheet the Cell style, so that no cell is light text on
    white; brokkr's sheet builder carries that default onto each sheet it makes."""
    import openpyxl
    from openpyxl.styles import Border, Font, NamedStyle, PatternFill, Side
    from openpyxl.utils.indexed_list import IndexedList
    from openpyxl.worksheet.dimensions import ColumnDimension
    c = lambda n: _hex(palette, n)  # noqa: E731
    fill = lambda n: PatternFill("solid", fgColor=c(n))  # noqa: E731
    wb = openpyxl.Workbook()
    # The default cell font: the column width unit is its digit width, so a monospaced default keeps the
    # builder's widths wide enough for the monospaced cells.
    font = Font(name=FONT, sz=11, color=c("text"))
    wb._fonts = IndexedList([font])
    wb._named_styles["Normal"].font = font
    for name, size, color, bold, ground, border in (
            ("Sheet Title", 16, "mauve", True, "base", None), ("Sheet Subtitle", 13, "text", False, "base", None),
            ("Sheet Info", 11, "subtext0", False, "base", None),
            ("Table Head", 11, "text", True, "surface0", Border(bottom=Side("medium", color=c("mauve")))),
            ("Cell", 11, "text", False, "base", None), ("Money", 11, "text", False, "base", None),
            ("Share", 11, "text", False, "base", None), ("Day", 11, "text", False, "base", None),
            ("Total Row", 11, "text", True, "surface0", Border(top=Side("medium", color=c("mauve"))))):
        style = NamedStyle(name=name, font=Font(name=FONT, sz=size, bold=bold, color=c(color)), fill=fill(ground))
        if border:
            style.border = border
        if name in SHEET_FORMATS:
            style.number_format = SHEET_FORMATS[name]
        wb.add_named_style(style)
    wb.active["A1"] = "Example sheet"
    wb.active["A1"].style = "Sheet Title"
    if dark:  # every column, A to XFD, defaults to Cell: the ground of the whole sheet
        every = ColumnDimension(wb.active, index="A", min=1, max=16384)
        every._style = copy(wb._named_styles["Cell"].as_tuple())  # a dimension takes the array, not a style name
        wb.active.column_dimensions["A"] = every
    wb.template = True
    wb.properties.creator = wb.properties.lastModifiedBy = "brokkr"
    wb.properties.title = "Personal sheet template"
    wb.properties.created = wb.properties.modified = FIXED
    path = Path(dest) / "sheet-template.xltx"
    wb.save(str(path))
    _theme_font(path)
    _stable(path)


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


def build_fonts(dest, fonts):
    """fonts/: JetBrains Mono Regular, Bold, Italic and Bold Italic from the folder FONTS, and its OFL.txt."""
    fonts = check_fonts(fonts)
    out = Path(dest) / "fonts"
    out.mkdir(parents=True, exist_ok=True)
    for name in FONT_FILES:
        shutil.copyfile(fonts / name, out / name)
    shutil.copyfile(fonts / "OFL.txt" if (fonts / "OFL.txt").is_file() else LICENSE, out / "OFL.txt")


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


def write_tokens(dest, flavor, source):
    from pptx import Presentation
    palette = flavor_palette(source, flavor)
    mocha = flavor_palette(source, "mocha")
    swap = {mocha[n].lower(): palette[n] for n in mocha}
    tokens = _recolor(source, swap, flavor)
    prs = Presentation(dest / "master.pptx")
    layouts = []
    for layout in prs.slide_masters[0].slide_layouts:
        layouts.append({"name": layout.name, "placeholders": [
            {"idx": p._element.ph.get("idx"), "type": p._element.ph.get("type", "obj"),
             "x": p.left, "y": p.top, "cx": p.width, "cy": p.height} for p in layout.placeholders]})
    tokens["name"] = f"personal-{flavor}"
    tokens["palette"]["flavor"] = flavor
    tokens["slide"] = {"cx": W, "cy": H}
    tokens["theme"] = {"colors": _theme_colors(flavor, palette), "fonts": {"major": FONT, "minor": FONT}}
    tokens["type_scale"] = {"slide": {"title": TITLE_PT / 100, "body": {str(k): v / 100 for k, v in BODY.items()},
                                      "caption": CAPTION_PT / 100, "display_number": DISPLAY_PT / 100}}
    tokens["layouts"] = layouts
    (dest / "tokens.json").write_text(json.dumps(tokens, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# The manifest. Names of colors are token names; @FLAVOR@ and @CODE_GROUND@ are filled per flavor.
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
layouts:
  types:
    title: {name: Title, slots: [1]}
    chapter: {name: Chapter, slots: [1]}
    agenda: {name: Agenda, slots: agenda}
    content: {name: Content, slots: [10]}
    two-content: {name: Two Content, slots: [1, 2]}
    three-content: {name: Three Content, slots: [1, 2, 3]}
    quote: {name: Quote, slots: [14, 15]}
    title-only: {name: Title Only, slots: []}
    title-band: {name: Title Band, slots: [1]}
    title-accent: {name: Title Accent, slots: [1]}
    chapter-band: {name: Chapter Band, slots: [1]}
    chapter-accent: {name: Chapter Accent, slots: [1]}
    quote-band: {name: Quote Band, slots: [14, 15]}
    quote-accent: {name: Quote Accent, slots: [14, 15]}
    image-left: {name: Image Left, slots: [1]}
    image-right: {name: Image Right, slots: [1]}
    image-full: {name: Image Full, slots: []}
    image-grid-2: {name: Image Grid 2, slots: []}
    image-grid-3: {name: Image Grid 3, slots: []}
    image-grid-4: {name: Image Grid 4, slots: []}
    image-caption: {name: Image Caption, slots: [1]}
  source_idx: 13
  # Chapter Accent has no progress strip (its ground is the accent, where the strip's colors would vanish),
  # so it is a divider outside the agenda and not listed here.
  chapter: [Chapter, Chapter Band]
  agenda: [Agenda]
  quote: [Quote, Quote Band, Quote Accent]
roles:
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
  cap_height: 0.73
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
    return (DESIGN.replace("@FLAVOR@", flavor).replace("@TITLE@", flavor.title())
            .replace("@CODE_GROUND@", FLAVORS[flavor]["code_ground"]))


def build_flavor(dest, flavor, source, fonts):
    """Write one complete package into DEST."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    palette = flavor_palette(source, flavor)
    build_master(dest, flavor, palette)
    build_doc_template(dest, palette)
    build_sheet_template(dest, palette, FLAVORS[flavor]["dark"])
    build_fonts(dest, fonts)
    build_art(dest, palette)
    build_signature(dest, flavor, palette, flavor_palette(source, "mocha"))
    write_tokens(dest, flavor, source)
    entries = build_kit(dest, "personal", Ctx(flavor, palette))
    (dest / "library" / "pictograms").mkdir(parents=True, exist_ok=True)
    index = {"renders_dir": "renders", "count": len(entries), "slides": entries}
    (dest / "library" / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    (dest / "library" / "pictograms" / "index.json").write_text(json.dumps({"pictograms": []}, indent=2) + "\n",
                                                                encoding="utf-8")
    (dest / "design.yaml").write_text(design_yaml(flavor), encoding="utf-8")
    return dest


def build(dest=HERE, fonts=None):
    """Write mocha/ and latte/ into DEST; returns DEST. FONTS is JetBrains Mono's truetype folder
    (default: JETBRAINS_MONO_DIR); it is never fetched. The fonts and the libraries are checked first, and
    each flavor is written beside the old one and swapped in when it is whole, so a failing build leaves what
    is committed as it was."""
    dest = Path(dest)
    fonts = check_fonts(fonts or os.environ.get("JETBRAINS_MONO_DIR"))
    missing = [m for m in ("pptx", "docx", "openpyxl", "lxml") if importlib.util.find_spec(m) is None]
    if missing:
        raise SystemExit(f"the build needs {', '.join(missing)}: python-pptx, python-docx, openpyxl and lxml")
    source = json.loads((HERE / "tokens.json").read_text(encoding="utf-8"))
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest, prefix=".build-") as staging:
        for flavor in FLAVORS:
            build_flavor(Path(staging) / flavor, flavor, source, fonts)
        for flavor in FLAVORS:
            old, new = dest / flavor, Path(staging) / flavor
            renders = old / "library" / "renders"  # written by --renders, not here
            if renders.is_dir():
                shutil.move(renders, new / "library" / "renders")
            aside = Path(staging) / f"old-{flavor}"
            if old.exists():
                old.rename(aside)  # set aside, not deleted, until the new flavor is in place
            new.rename(old)
            shutil.rmtree(aside, ignore_errors=True)  # no file of an older build stays
    return dest


def render_kits(dest=HERE, dpi=64):
    """Write library/renders/personal/slide-NNN.png for every slide of each flavor's kit, through
    `brokkr deck render` (needs podman, the Document Builder and pdftoppm). Returns the number of PNGs.
    Run after build(); a build keeps the renders and does not make them."""
    sys.path.insert(0, str(HERE.parent.parent))
    from brokkr import deck
    from brokkr.package import load
    dest, total = Path(dest), 0
    previous = deck._PACKAGE
    try:
        for flavor in FLAVORS:
            root = dest / flavor
            deck.use(load(root))
            kits = json.loads((root / "library" / "index.json").read_text(encoding="utf-8"))
            out = root / "library" / kits["renders_dir"]
            for kit in sorted({e["kit"] for e in kits["slides"]}):
                with tempfile.TemporaryDirectory() as t:
                    pngs = deck.render(root / "kits" / f"{kit}.pptx", Path(t), dpi=dpi)
                    want = [e for e in kits["slides"] if e["kit"] == kit]
                    if len(pngs) != len(want):
                        raise SystemExit(f"{flavor}/{kit}: {len(pngs)} renders for {len(want)} index entries")
                    shutil.rmtree(out / kit, ignore_errors=True)
                    (out / kit).mkdir(parents=True)
                    for png, e in zip(pngs, want):
                        shutil.copyfile(png, out / e["render"])
                        total += 1
    finally:
        deck.use(previous)
    return total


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
