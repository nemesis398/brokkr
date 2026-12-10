"""The process compositions: numbered chevrons, arrows on a line and cards with arrows, for 3 to 6 steps, and a
snake of cards in two rows for 7.

Every step is one text shape (its name at 16 or 20 pt, its detail at 14 pt), so a slide holds at most seven
elements. A step of 8 would need an eighth element and stays out of the kit.
"""

FIELD_LEVEL = {3: 1, 4: 1, 5: 3, 6: 3, 7: 1}  # the step name's body level by count
HEADINGS = {3: "Three steps from start to result", 4: "Four steps from start to result",
            5: "Five steps from start to result", 6: "Six steps from start to result",
            7: "Seven steps in two rows"}
WORDS = {3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven"}


def tags(n):
    return ["process", "process-up-to-5" if n <= 5 else "process-6-plus"]


def line(ctx, name, start, end, color="tx2", width=28575, arrow=True):
    """A straight connector from start to end, (x, y) each, with an arrowhead at the end."""
    (x1, y1), (x2, y2) = start, end
    flip = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
    head = '<a:tailEnd type="triangle" w="med" len="med"/>' if arrow else ""
    return (f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{ctx.ids()}" name="{name}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
            f'<p:spPr><a:xfrm{flip}><a:off x="{min(x1, x2)}" y="{min(y1, y2)}"/>'
            f'<a:ext cx="{abs(x2 - x1)}" cy="{abs(y2 - y1)}"/></a:xfrm><a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
            f'<a:ln w="{width}"><a:solidFill><a:schemeClr val="{color}"/></a:solidFill>{head}</a:ln></p:spPr></p:cxnSp>')


def step_text(ctx, name, box, k, n, algn=None, anchor=None):
    return ctx.text(ctx.ids(), name, box, [(f"[Step {k + 1}]", ctx.BODY[FIELD_LEVEL[n]], True),
                                           ("[What happens]", ctx.CAPTION_PT, False, "tx2")],
                    algn=algn, anchor=anchor, ppr=ctx.SPACED)


def chevrons(n):
    def draw(slide, ctx):
        M, CW, h, gap = ctx.M, ctx.CW, 900000, 60000
        depth = h // 2  # a chevron's point is half its height deep
        cw = (CW + (n - 1) * (depth - gap)) // n
        pitch = cw - depth + gap
        out = []
        for k in range(n):
            x = M + k * pitch
            out.append(ctx.group(ctx.ids(), f"Step {k + 1}", [
                ctx.rect(ctx.ids(), f"Chevron {k + 1}", (x, 2250000, cw, h), fill="accent1",
                         geom="homePlate" if k == 0 else "chevron", paras=[(str(k + 1), ctx.BODY[1], True, "bg1")],
                         algn="ctr", anchor="ctr"),
                step_text(ctx, f"Step text {k + 1}", (x, 3350000, pitch - 120000, 2000000), k, n)]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def on_a_line(n):
    def draw(slide, ctx):
        M, CW, size = ctx.M, ctx.CW, 400000
        pitch = CW // n
        out = [line(ctx, "Path", (M, 2700000), (M + CW, 2700000), width=38100)]
        for k in range(n):
            cx = M + pitch * k + pitch // 2
            out.append(ctx.group(ctx.ids(), f"Step {k + 1}", [
                ctx.rect(ctx.ids(), f"Marker {k + 1}", (cx - size // 2, 2700000 - size // 2, size, size),
                         fill="accent1", geom="ellipse", paras=[(str(k + 1), ctx.CAPTION_PT, True, "bg1")],
                         algn="ctr", anchor="ctr"),
                step_text(ctx, f"Step text {k + 1}", (cx - pitch // 2 + 60000, 3250000, pitch - 120000, 2000000),
                          k, n, algn="ctr")]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def card(ctx, k, n, x, y, cw, ch, text_box):
    return ctx.group(ctx.ids(), f"Step {k + 1}", [
        ctx.rect(ctx.ids(), "Sheet", (x, y, cw, ch), fill="bg2"),
        ctx.rect(ctx.ids(), "Bar", (x, y, cw, 38100), fill="accent1"),
        ctx.rect(ctx.ids(), f"Badge {k + 1}", (x + text_box[0], y + 200000, 400000, 400000), fill="accent1",
                 geom="ellipse", paras=[(str(k + 1), ctx.CAPTION_PT, True, "bg1")], algn="ctr", anchor="ctr"),
        step_text(ctx, f"Step text {k + 1}", (x + text_box[0], y + text_box[1], cw - 2 * text_box[0], text_box[2]),
                  k, n)])


def cards_with_arrows(n):
    def draw(slide, ctx):
        M, CW, y, ch = ctx.M, ctx.CW, 2300000, 2600000
        gap = 320000 if n <= 4 else 280000
        cw = (CW - (n - 1) * gap) // n
        pad = 200000 if n <= 4 else 140000
        out = []
        for k in range(n):
            x = M + k * (cw + gap)
            out.append(card(ctx, k, n, x, y, cw, ch, (pad, 800000, ch - 1000000)))
            if k < n - 1:
                out.append(line(ctx, f"Arrow {k + 1}", (x + cw, y + ch // 2), (x + cw + gap, y + ch // 2)))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def snake(slide, ctx):
    """Seven cards: four in the top row, then three in the bottom row running back from right to left."""
    M, CW, ch, gap, vgap = ctx.M, ctx.CW, 1750000, 300000, 300000
    cw = (CW - 3 * gap) // 4
    y1, y2 = 1900000, 1900000 + ch + vgap
    col = lambda c: M + c * (cw + gap)
    spots = [(col(c), y1) for c in range(4)] + [(col(c), y2) for c in (3, 2, 1)]
    out = []
    for k, (x, y) in enumerate(spots):
        out.append(card(ctx, k, 7, x, y, cw, ch, (150000, 650000, ch - 700000)))
    mid = ch // 2
    for c in range(3):
        out.append(line(ctx, f"Arrow {c + 1}", (col(c) + cw, y1 + mid), (col(c + 1), y1 + mid)))
    out.append(line(ctx, "Arrow 4", (col(3) + cw // 2, y1 + ch), (col(3) + cw // 2, y2)))
    for c in (3, 2):
        out.append(line(ctx, f"Arrow {9 - c}", (col(c), y2 + mid), (col(c - 1) + cw, y2 + mid)))
    ctx.add(slide, "".join(out) + ctx.note())


def compositions(ctx):
    out = []
    for n in (3, 4, 5, 6):
        out += [
            dict(name=f"process-chevrons-{n}", title=f"{WORDS[n]} numbered chevrons with text beneath",
                 tags=tags(n), layout="Title Only", kind="process", count=n, variant=1, heading=HEADINGS[n],
                 draw=chevrons(n)),
            dict(name=f"process-line-{n}", title=f"{WORDS[n]} steps as markers on an arrow",
                 tags=tags(n), layout="Title Only", kind="process", count=n, variant=2, heading=HEADINGS[n],
                 draw=on_a_line(n)),
            dict(name=f"process-cards-{n}", title=f"{WORDS[n]} cards joined by arrows",
                 tags=tags(n), layout="Title Only", kind="process", count=n, variant=3, heading=HEADINGS[n],
                 draw=cards_with_arrows(n)),
        ]
    out.append(dict(name="process-snake-7", title="Seven cards in two rows, the flow turning back",
                    tags=tags(7), layout="Title Only", kind="process", count=7, variant=1, heading=HEADINGS[7],
                    draw=snake))
    return out
