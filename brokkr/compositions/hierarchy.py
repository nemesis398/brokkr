"""Hierarchy: a tree of two levels (three or four children), a tree of three levels, an org chart and a pyramid.

Every drawing keeps to seven fields or fewer. A box holds its text and its detail in one shape, so a deck
fills one element per box, in reading order (the top first, then each branch with what hangs on it).
"""
from ._wires import line, node, titled

TOP = 1900000


def _span(ctx, n, gap):
    """Width and left edges of n boxes side by side across the margins."""
    w = (ctx.CW - (n - 1) * gap) // n
    return w, [ctx.M + k * (w + gap) for k in range(n)]


def _tree(n):
    def draw(slide, ctx):
        i, M, CW = ctx.ids, ctx.M, ctx.CW
        w, xs = _span(ctx, n, 250000)
        mid, rw = M + CW // 2, 4200000
        top, bus, kids = (TOP, 900000), 3250000, (3600000, 1500000)
        wires = [line(i(), "Stem", (mid, top[0] + top[1]), (mid, bus)),
                 line(i(), "Bus", (xs[0] + w // 2, bus), (xs[-1] + w // 2, bus))]
        boxes = [node(ctx, "Root", (mid - rw // 2, *top[:1], rw, top[1]), titled(ctx, "[Root]", "[What it holds together]",
                                                                                 "bg1"), bar=None, fill="accent1")]
        for k, x in enumerate(xs):
            wires.append(line(i(), f"Branch {k + 1}", (x + w // 2, bus), (x + w // 2, kids[0])))
            boxes.append(node(ctx, f"Child {k + 1}", (x, kids[0], w, kids[1]),
                              titled(ctx, f"[Child {'ABCD'[k]}]", "[What it does]"), anchor="t"))
        ctx.add(slide, "".join(wires + boxes) + ctx.note())
    return draw


def _levels(slide, ctx):
    i, M, CW = ctx.ids, ctx.M, ctx.CW
    w, xs = _span(ctx, 4, 250000)
    mid, rw, bw = M + CW // 2, 3600000, 3400000
    centers = [x + w // 2 for x in xs]
    heads = [(centers[0] + centers[1]) // 2, (centers[2] + centers[3]) // 2]
    bus1, bus2 = 2950000, 4100000
    wires = [line(i(), "Stem", (mid, 2650000), (mid, bus1)), line(i(), "Bus", (heads[0], bus1), (heads[1], bus1))]
    boxes = [node(ctx, "Root", (mid - rw // 2, 1900000, rw, 750000), titled(ctx, "[Root]", "[What it holds together]", "bg1"),
                  bar=None, fill="accent1")]
    for j, c in enumerate(heads):
        wires += [line(i(), f"Branch {j + 1}", (c, bus1), (c, 3250000)), line(i(), f"Stem {j + 1}", (c, 4000000), (c, bus2)),
                  line(i(), f"Bus {j + 1}", (centers[2 * j], bus2), (centers[2 * j + 1], bus2))]
        boxes.append(node(ctx, f"Branch {j + 1}", (c - bw // 2, 3250000, bw, 750000),
                          titled(ctx, f"[Branch {'AB'[j]}]", "[What it covers]")))
        for k in (2 * j, 2 * j + 1):
            wires.append(line(i(), f"Leaf wire {k + 1}", (centers[k], bus2), (centers[k], 4250000)))
            boxes.append(node(ctx, f"Leaf {k + 1}", (xs[k], 4250000, w, 1300000),
                              titled(ctx, f"[Leaf {k + 1}]", "[Its detail]"), bar="accent2", anchor="t"))
    ctx.add(slide, "".join(wires + boxes) + ctx.note())


def _person(ctx, name, box, paras, ink="tx1"):
    """A card with a round avatar on its left; the text box is the field."""
    i = ctx.ids
    x, y, cx, cy = box
    return ctx.group(i(), name, [
        ctx.rect(i(), "Sheet", box, fill="bg2"),
        ctx.rect(i(), "Bar", (x, y, 38100, cy), fill="accent1"),
        ctx.rect(i(), "Avatar", (x + 200000, y + (cy - 500000) // 2, 500000, 500000), fill="accent1", geom="ellipse"),
        ctx.text(i(), "Person", (x + 850000, y, cx - 950000, cy), paras, anchor="ctr")])


def _org(slide, ctx):
    i, M, CW = ctx.ids, ctx.M, ctx.CW
    lw, xs = _span(ctx, 3, 396000)
    mid, tw = M + CW // 2, 4200000
    bus = 3000000
    wires = [line(i(), "Stem", (mid, 2800000), (mid, bus)), line(i(), "Bus", (xs[0] + lw // 2, bus), (xs[-1] + lw // 2, bus))]
    boxes = [_person(ctx, "Head", (mid - tw // 2, 1900000, tw, 900000), titled(ctx, "[Head of unit]", "[Role]"))]
    for k, x in enumerate(xs):
        c = x + lw // 2
        wires += [line(i(), f"Lead wire {k + 1}", (c, bus), (c, 3200000)), line(i(), f"Team wire {k + 1}", (c, 4100000), (c, 4500000))]
        boxes += [_person(ctx, f"Lead {k + 1}", (x, 3200000, lw, 900000), titled(ctx, f"[Lead {'ABC'[k]}]", "[Role]")),
                  node(ctx, f"Team {k + 1}", (x, 4500000, lw, 650000), [(f"[Team member {'ABC'[k]}]", ctx.BODY[3], False, "tx1")],
                       bar="accent2", spaced=False)]
    ctx.add(slide, "".join(wires + boxes) + ctx.note())


def _pyramid(slide, ctx):
    i, M, CW = ctx.ids, ctx.M, ctx.CW
    widths, h, gap, cx = (1100000, 2300000, 3500000, 4700000), 800000, 120000, M + 2350000
    tx = M + 5300000
    out = []
    for k, w in enumerate(widths):
        y = 1950000 + k * (h + gap)
        out.append(ctx.group(i(), f"Level {k + 1}", [
            ctx.rect(i(), "Step", (cx - w // 2, y, w, h), fill=f"accent{k + 1}"),
            ctx.text(i(), f"Level text {k + 1}", (tx, y, M + CW - tx, h),
                     [(f"[Level {k + 1}]", ctx.BODY[1], True, "tx1"), ("[What sits there]", ctx.CAPTION_PT, False, "tx2")],
                     ppr=ctx.SPACED, anchor="ctr")]))
    ctx.add(slide, "".join(out) + ctx.note())


def compositions(ctx):
    tags = ["hierarchy"]
    return [
        dict(name="hierarchy-tree-3", title="A root with three children", tags=tags, layout="Title Only",
             kind="hierarchy", count=3, variant=1, draw=_tree(3)),
        dict(name="hierarchy-org-chart", title="An org chart: a head, three leads and their teams", tags=tags,
             layout="Title Only", kind="hierarchy", count=3, variant=2, draw=_org),
        dict(name="hierarchy-tree-4", title="A root with four children", tags=tags, layout="Title Only",
             kind="hierarchy", count=4, variant=1, draw=_tree(4)),
        dict(name="hierarchy-tree-levels", title="A tree of three levels: a root, two branches, four leaves",
             tags=tags, layout="Title Only", kind="hierarchy", count=4, variant=2, draw=_levels),
        dict(name="hierarchy-pyramid", title="A pyramid of four levels with text beside it", tags=tags,
             layout="Title Only", kind="hierarchy", count=4, variant=3, draw=_pyramid),
    ]
