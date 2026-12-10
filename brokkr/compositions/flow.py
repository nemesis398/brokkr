"""Flow: boxes in a row joined by arrows (three or four), a flow that branches in two, and a loop (four or six).

A box holds a text and its detail in one shape, so a deck fills one element per box, in the order the flow
runs. An arrow ends on the edge of the box it points at, so a deck that fills fewer boxes loses the arrows
that belonged to the missing ones.
"""
from ._wires import line, node, titled

MID_Y = 3775000  # the middle of the drawing area


def _row(n):
    def draw(slide, ctx):
        i, M, CW = ctx.ids, ctx.M, ctx.CW
        gap = 600000 if n == 3 else 450000
        w = (CW - (n - 1) * gap) // n
        h, y = 1900000, MID_Y - 950000
        wires, boxes = [], []
        for k in range(n):
            x = M + k * (w + gap)
            if k:
                wires.append(line(i(), f"Arrow {k}", (x - gap, MID_Y), (x, MID_Y), arrow=True))
            last = k == n - 1
            boxes.append(node(ctx, f"Step {k + 1}", (x, y, w, h),
                              titled(ctx, f"[Step {k + 1}]", "[What happens]", "bg1" if last else "tx1"),
                              bar=None if last else "accent1", fill="accent1" if last else "bg2", algn="ctr"))
        ctx.add(slide, "".join(wires + boxes) + ctx.note())
    return draw


def _branch(slide, ctx):
    i, M, CW = ctx.ids, ctx.M, ctx.CW
    w = 2800000
    gap = (CW - 3 * w) // 2
    xa, xb, xc = M, M + w + gap, M + 2 * (w + gap)
    top, low = 2750000, 4800000
    start = node(ctx, "Start", (xa, MID_Y - 650000, w, 1300000), titled(ctx, "[Start]", "[What comes in]"), algn="ctr")
    decide = ctx.group(i(), "Decision", [ctx.rect(
        i(), "Decision box", (xb, MID_Y - 650000, w, 1300000), line="accent1", algn="ctr", anchor="ctr",
        paras=titled(ctx, "[Decision]", "[What is asked]"), ppr=ctx.SPACED)])
    yes = node(ctx, "Outcome 1", (xc, top - 550000, w, 1100000), titled(ctx, "[Outcome 1]", "[If yes]"), bar="accent3",
               algn="ctr")
    no = node(ctx, "Outcome 2", (xc, low - 550000, w, 1100000), titled(ctx, "[Outcome 2]", "[If no]"), bar="accent5",
              algn="ctr")
    wires = [line(i(), "Arrow 1", (xa + w, MID_Y), (xb, MID_Y), arrow=True),
             line(i(), "Arrow 2", (xb + w, MID_Y), (xc, top), arrow=True),
             line(i(), "Arrow 3", (xb + w, MID_Y), (xc, low), arrow=True)]
    ctx.add(slide, "".join(wires) + start + decide + yes + no + ctx.note())


def _loop(n):
    """Two rows: the top one runs left to right, the bottom one back, and the arrows close the ring."""
    def draw(slide, ctx):
        i, M, CW = ctx.ids, ctx.M, ctx.CW
        cols = n // 2
        if cols == 2:
            w, gap = 4200000, 1500000
        else:
            w, gap = 2900000, (CW - 3 * 2900000) // 2
        h, y1, y2 = (1450000, 1950000, 4150000) if cols == 2 else (1400000, 1950000, 4150000)
        x0 = M + (CW - cols * w - (cols - 1) * gap) // 2
        xs = [x0 + c * (w + gap) for c in range(cols)]
        spots = [(xs[c], y1) for c in range(cols)] + [(xs[c], y2) for c in reversed(range(cols))]
        wires = []
        for k in range(n):
            (ax, ay), (bx, by) = spots[k], spots[(k + 1) % n]
            if ay == by:  # along a row: from the side of one box to the facing side of the next
                start, end = ((ax + w, ay + h // 2), (bx, by + h // 2)) if bx > ax else (
                    (ax, ay + h // 2), (bx + w, by + h // 2))
            else:  # between the rows: from the edge of one box to the edge of the other
                start, end = ((ax + w // 2, ay + h), (bx + w // 2, by)) if by > ay else (
                    (ax + w // 2, ay), (bx + w // 2, by + h))
            wires.append(line(i(), f"Arrow {k + 1}", start, end, arrow=True))
        boxes = [node(ctx, f"Step {k + 1}", (*spots[k], w, h), titled(ctx, f"[Step {k + 1}]", "[What happens]"),
                      bar=f"accent{k % 6 + 1}", algn="ctr") for k in range(n)]
        ctx.add(slide, "".join(wires + boxes) + ctx.note())
    return draw


def compositions(ctx):
    tags = ["flow"]
    return [
        dict(name="flow-boxes-3", title="Three boxes in a row joined by arrows", tags=tags, layout="Title Only",
             kind="flow", count=3, variant=1, draw=_row(3)),
        dict(name="flow-boxes-4", title="Four boxes in a row joined by arrows", tags=tags, layout="Title Only",
             kind="flow", count=4, variant=1, draw=_row(4)),
        dict(name="flow-branch", title="A flow that branches in two after a decision", tags=tags,
             layout="Title Only", kind="flow", count=4, variant=2, draw=_branch),
        dict(name="flow-loop-4", title="A loop of four steps", tags=tags, layout="Title Only", kind="flow",
             count=4, variant=3, draw=_loop(4)),
        dict(name="flow-loop-6", title="A loop of six steps", tags=tags, layout="Title Only", kind="flow",
             count=6, variant=1, draw=_loop(6)),
    ]
