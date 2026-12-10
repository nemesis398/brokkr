"""Build the plain fixture package's generated files into a directory.

    python3 tests/fixtures/plain/build.py DEST

DEST gets a copy of the package (design.yaml, the pictograms) plus what is made here from
python-pptx's default template: master.pptx with eleven layouts of its own, the kits
basics.pptx and extras.pptx with synthetic compositions, tokens.json read back from the
master, and library/index.json. Every value is invented; nothing comes from a real design.
"""
import io
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
W, H = 12192000, 6858000

THEME = {"dk1": "000000", "lt1": "FFFFFF", "dk2": "14213D", "lt2": "F2F4F7", "accent1": "2B6CB0",
         "accent2": "C3DAF0", "accent3": "3F8F6B", "accent4": "D9A441", "accent5": "7A5BA6",
         "accent6": "C2553D", "hlink": "2B6CB0", "folHlink": "7A5BA6"}
BRAND = {"night": "14213D", "signal": "2B6CB0", "mist": "C3DAF0", "paper": "FFFFFF"}
BODY = {1: 1800, 2: 1600, 3: 1400}  # the master's body sizes; deeper levels 12 pt
TITLE_PT = 3200


# --- XML pieces ---------------------------------------------------------------

def _xfrm(x, y, cx, cy, tag="a:xfrm", extra=""):
    return f'<{tag}{extra}><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></{tag}>'


def _fill(color):
    return f'<a:solidFill><a:schemeClr val="{color}"/></a:solidFill>' if color else ""


def _lst(sizes, color=None):
    if not sizes:
        return "<a:lstStyle/>"
    lv = "".join(f'<a:lvl{n}pPr><a:defRPr sz="{sz}">{_fill(color)}</a:defRPr></a:lvl{n}pPr>'
                 for n, sz in enumerate(sizes, 1))
    return f"<a:lstStyle>{lv}</a:lstStyle>"


def ph(sid, name, kind, idx, box, sizes=(), color=None, autofit=False, text=""):
    """A layout placeholder: kind is title, ctrTitle, subTitle, body, ftr or sldNum."""
    attrs = (f' type="{kind}"' if kind != "obj" else "") + (f' idx="{idx}"' if idx is not None else "")
    body = '<a:bodyPr><a:spAutoFit/></a:bodyPr>' if autofit else "<a:bodyPr/>"
    if kind == "sldNum":
        para = ('<a:p><a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum">'
                '<a:rPr lang="en-US"/><a:t>&#8249;#&#8250;</a:t></a:fld></a:p>')
    else:
        para = f'<a:p><a:r><a:rPr lang="en-US"/><a:t>{text}</a:t></a:r></a:p>' if text else "<a:p/>"
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            f'<p:nvPr><p:ph{attrs}/></p:nvPr></p:nvSpPr><p:spPr>{_xfrm(*box)}</p:spPr>'
            f'<p:txBody>{body}{_lst(sizes, color)}{para}</p:txBody></p:sp>')


def rect(sid, name, box, fill=None, geom="rect", line=None, paras=(), txbox=False, body="", algn=None,
         color=None, ppr=""):
    """A drawn shape; paras are (text, size in hundredths of a point)."""
    ln = f'<a:ln w="12700">{_fill(line)}</a:ln>' if line else ("<a:ln><a:noFill/></a:ln>" if fill else "")
    sp_pr = f'<p:spPr>{_xfrm(*box)}<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom>' + (
        _fill(fill) if fill else ("<a:noFill/>" if txbox else "")) + f"{ln}</p:spPr>"
    tx = ""
    if paras or not txbox:
        ps = ""
        for text, sz in paras:
            p_pr = (f'<a:pPr algn="{algn}">{ppr}</a:pPr>' if algn else (f"<a:pPr>{ppr}</a:pPr>" if ppr else ""))
            ps += (f'<a:p>{p_pr}<a:r><a:rPr lang="en-US" sz="{sz}">{_fill(color)}</a:rPr><a:t>{text}</a:t></a:r>'
                   f'<a:endParaRPr lang="en-US" sz="{sz}"/></a:p>')
        tx = f'<p:txBody><a:bodyPr {body}/><a:lstStyle/>{ps or "<a:p/>"}</p:txBody>'
    nv = '<p:cNvSpPr txBox="1"/>' if txbox else "<p:cNvSpPr/>"
    return f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/>{nv}<p:nvPr/></p:nvSpPr>{sp_pr}{tx}</p:sp>'


