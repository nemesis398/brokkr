"""The serif fixture's own composition, brought in through Spec.compositions: an offer card with an eyebrow,
a heading and its detail, and a tag. It registers as a module of brokkr/compositions/ does and draws through
ctx's style helpers only."""


def offer(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    out = []
    for k in range(2):
        x, y, cw, ch = M + k * 5592000, 1900000, 5400000, 3400000
        out.append(ctx.group(i(), f"Offer {k + 1}", [
            ctx.card(i(), "Sheet", (x, y, cw, ch)),
            ctx.eyebrow(i(), f"Eyebrow {k + 1}", (x + 250000, y + 250000, cw - 500000, 400000), "[Kicker]"),
            ctx.text(i(), f"Offer text {k + 1}", (x + 250000, y + 750000, cw - 500000, 1700000),
                     [(f"[Offer {k + 1}]", ctx.BODY[1], True, "tx1"), ("[What it holds]", CAP, False, "tx2")],
                     ppr=ctx.SPACED),
            ctx.tag(i(), f"Tag {k + 1}", (x + 250000, y + ch - 700000, 1600000, 400000), fill="accent1",
                    paras=[("[Tag]", CAP, True, "bg1")], algn="ctr", anchor="ctr", nowrap=True)]))
    ctx.add(slide, "".join(out) + ctx.note())


def compositions(ctx):
    return [dict(name="serif-offer-cards", title="Two offer cards with an eyebrow and a tag", tags=["content"],
                 layout="Title Only", kind="basic", count=2, draw=offer)]
