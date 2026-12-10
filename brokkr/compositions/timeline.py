"""The timeline compositions: milestones along a horizontal line (3 to 6), alternating above and below it
(4 to 6), down a vertical line (3 to 5), and phases as bars on rows (3 to 5).

Every milestone or phase is one text shape (its date or name at 16 or 20 pt in the first paragraph, its detail at
14 pt), so a slide holds at most seven elements.
"""

WORDS = {3: "Three", 4: "Four", 5: "Five", 6: "Six"}
BAR_SPANS = {  # the phases' start and end in twelfths of the bar area
    3: [(0, 5), (4, 9), (8, 12)],
    4: [(0, 4), (3, 7), (6, 10), (8, 12)],
    5: [(0, 3), (2, 6), (4, 8), (7, 10), (9, 12)],
}


def milestone(ctx, name, box, k, size, algn=None, anchor=None):
    """One field: the date in the accent, the detail beneath it."""
    return ctx.text(ctx.ids(), name, box, [(f"[Date {k + 1}]", size, True, "accent1"),
                                           ("[What happens]", ctx.CAPTION_PT, False, "tx2")],
                    algn=algn, anchor=anchor, ppr=ctx.SPACED)


def dot(ctx, name, cx, cy, size=240000):
    return ctx.rect(ctx.ids(), name, (cx - size // 2, cy - size // 2, size, size), fill="accent1", geom="ellipse")


def horizontal(n):
    def draw(slide, ctx):
        M, CW, y = ctx.M, ctx.CW, 2700000
        pitch, size = CW // n, ctx.BODY[1 if n <= 4 else 3]
        out = [ctx.rect(ctx.ids(), "Line", (M, y - 9525, CW, 19050), fill="tx2")]
        for k in range(n):
            x = M + k * pitch
            out.append(ctx.group(ctx.ids(), f"Milestone {k + 1}", [
                ctx.rect(ctx.ids(), f"Stem {k + 1}", (x + 114000, y, 12700, 560000), fill="tx2"),
                dot(ctx, f"Dot {k + 1}", x + 120000, y),
                milestone(ctx, f"Milestone text {k + 1}", (x, y + 650000, pitch - 150000, 2000000), k, size)]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def alternating(n):
    def draw(slide, ctx):
        M, CW, y = ctx.M, ctx.CW, 3800000
        pitch, size = CW // n, ctx.BODY[1 if n <= 4 else 3]
        wide = min(2 * pitch - 200000, 3000000)
        out = [ctx.rect(ctx.ids(), "Line", (M, y - 9525, CW, 19050), fill="tx2")]
        for k in range(n):
            cx, above = M + k * pitch + pitch // 2, k % 2 == 0
            width = min(wide, 2 * (cx - M), 2 * (M + CW - cx))  # the end ones keep to the margins
            stem = (cx - 6350, y - 700000, 12700, 700000) if above else (cx - 6350, y, 12700, 700000)
            box = (cx - width // 2, 1900000, width, 1100000) if above else (cx - width // 2, 4600000, width, 1100000)
            out.append(ctx.group(ctx.ids(), f"Milestone {k + 1}", [
                ctx.rect(ctx.ids(), f"Stem {k + 1}", stem, fill="tx2"),
                dot(ctx, f"Dot {k + 1}", cx, y),
                milestone(ctx, f"Milestone text {k + 1}", box, k, size, algn="ctr",
                          anchor="b" if above else "t")]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def vertical(n):
    def draw(slide, ctx):
        M, top, bottom = ctx.M, 2050000, 5650000
        pitch = (bottom - top) // n
        x = M + 150000
        out = [ctx.rect(ctx.ids(), "Line", (x - 9525, top + 150000, 19050, pitch * (n - 1)), fill="tx2")]
        for k in range(n):
            y = top + k * pitch
            out.append(ctx.group(ctx.ids(), f"Milestone {k + 1}", [
                dot(ctx, f"Dot {k + 1}", x, y + 150000, 300000),
                milestone(ctx, f"Milestone text {k + 1}", (M + 600000, y, ctx.CW - 600000, pitch - 120000), k, ctx.BODY[1])]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def bars(n):
    def draw(slide, ctx):
        M, CW, top, bottom = ctx.M, ctx.CW, 1900000, 5650000
        label, left = 3500000, M + 3700000
        area = M + CW - left - 150000
        pitch = (bottom - top) // n
        out = []
        for k, (a, b) in enumerate(BAR_SPANS[n]):
            y = top + k * pitch
            out.append(ctx.group(ctx.ids(), f"Phase {k + 1}", [
                ctx.rect(ctx.ids(), f"Band {k + 1}", (M, y, CW, pitch - 70000), fill="bg2"),
                ctx.text(ctx.ids(), f"Phase text {k + 1}", (M + 100000, y + 20000, label, pitch - 110000),
                         [(f"[Phase {k + 1}]", ctx.BODY[1 if n <= 4 else 3], True),
                          ("[What it delivers]", ctx.CAPTION_PT, False, "tx2")], anchor="ctr", ppr=ctx.SPACED),
                ctx.rect(ctx.ids(), f"Bar {k + 1}", (left + area * a // 12, y + (pitch - 70000) // 2 - 150000,
                                                     area * (b - a) // 12, 300000), fill="accent1")]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def compositions(ctx):
    out = []
    for n in (3, 4, 5, 6):
        out.append(dict(name=f"timeline-horizontal-{n}", title=f"{WORDS[n]} milestones along a line",
                        tags=["timeline"], layout="Title Only", kind="timeline", count=n, variant=1,
                        heading=f"{WORDS[n]} milestones on the way", draw=horizontal(n)))
    for n in (4, 5, 6):
        out.append(dict(name=f"timeline-alternating-{n}", title=f"{WORDS[n]} milestones above and below a line",
                        tags=["timeline"], layout="Title Only", kind="timeline", count=n, variant=2,
                        heading=f"{WORDS[n]} milestones on the way", draw=alternating(n)))
    for n in (3, 4, 5):
        out.append(dict(name=f"timeline-vertical-{n}", title=f"{WORDS[n]} milestones down a vertical line",
                        tags=["timeline"], layout="Title Only", kind="timeline", count=n, variant=3,
                        heading=f"{WORDS[n]} milestones on the way", draw=vertical(n)))
    for n in (3, 4, 5):
        out.append(dict(name=f"timeline-bars-{n}", title=f"{WORDS[n]} phases as bars on rows",
                        tags=["timeline"], layout="Title Only", kind="timeline", count=n, variant=4,
                        heading=f"{WORDS[n]} phases over the year", draw=bars(n)))
    return out
