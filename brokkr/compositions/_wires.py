"""Two drawing helpers the hierarchy, architecture and flow modules share: a straight line or arrow, and a
node (a panel that holds one text and its detail, with a bar on its top edge).

The name starts with an underscore, so the registry does not take it for a module of compositions.
"""

BAR = 38100  # the bar on a node's edge, as on the first kit cards
LINE = 19050  # a connector, 1.5 pt


def line(sid, name, start, end, color="tx2", arrow=False):
    """A straight connector from start to end, each an (x, y); `arrow` puts the head at the end.

    deck.py drops a line whose end touches a box it removed, so a line ends on the edge of the box it joins."""
    (x1, y1), (x2, y2) = start, end
    flips = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
    head = '<a:tailEnd type="triangle" w="med" len="med"/>' if arrow else ""
    return (f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
            f'<p:spPr><a:xfrm{flips}><a:off x="{min(x1, x2)}" y="{min(y1, y2)}"/>'
            f'<a:ext cx="{abs(x2 - x1)}" cy="{abs(y2 - y1)}"/></a:xfrm><a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
            f'<a:ln w="{LINE}"><a:solidFill><a:schemeClr val="{color}"/></a:solidFill>{head}</a:ln></p:spPr></p:cxnSp>')


def titled(ctx, label, detail, ink="tx1", size=None, detail_size=None):
    """The paragraphs of a node: a bold first line (body size) and, when there is one, its detail (caption size)."""
    paras = [(label, size or ctx.BODY[1], True, ink)]
    if detail:
        paras.append((detail, detail_size or ctx.CAPTION_PT, False, ink))
    return paras


def node(ctx, name, box, paras, bar="accent1", fill="bg2", anchor="ctr", algn=None, spaced=True):
    """A group of a panel that holds the text and a bar along its top edge (`bar=None` leaves the bar out)."""
    i = ctx.ids
    x, y, cx, cy = box
    kids = [ctx.rect(i(), "Sheet", box, fill=fill, paras=paras, algn=algn, anchor=anchor,
                     ppr=ctx.SPACED if spaced and len(paras) > 1 else "")]
    if bar:
        kids.append(ctx.rect(i(), "Bar", (x, y, cx, BAR), fill=bar))
    return ctx.group(i(), name, kids)
