"""The XML pieces the master, its layouts and the kit's compositions are drawn with, in scheme colors only.

Every measure is in EMU on a 16:9 slide; a size is in hundredths of a point; a color is a scheme color name
(bg1, tx1, bg2, tx2, accent1 to accent6), so one drawing serves every flavor of every package.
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


def _fill(color):
    return f'<a:solidFill><a:schemeClr val="{color}"/></a:solidFill>' if color else ""


def _latin(font):
    return f'<a:latin typeface="{font}"/>' if font else ""


def _lst(sizes, color=None, bold=False, plain=False, algn=None, font=None):
    """A list style: one level per size; plain levels have no bullet and no indent; `font` sets the typeface."""
    if not sizes:
        return "<a:lstStyle/>"
    lv = ""
    for n, sz in enumerate(sizes, 1):
        attrs = (' marL="0" indent="0"' if plain else "") + (f' algn="{algn}"' if algn else "")
        lv += (f'<a:lvl{n}pPr{attrs}>{"<a:buNone/>" if plain else ""}'
               f'<a:defRPr sz="{sz}"{BOLD if bold else ""}>{_fill(color)}{_latin(font)}</a:defRPr>'
               f'</a:lvl{n}pPr>')
    return f"<a:lstStyle>{lv}</a:lstStyle>"


def ph(sid, name, kind, idx, box, sizes=(), color=None, bold=False, plain=False, algn=None, anchor=None,
       autofit=False, font=None):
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
            f'<p:txBody>{body}{_lst(sizes, color, bold, plain, algn, font)}{para}</p:txBody></p:sp>')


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


def content_box(x=M, cx=CW):
    """(x, y, cx, cy) of the content placeholder: the area under the title rule."""
    return (x, 1800000, cx, 3950000)
