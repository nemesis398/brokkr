"""Numbered points, two to eight: cards in a grid, rows with large numbers and circles on a line (two to six).

A point holds its text and its detail in one shape (the text at 16 to 20 pt, the detail at 14 pt), so a slide
takes at most seven elements of text. Eight points do not fit seven elements, so the eight-point compositions
are two panels (or two columns) of four: each panel is one field, a heading and four lines, and the badges beside
the lines sit on a fixed pitch, so the lines stay one line each.
"""
from . import _textkit as tk

WORDS = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight"}
TOP, BOTTOM, GAP = 1900000, 5650000, 200000
GRID = {2: (2, 1), 3: (3, 1), 4: (2, 2), 5: (3, 2), 6: (3, 2), 7: (4, 2)}  # columns, rows
CARD_LEVEL = {2: 1, 3: 1, 4: 2, 5: 2, 6: 2, 7: 3}  # the body level of a card's text, by count
ROW_LEVEL = {2: 1, 3: 1, 4: 1, 5: 2, 6: 2, 7: 3}
CIRCLE_LEVEL = {2: 1, 3: 1, 4: 1, 5: 2, 6: 3}
FOUR = 4  # lines in a panel of the eight-point compositions
PITCH, LINE, HEAD = 56, 20, 28  # pt between the lines of such a panel, a line's height and the heading's (each
# at least its type; a taller line widens the pitch by as much)



