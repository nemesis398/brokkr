"""Architecture: layers stacked (three, four or five) and a hub with four or six spokes.

A layer and a spoke each hold a text and its detail in one shape, so a deck fills one element per part:
the layers from the top down, the hub first and then its spokes, left and right in turn.
"""
from ._wires import line, node, titled


def _layers(n):
    def draw(slide, ctx):
        i, M, CW = ctx.ids, ctx.M, ctx.CW
        gap = 160000
        h = min(900000, (3750000 - (n - 1) * gap) // n)
        out = []
        for k in range(n):
            y = 1900000 + k * (h + gap)
            out.append(ctx.group(i(), f"Layer {k + 1}", [
                ctx.rect(i(), "Sheet", (M, y, CW, h), fill="bg2"),
                ctx.rect(i(), "Bar", (M, y, 114300, h), fill=f"accent{k % 6 + 1}"),
                ctx.text(i(), f"Layer text {k + 1}", (M + 300000, y, CW - 500000, h),
                         titled(ctx, f"[Layer {k + 1}]", "[What it holds]"), anchor="ctr")]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def _hub(n):
    def draw(slide, ctx):
        i, M, CW = ctx.ids, ctx.M, ctx.CW
        rows = n // 2
        sw, sh = 3000000, 1000000 if rows == 2 else 900000
        hub_w, hub_h = 3000000, 1300000 if rows == 2 else 1500000
        mid_x, mid_y = M + CW // 2, 3775000
        centers = [2800000, 4750000] if rows == 2 else [2500000, 3775000, 5050000]
        offsets = [-300000, 300000] if rows == 2 else [-450000, 0, 450000]
        hub = (mid_x - hub_w // 2, mid_y - hub_h // 2, hub_w, hub_h)
        wires, spokes = [], []
        for r in range(rows):
            for side in (0, 1):
                k = 2 * r + side
                x = M if side == 0 else M + CW - sw
                inner = x + sw if side == 0 else x
                edge = hub[0] if side == 0 else hub[0] + hub_w
                wires.append(line(i(), f"Spoke wire {k + 1}", (inner, centers[r]), (edge, mid_y + offsets[r])))
                spokes.append(node(ctx, f"Spoke {k + 1}", (x, centers[r] - sh // 2, sw, sh),
                                   titled(ctx, f"[Spoke {k + 1}]", "[What it does]"), bar=f"accent{k % 6 + 1}"))
        core = ctx.rect(i(), "Hub", hub, fill="accent1", geom="roundRect", algn="ctr", anchor="ctr",
                        paras=titled(ctx, "[Core]", "[What it serves]", "bg1"), ppr=ctx.SPACED)
        ctx.add(slide, "".join(wires) + core + "".join(spokes) + ctx.note())
    return draw


def compositions(ctx):
    tags = ["architecture"]
    out = [dict(name=f"architecture-layers-{n}", title=f"{word} layers stacked", tags=tags, layout="Title Only",
                kind="architecture", count=n, variant=1, draw=_layers(n))
           for n, word in ((3, "Three"), (4, "Four"), (5, "Five"))]
    out += [dict(name=f"architecture-hub-{n}", title=f"A hub with {word} spokes", tags=tags, layout="Title Only",
                 kind="architecture", count=n, variant=2, draw=_hub(n)) for n, word in ((4, "four"), (6, "six"))]
    return out