def text(sid, name, box, paras, algn=None, ppr="", body=""):
    return rect(sid, name, box, paras=paras, txbox=True, algn=algn, ppr=ppr, body=body or 'wrap="square"')


def line(sid, name, x1, y1, x2, y2):
    flip = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
    box = (min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))
    return (f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
            f'<p:spPr>{_xfrm(*box, extra=flip)}<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
            f'<a:ln w="12700">{_fill("tx2")}</a:ln></p:spPr></p:cxnSp>')


def group(sid, name, children):
    boxes = [tuple(int(v) for v in re.search(r'<a:off x="(\d+)" y="(\d+)"/><a:ext cx="(\d+)" cy="(\d+)"/>',
                                              c).groups()) for c in children]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    ext = f'<a:off x="{x0}" y="{y0}"/><a:ext cx="{x1 - x0}" cy="{y1 - y0}"/>'
    return (f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm>{ext}<a:chOff x="{x0}" y="{y0}"/><a:chExt cx="{x1 - x0}" cy="{y1 - y0}"/>'
            f'</a:xfrm></p:grpSpPr>{"".join(children)}</p:grpSp>')


def picture(sid, name, rid, box):
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            f'<p:spPr>{_xfrm(*box)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def png(color, size=(200, 120), dark_from=None):
    from PIL import Image
    img = Image.new("RGB", size, "#" + color)
    if dark_from is not None:
        img.paste(Image.new("RGB", (size[0] - dark_from, size[1]), "#" + THEME["dk2"]), (dark_from, 0))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# --- the master -----------------------------------------------------------------

def _furniture(n=90):
    return (ph(n, "Footer", "ftr", 11, (600000, 6300000, 6000000, 300000), [1000])
            + ph(n + 1, "Slide Number", "sldNum", 12, (10992000, 6300000, 600000, 300000), [1000]))


def _title(n=2, x=600000, cx=10992000):
    return ph(n, "Title", "title", None, (x, 400000, cx, 800000))


def _source(n=3, x=600000, cx=10992000):
    return ph(n, "Source", "body", 13, (x, 5800000, cx, 300000), [800])


def _panel_ground(x):
    return rect(4, "Panel ground", (x, 0, 4064000, H), fill="tx2")


LAYOUTS = [
    ("Title", lambda r: ph(2, "Title", "ctrTitle", None, (600000, 2000000, 10992000, 1400000), [4000])
     + ph(3, "Subtitle", "subTitle", 1, (600000, 3500000, 10992000, 800000), [2000])),
    ("Chapter", lambda r: ph(2, "Title", "title", None, (600000, 2400000, 7000000, 1000000))
     + ph(3, "Subtitle", "subTitle", 1, (600000, 3400000, 5000000, 500000), [1800], autofit=True)),
    ("Agenda", lambda r: _title() + "".join(
        ph(10 + 2 * k, f"Number {k + 1}", "body", 20 + k, (600000, 1500000 + k * 1000000, 950000, 700000), [2400])
        + ph(11 + 2 * k, f"Item {k + 1}", "body", 30 + k, (1650000, 1500000 + k * 1000000, 9000000, 700000),
             [2000, 1400]) for k in range(4))),
    ("Content", lambda r: _title() + _source()
     + ph(4, "Content", "body", 10, (600000, 1400000, 10992000, 4300000))),
    ("Two Content", lambda r: _title() + _source()
     + ph(4, "Left", "body", 1, (600000, 1400000, 5300000, 4300000))
     + ph(5, "Right", "body", 2, (6292000, 1400000, 5300000, 4300000))),
    ("Three Content", lambda r: _title() + _source() + "".join(
        ph(4 + k, f"Column {k + 1}", "body", 1 + k, (600000 + k * 3746000, 1400000, 3500000, 4300000))
        for k in range(3))),
    ("Quote", lambda r: _title()
     + ph(4, "Quote", "body", 14, (600000, 1600000, 10992000, 2400000), [2800])
     + ph(5, "Attribution", "body", 15, (600000, 4200000, 10992000, 600000), [1600])),
    ("Title Only", lambda r: _title() + _source()),
    ("Blank", lambda r: ""),
    ("Content Left Panel", lambda r: _panel_ground(0) + _title(x=4500000, cx=7092000)
     + ph(5, "Panel", "body", 20, (400000, 1400000, 3264000, 4300000), [1800, 1600], color="bg1")
     + ph(6, "Content", "body", 1, (4500000, 1400000, 7092000, 4300000))),
    ("Content Right Panel", lambda r: _panel_ground(W - 4064000) + _title(cx=7000000)
     + ph(5, "Content", "body", 1, (600000, 1400000, 7000000, 4300000))
     + ph(6, "Panel", "body", 20, (W - 3664000, 1400000, 3264000, 4300000), [1800, 1600], color="bg1")),
]