def cards(n):
    def draw(slide, ctx):
        if n == 8:
            return _panels_of_four(slide, ctx, cards=True)
        i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
        out = []
        cols, rows = GRID[n]
        cw = (ctx.CW - (cols - 1) * GAP) // cols
        ch = 3000000 if rows == 1 else (BOTTOM - TOP - GAP) // 2
        big = ctx.BODY[CARD_LEVEL[n]]
        for k in range(n):
            x, y = M + (k % cols) * (cw + GAP), TOP + (k // cols) * (ch + GAP)
            out.append(ctx.group(i(), f"Card {k + 1}", [
                ctx.rect(i(), "Sheet", (x, y, cw, ch), fill="bg2"),
                ctx.rect(i(), "Bar", (x, y, cw, 38100), fill="accent1"),
                ctx.rect(i(), f"Badge {k + 1}", (x + 200000, y + 180000, 400000, 400000), fill="accent1",
                         geom="ellipse", paras=[(str(k + 1), CAP, True, "bg1")], algn="ctr", anchor="ctr"),
                tk.tbox(ctx, f"Card text {k + 1}", (x + 110000, y + 650000, cw - 220000, ch - 750000),
                        [tk.para(f"[Point {k + 1}]", big, False, "tx1", tk.spacing(after=4)),
                         tk.para("[What it means]", CAP, False, "tx1")])]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def rows(n):
    def draw(slide, ctx):
        if n == 8:
            return _panels_of_four(slide, ctx, cards=False)
        i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
        pitch = min(950000, 3800000 // n)
        out = []
        for k in range(n):
            y = TOP + k * pitch
            out.append(ctx.group(i(), f"Row {k + 1}", [
                ctx.rect(i(), "Rule", (M, y, ctx.CW, 9525), fill="bg2"),
                ctx.text(i(), f"Number {k + 1}", (M, y, 1000000, pitch), [(f"0{k + 1}", ctx.NUMBER_PT, True, "accent1")],
                         anchor="ctr"),
                tk.tbox(ctx, f"Row text {k + 1}", (M + 1100000, y, ctx.CW - 1100000, pitch),
                        [tk.para(f"[Point {k + 1}]", ctx.BODY[ROW_LEVEL[n]], False, "tx1", tk.spacing(after=2)),
                         tk.para("[What it means]", CAP, False, "tx2")], anchor="ctr")]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def circles(n):
    def draw(slide, ctx):
        i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
        cw = ctx.CW // n
        out = [ctx.rect(i(), "Line", (M, 2400000 - 19050, ctx.CW, 38100), fill="bg2")]
        for k in range(n):
            cx = M + k * cw + cw // 2
            out.append(ctx.group(i(), f"Point {k + 1}", [
                ctx.rect(i(), f"Marker {k + 1}", (cx - 250000, 2150000, 500000, 500000), fill="accent1",
                         geom="ellipse", paras=[(str(k + 1), ctx.BODY[1], True, "bg1")], algn="ctr", anchor="ctr"),
                tk.tbox(ctx, f"Point text {k + 1}", (cx - cw // 2 + 60000, 2950000, cw - 120000, 2600000),
                        [tk.para(f"[Point {k + 1}]", ctx.BODY[CIRCLE_LEVEL[n]], False, "tx1", tk.spacing(after=4), "ctr"),
                         tk.para("[What it means]", CAP, False, "tx2", "", "ctr")])]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def _panels_of_four(slide, ctx, cards):
    """Eight points as two panels or columns of four: a heading and four lines in one field, a badge beside
    each line on a fixed pitch (an exact line height and the space before each line only: renderers differ on
    the space after one line plus the space before the next)."""
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    cw = (ctx.CW - GAP) // 2
    head, line = tk.line(HEAD, ctx.BODY[1]), tk.line(LINE, ctx.BODY[3])
    pitch = PITCH + line - LINE
    out = []
    for c in range(2):
        x, y = M + c * (cw + GAP), TOP
        text_y = y + 200000
        parts = []
        if cards:
            parts += [ctx.rect(i(), "Sheet", (x, y, cw, 3750000), fill="bg2"),
                      ctx.rect(i(), "Bar", (x, y, cw, 38100), fill="accent1")]
        else:
            parts.append(ctx.rect(i(), "Rule", (x, y, cw, 9525), fill="bg2"))
        first = text_y + 45720 + head * tk.PT  # the foot of the heading
        for k in range(FOUR):
            n = c * FOUR + k + 1
            mid = first + round((k * pitch + pitch - line / 2) * tk.PT)  # the line sits at the foot of its cell
            if cards:
                parts.append(ctx.rect(i(), f"Badge {n}", (x + 200000, mid - 160000, 320000, 320000), fill="accent1",
                                      geom="ellipse", paras=[(str(n), CAP, True, "bg1")], algn="ctr", anchor="ctr"))
            else:
                parts.append(ctx.text(i(), f"Number {n}", (x, mid - 250000, 800000, 500000),
                                      [(f"0{n}", ctx.NUMBER_PT, True, "accent1")], anchor="ctr"))
        left = 800000 if cards else 900000
        lines = [tk.para(f"[Points {c * FOUR + 1} to {c * FOUR + FOUR}]", ctx.BODY[1], True, "tx1",
                         tk.spacing(line=head))]
        lines += [tk.para(f"[Point {c * FOUR + k + 1}]", ctx.BODY[3], False, "tx1",
                          tk.spacing(line=line, before=pitch - line)) for k in range(FOUR)]
        parts.append(tk.tbox(ctx, f"Panel text {c + 1}", (x + left - 91440, text_y, cw - left - 100000, 3300000), lines))
        out.append(ctx.group(i(), f"Panel {c + 1}", parts))
    ctx.add(slide, "".join(out) + ctx.note())


def compositions(ctx):
    out = []
    for n in range(2, 9):
        count = WORDS[n]
        grid = {8: "two panels of four"}.get(n, "a grid")
        cols = {8: "two columns of four"}.get(n, "large numbers")
        out.append(dict(name=f"numbered-{n}-cards", title=f"{count} numbered points as cards, {grid}",
                        tags=[f"numbered-{n}"], layout="Title Only", kind="numbered", count=n, variant=1,
                        draw=cards(n)))
        out.append(dict(name=f"numbered-{n}-rows", title=f"{count} numbered points as rows, {cols}",
                        tags=[f"numbered-{n}"], layout="Title Only", kind="numbered", count=n, variant=2,
                        draw=rows(n)))
        if n <= 6:
            out.append(dict(name=f"numbered-{n}-circles", title=f"{count} numbered points as circles on a line",
                            tags=[f"numbered-{n}"], layout="Title Only", kind="numbered", count=n, variant=3,
                            draw=circles(n)))
    return out
