"""Comparisons: two columns, three columns, before and after with an arrow, and pros and cons with a verdict.

A column is one field: a heading (20 pt, bold) and its lines (14 or 16 pt), so a slide takes two to three
elements of text. The signs of the pros and cons and the arrow between before and after are drawn shapes
without text, so they never count as a field.
"""
from . import _textkit as tk

TOP, GAP = 1900000, 200000


def _column(ctx, box, bar, name, detail_pt, lines=4, muted=False, heading="Option"):
    """One panel with a bar on top and a field: heading and lines. Returns the group's XML."""
    i = ctx.ids
    x, y, cw, ch = box
    paras = [tk.para(f"[{heading}]", ctx.BODY[1], True, "tx1")]
    paras += [tk.para(f"[{w} point]", detail_pt, False, "tx2" if muted else "tx1", tk.spacing(before=10))
              for w in ("First", "Second", "Third", "Fourth", "Fifth")[:lines]]
    return ctx.group(i(), name, [
        ctx.rect(i(), "Sheet", box, fill="bg2"),
        ctx.rect(i(), "Bar", (x, y, cw, 38100), fill=bar),
        tk.tbox(ctx, f"{name} text", (x + 200000, y + 230000, cw - 400000, ch - 400000), paras)])


def two_columns(slide, ctx):
    cw = (ctx.CW - GAP) // 2
    out = [_column(ctx, (ctx.M + k * (cw + GAP), TOP, cw, 3500000), ("accent1", "accent2")[k],
                   f"Column {k + 1}", ctx.BODY[3], heading=f"Option {'AB'[k]}") for k in range(2)]
    ctx.add(slide, "".join(out) + ctx.note())


def three_columns(slide, ctx):
    cw = (ctx.CW - 2 * GAP) // 3
    out = [_column(ctx, (ctx.M + k * (cw + GAP), TOP, cw, 3500000), ("accent1", "accent2", "accent3")[k],
                   f"Column {k + 1}", ctx.CAPTION_PT, heading=f"Option {'ABC'[k]}") for k in range(3)]
    ctx.add(slide, "".join(out) + ctx.note())


def before_after(slide, ctx):
    i, gap = ctx.ids, 1200000
    cw = (ctx.CW - gap) // 2
    left = _column(ctx, (ctx.M, TOP, cw, 3500000), "tx2", "Before", ctx.BODY[3], muted=True, heading="Before")
    right = _column(ctx, (ctx.M + cw + gap, TOP, cw, 3500000), "accent3", "After", ctx.BODY[3], heading="After")
    arrow = ctx.rect(i(), "Arrow", (ctx.M + cw + 250000, TOP + 1500000, gap - 500000, 600000), fill="accent1",
                     geom="rightArrow")
    ctx.add(slide, left + arrow + right + ctx.note())


def pros_cons(slide, ctx):
    i = ctx.ids
    cw, ch = (ctx.CW - GAP) // 2, 2650000
    out = []
    for k, (bar, sign, heading) in enumerate((("accent3", "mathPlus", "Pros"), ("accent5", "mathMinus", "Cons"))):
        x = ctx.M + k * (cw + GAP)
        out.append(ctx.group(i(), heading, [
            _column(ctx, (x, TOP, cw, ch), bar, f"{heading} column", ctx.BODY[3], heading=heading),
            ctx.rect(i(), f"{heading} sign", (x + cw - 560000, TOP + 230000, 360000, 360000), fill=bar, geom=sign)]))
    y = TOP + ch + GAP
    out.append(ctx.group(i(), "Verdict", [
        ctx.rect(i(), "Sheet", (ctx.M, y, ctx.CW, 800000), fill="bg2"),
        ctx.rect(i(), "Bar", (ctx.M, y, 38100, 800000), fill="accent1"),
        tk.tbox(ctx, "Verdict text", (ctx.M + 200000, y, ctx.CW - 400000, 800000),
                [tk.para("[Verdict: what to do]", ctx.BODY[1], False, "tx1")], anchor="ctr")]))
    ctx.add(slide, "".join(out) + ctx.note())


def compositions(ctx):
    def entry(name, title, count, variant, draw):
        return dict(name=name, title=title, tags=["comparison"], layout="Title Only", kind="comparison",
                    count=count, variant=variant, draw=draw)

    return [
        entry("comparison-2-columns", "Two options in two columns", 2, 1, two_columns),
        entry("comparison-before-after", "Before and after, with an arrow between", 2, 2, before_after),
        entry("comparison-pros-cons", "Pros and cons with a verdict", 2, 3, pros_cons),
        entry("comparison-3-columns", "Three options in three columns", 3, 1, three_columns),
    ]