def _layout_xml(name, shapes, bg_rid=None):
    bg = ("" if bg_rid is None else
          f'<p:bg><p:bgPr><a:blipFill dpi="0" rotWithShape="1"><a:blip r:embed="{bg_rid}"/><a:srcRect/>'
          f'<a:stretch><a:fillRect/></a:stretch></a:blipFill><a:effectLst/></p:bgPr></p:bg>')
    return (f'<p:sldLayout {NS} preserve="1"><p:cSld name="{name}">{bg}<p:spTree><p:nvGrpSpPr>'
            f'<p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
            f'<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/>'
            f'</a:xfrm></p:grpSpPr>{shapes}{_furniture()}</p:spTree></p:cSld>'
            f'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')


def build_master(dest):
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml import parse_xml
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    master = prs.slide_masters[0]
    theme = master.part.part_related_by(RT.THEME)
    scheme = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in THEME.items())
    theme._blob = re.sub(rb"<a:clrScheme .*?</a:clrScheme>",
                         f'<a:clrScheme name="Plain">{scheme}</a:clrScheme>'.encode(), theme.blob, flags=re.S)
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    styles = master._element.find(f"{P}txStyles")
    for d in styles.find(f"{P}titleStyle").iter(f"{A}defRPr"):
        d.set("sz", str(TITLE_PT))
    for n in range(1, 10):
        d = styles.find(f"{P}bodyStyle/{A}lvl{n}pPr/{A}defRPr")
        d.set("sz", str(BODY.get(n, 1200)))
    ids = master._element.find(f"{P}sldLayoutIdLst")
    rids = [e.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id") for e in ids]
    assert len(rids) == len(LAYOUTS)
    for rid, (name, shapes) in zip(rids, LAYOUTS):
        part = master.part.related_part(rid)
        bg = None
        if name == "Chapter":  # a picture ground: white, its right quarter dark
            _, bg = part.get_or_add_image_part(io.BytesIO(png(THEME["lt1"], (1920, 1080), dark_from=1440)))
        part._element = parse_xml(_layout_xml(name, shapes(None), bg).encode())
    example = prs.slides.add_slide(prs.slide_masters[0].slide_layouts[0])
    example.shapes.title.text = "Example slide"  # a master may carry one; the deck drops it
    prs.save(dest / "master.pptx")


def write_tokens(dest):
    from pptx import Presentation
    prs = Presentation(dest / "master.pptx")
    layouts = []
    for layout in prs.slide_masters[0].slide_layouts:
        layouts.append({"name": layout.name, "placeholders": [
            # as a token producer writes them: the XML type ("obj" when none) and idx as text
            {"idx": p._element.ph.get("idx"), "type": p._element.ph.get("type", "obj"),
             "x": p.left, "y": p.top, "cx": p.width, "cy": p.height} for p in layout.placeholders]})
    tokens = {"name": "plain", "slide": {"cx": W, "cy": H},
              "theme": {"colors": {k: "#" + v for k, v in THEME.items()}},
              "brand": {"colors": {k: {"hex": "#" + v} for k, v in BRAND.items()}},
              "styles": {"body": {str(k): v / 100 for k, v in BODY.items()}, "title": TITLE_PT / 100},
              "layouts": layouts}
    (dest / "tokens.json").write_text(json.dumps(tokens, indent=2) + "\n", encoding="utf-8")


# --- the kits -------------------------------------------------------------------

class Ids:
    def __init__(self):
        self.n = 100

    def __call__(self):
        self.n += 1
        return self.n


NOTE = "Sample note: the kit's own remark, never part of a deck"
SPACED = '<a:lnSpc><a:spcPct val="110000"/></a:lnSpc><a:spcAft><a:spcPts val="600"/></a:spcAft>'


def cards(i, r):
    out, lines = [], []
    for k in range(3):
        x, y, cw, ch = 600000 + k * 3700000, 1500000, 3400000, 1500000
        out.append(group(i(), f"Card {k + 1}", [
            rect(i(), "Sheet", (x, y, cw, ch), fill="bg2"),
            rect(i(), f"Badge {k + 1}", (x + 200000, y + 200000, 400000, 400000), fill="accent1", geom="ellipse",
                 paras=[(f"0{k + 1}", 1400)], algn="ctr", color="bg1"),
            text(i(), f"Key {k + 1}", (x + 200000, y + 700000, 3000000, 400000), [(f"[Key point {'ABC'[k]}]", 1500)]),
            text(i(), f"Detail {k + 1}", (x + 200000, y + 1100000, 3000000, 350000), [("[What makes it]", 1200)])]))
        lines.append(line(i(), "Guide line", x, y + ch + 50000, x + cw, y + ch + 50000))
    return "".join(out + lines) + text(i(), "Note 1", (600000, 5400000, 6000000, 300000), [(NOTE, 1000)])


def chevrons(i, r):
    out = [rect(i(), f"Chevron {k + 1}", (600000 + k * 2700000, 1400000, 2600000, 900000), fill="accent1",
                geom="homePlate", paras=[("[Step]", 1600), ("[What happens]", 1000)], color="bg1")
           for k in range(4)]
    for k, word in enumerate(("Entry", "Click", "Choose", "Start")):
        x = 600000 + k * 2700000
        link = f'<a:hlinkClick r:id="{r["link"]}"/>'
        field = text(i(), f"Tile text {k + 1}", (x, 3700000, 2600000, 700000), [(word, 1400), ("[detail]", 1000)])
        field = field.replace(f'<a:rPr lang="en-US" sz="1400">', f'<a:rPr lang="en-US" sz="1400">{link}', 1)
        out.append(group(i(), f"Tile {k + 1}", [picture(i(), f"Picture {k + 1}", r["blue"], (x, 2600000, 2600000, 1000000)),
                                                field]))
    return "".join(out) + text(i(), "Note 1", (600000, 5400000, 6000000, 300000), [(NOTE, 1000)])


def landscape(i, r):
    hexes = [("Billing", 1000000, 1800000), ("Directory", 3800000, 1800000),
             ("[Data platform]", 1000000, 3800000), ("[Third party]", 8500000, 3800000)]
    out = [rect(i(), "Zone Own", (600000, 1400000, 6000000, 4200000), line="tx2"),
           rect(i(), "Zone Cloud", (7200000, 1400000, 4400000, 4200000), line="tx2")]
    for label, x, y in hexes:
        out.append(rect(i(), f"System {label}", (x, y, 1800000, 1000000), fill="bg2", geom="hexagon"))
    for k, (label, x, y) in enumerate(hexes):
        out.append(text(i(), f"Label {k + 1}", (x + 300000, y + 300000, 1200000, 400000), [(label, 1200)],
                        algn="ctr"))
    out.append(line(905, "Connector 905", 2800000, 2300000, 3800000, 2300000))
    out.append(line(907, "Connector 907", 2800000, 4300000, 8500000, 3900000))
    return "".join(out)


def steps(i, r):
    out = [rect(i(), "Core", (4400000, 2900000, 3400000, 900000), fill="bg2", paras=[("[Core]", 1600)], algn="ctr")]
    places = [(600000, 1300000), (8200000, 1300000), (4400000, 4400000)]
    for k, (x, y) in enumerate(places):
        out.append(group(i(), f"Step {k + 1}", [
            rect(i(), f"Frame {k + 1}", (x, y, 3400000, 1100000), line="accent1"),
            text(i(), f"Text {k + 1}", (x + 100000, y + 100000, 3200000, 900000),
                 [("[Step]", 1400), ("[What it does]", 1000)])]))
    out += [line(i(), "Link 1", 4000000, 2400000, 4400000, 2900000),
            line(i(), "Link 2", 7800000, 2900000, 8200000, 2400000),
            line(i(), "Link 3", 6100000, 3800000, 6100000, 4400000)]
    return "".join(out)


def shared(i, r):
    return group(i(), "Block", [text(i(), f"Part {k + 1}", (600000, 1500000 + k * 600000, 6000000, 500000),
                                     [(f"[Part {k + 1}]", 1400)]) for k in range(3)])


def stations(i, r):
    out = [rect(i(), "Path", (600000, 3000000, 11000000, 120000), fill="bg2"),
           line(i(), "Centre line", 600000, 3060000, 11600000, 3060000)]
    for k in range(5):
        cx = 1400000 + k * 2300000
        out.append(rect(i(), f"Station {k + 1}", (cx - 200000, 2860000, 400000, 400000), fill="accent1",
                        geom="ellipse", paras=[(str(k + 1), 1400)], algn="ctr", color="bg1"))
        out.append(text(i(), f"Stop {k + 1}", (cx - 900000, 1900000, 1800000, 700000), [(f"[Stop {k + 1}]", 1400)],
                        algn="ctr"))
    return "".join(out)


def buoys(i, r):
    out = []
    for k in range(4):
        cx, cy = 1400000, 1700000 + k * 1100000

        def at(side):
            return (cx - side // 2, cy - side // 2, side, side)
        out += [rect(i(), "Ground", at(560000), fill="bg2", geom="ellipse"),
                rect(i(), "Fill", at(480000), fill="accent2", geom="ellipse"),
                rect(i(), "Mark", at(440000), line="accent1", geom="ellipse"),
                rect(i(), "Number field", at(300000), fill="accent1"),
                text(i(), "Number", at(400000), [(f"0{k + 1}", 1400)], algn="ctr"),
                text(i(), f"Point {k + 1}", (2000000, cy - 250000, 6000000, 500000), [(f"[Point {k + 1}]", 1600)])]
    return "".join(out)


def rules(i, r):
    out = []
    for k in range(4):
        y = 1400000 + k * 1100000
        out.append(group(i(), f"Rule {k + 1}", [
            rect(i(), f"Badge {k + 1}", (600000, y, 150000, 150000), fill="accent1", geom="ellipse",
                 paras=[(str(k + 1), 900)], algn="ctr", color="bg1"),
            text(i(), f"Heading {k + 1}", (1000000, y - 80000, 8000000, 330000), [(f"[Rule {k + 1}]", 1500)]),
            text(i(), f"Body {k + 1}", (1000000, y + 260000, 8000000, 500000), [("[In practice]", 1100)])]))
    return "".join(out)


def panel(i, r):
    out = []
    for k, head in enumerate(("Starting point", "Insight")):
        x = 600000 + k * 3700000
        body = text(i(), f"TextBox {904 + k}", (x, 2000000, 3300000, 2400000),
                    [(f"[{w} line]", 1300) for w in ("First", "Second", "Third")], ppr=SPACED)
        out.append(group(i(), f"Column {k + 1}", [
            rect(i(), f"Badge {k + 1}", (x, 1500000, 400000, 400000), fill="accent1", geom="ellipse",
                 paras=[(str(k + 1), 1400)], algn="ctr", color="bg1"),
            text(i(), f"Heading {k + 1}", (x + 500000, 1500000, 2800000, 400000), [(head, 1600)]), body]))
    return "".join(out)


def tight(i, r):
    out = []
    for k, word in enumerate(("Understand", "Plan", "Build", "Run")):
        x = 600000 + k * 2800000
        out += [rect(i(), f"Name {k + 1}", (x, 1600000, 2400000, 290000), fill="bg2", paras=[(word, 1500)]),
                line(i(), f"Line {k + 1}", x, 1900000, x + 2400000, 1900000),
                text(i(), f"Detail {k + 1}", (x, 2000000, 2400000, 700000), [("[What happens]", 1100)])]
    return "".join(out)


def pictures(i, r):
    return (picture(i(), "Picture A", r["blue"], (600000, 1500000, 3000000, 1800000))
            + picture(i(), "Picture B", r["red"], (4000000, 1500000, 3000000, 1800000))
            + text(i(), "Caption", (600000, 3500000, 6400000, 500000), [("[Caption]", 1400)]))


def chart(i, r):
    return text(i(), "Chart note", (600000, 5000000, 6400000, 500000), [("[What the chart shows]", 1400)])


def extra_picture(i, r):
    return (picture(i(), "Picture C", r["green"], (600000, 1500000, 3000000, 1800000))
            + text(i(), "Caption", (600000, 3500000, 6400000, 500000), [("[Caption]", 1400)]))


BASICS = [  # (name, layout, drawing)
    ("cards", "Title Only", cards), ("chevrons", "Title Only", chevrons), ("landscape", "Title Only", landscape),
    ("steps", "Title Only", steps), ("shared", "Title Only", shared), ("stations", "Title Only", stations),
    ("buoys", "Title Only", buoys), ("rules", "Title Only", rules), ("panel", "Content Right Panel", panel),
    ("tight", "Title Only", tight), ("pictures", "Title Only", pictures), ("chart", "Title Only", chart),
]
EXTRAS = [("picture", "Title Only", extra_picture)]


def build_kit(dest, kit, slides):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml import parse_xml
    prs = Presentation(dest / "master.pptx")
    layouts = {l.name: l for l in prs.slide_masters[0].slide_layouts}
    for sld in list(prs.slides._sldIdLst):  # the master's example slide is no composition
        prs.part.drop_rel(sld.rId)
        prs.slides._sldIdLst.remove(sld)
    entries = []
    for n, (name, layout, draw) in enumerate(slides, 1):
        slide = prs.slides.add_slide(layouts[layout])
        for p in list(slide.placeholders):
            idx = p.placeholder_format.idx
            if idx == 0:
                p.text_frame.text = f"A {name} composition"
            elif layout == "Content Right Panel" and idx == 20:
                p.text_frame.text = "Recommendation: [what to do next]"
            else:
                p._element.getparent().remove(p._element)
        r = {"link": slide.part.relate_to("https://example.org/", RT.HYPERLINK, is_external=True)}
        for key, color in (("blue", THEME["accent1"]), ("red", THEME["accent6"]), ("green", THEME["accent3"])):
            if draw in USES.get(key, ()):
                r[key] = slide.part.get_or_add_image_part(io.BytesIO(png(color)))[1]
        tree = slide.shapes._spTree
        for el in parse_xml(f"<p:spTree {NS}>{draw(Ids(), r)}</p:spTree>"):
            tree.append(el)
        if draw is chart:
            data = CategoryChartData()
            data.categories = ["One", "Two", "Three"]
            data.add_series("Series", (3, 5, 4))
            slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 600000, 1400000, 6400000, 3400000, data)
        entries.append({"kit": kit, "slide": n, "name": name, "layout": layout})
    (dest / "kits").mkdir(exist_ok=True)
    prs.save(dest / "kits" / f"{kit}.pptx")
    return entries


USES = {"blue": (chevrons, pictures), "red": (pictures,), "green": (extra_picture,)}


def build(dest):
    """Copy the package to DEST and make its generated files there; returns DEST."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "design.yaml", dest / "design.yaml")
    shutil.copytree(HERE / "library", dest / "library", dirs_exist_ok=True)
    build_master(dest)
    write_tokens(dest)
    entries = build_kit(dest, "basics", BASICS) + build_kit(dest, "extras", EXTRAS)
    (dest / "library" / "index.json").write_text(json.dumps({"slides": entries}, indent=2) + "\n", encoding="utf-8")
    import office  # the doc and sheet templates, beside this file
    office.build(dest)
    return dest


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(build(sys.argv[1]))
