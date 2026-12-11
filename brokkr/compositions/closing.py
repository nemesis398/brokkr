"""Next steps and closing: a checklist of three to five steps (alone, or beside the recommendation panel), three
closing slides that are a master layout (plain, on a band, on the full accent ground), and two contact slides.

A step is one field, the step (18 to 20 pt) and its owner and date (14 pt); a contact holds a name and a role in
one field and the ways to reach the person in another. No slide here takes more than six elements.
"""
from . import _textkit as tk

TOP, BOTTOM, GAP = 1900000, 5650000, 200000
WORDS = {3: "Three", 4: "Four", 5: "Five"}
STEP_LEVEL = {3: 1, 4: 1, 5: 2}  # the step's body level by count


def _bare(slide, ctx):
    """Nothing to draw: the layout is the composition."""


def checklist(n, width):
    def draw(slide, ctx):
        i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
        pitch = min(900000, 3700000 // n)
        out = []
        for k in range(n):
            y = TOP + k * pitch
            out.append(ctx.group(i(), f"Step {k + 1}", [
                ctx.rect(i(), "Rule", (M, y, width, 9525), fill="bg2"),
                ctx.rect(i(), f"Checkbox {k + 1}", (M, y + (pitch - 360000) // 2, 360000, 360000), fill="bg2",
                         line="accent1"),
                tk.tbox(ctx, f"Step text {k + 1}", (M + 650000, y, width - 650000, pitch),
                        [tk.para(f"[Step {k + 1}]", ctx.BODY[STEP_LEVEL[n]], False, "tx1", tk.spacing(before=0)),
                         tk.para("[Owner, due date]", CAP, False, "tx2", tk.spacing(before=2))], anchor="ctr")]))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def contact_card(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    cw, ch = 5200000, 3500000
    card = ctx.group(i(), "Person", [
        ctx.card(i(), "Sheet", (M, TOP, cw, ch)),
        ctx.bar(i(), "Bar", (M, TOP, cw, 38100), fill="accent1"),
        ctx.rect(i(), "Portrait", (M + 300000, TOP + 330000, 1100000, 1100000), fill="accent1", geom="ellipse"),
        tk.tbox(ctx, "Name text", (M + 200000, TOP + 1700000, cw - 400000, 1500000),
                [tk.para("[Name]", ctx.QUOTE_PT, True, "tx1", tk.spacing(before=0)),
                 tk.para("[Role, organization]", CAP, False, "tx2", tk.spacing(before=6))])])
    x, pitch = M + cw + 600000, 1100000
    lines = []
    for k, label in enumerate(("Email", "Phone", "Web")):
        y = TOP + 100000 + k * pitch
        lines.append(ctx.group(i(), f"Way {k + 1}", [
            ctx.rect(i(), f"Marker {k + 1}", (x, y + 330000, 200000, 200000), fill="accent1"),
            tk.tbox(ctx, f"Way text {k + 1}", (x + 400000, y, ctx.CW - cw - 600000 - 400000, 860000),
                    [tk.para(f"[{label} address]" if k != 1 else "[Phone number]", ctx.BODY[1], False, "tx1"),
                     tk.para(f"[{label}]", CAP, False, "tx2", tk.spacing(before=2))], anchor="ctr")]))
    ctx.add(slide, card + "".join(lines) + ctx.note())


def contact_two(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    cw, ch = (ctx.CW - GAP) // 2, 3300000
    out = []
    for k in range(2):
        x = M + k * (cw + GAP)
        out.append(ctx.group(i(), f"Person {k + 1}", [
            ctx.card(i(), "Sheet", (x, TOP, cw, ch)),
            ctx.bar(i(), "Bar", (x, TOP, cw, 38100), fill=("accent1", "accent2")[k]),
            tk.tbox(ctx, f"Name text {k + 1}", (x + 200000, TOP + 250000, cw - 400000, 1100000),
                    [tk.para(f"[Name {k + 1}]", ctx.BODY[1], True, "tx1", tk.spacing(before=0)),
                     tk.para("[Role, organization]", CAP, False, "tx2", tk.spacing(before=4))]),
            ctx.rect(i(), "Rule", (x + 300000, TOP + 1500000, cw - 600000, 9525), fill="tx2"),
            tk.tbox(ctx, f"Reach text {k + 1}", (x + 200000, TOP + 1700000, cw - 400000, 1400000),
                    [tk.para("[name@example.org]", ctx.BODY[3], False, "tx1", tk.spacing(before=0)),
                     tk.para("[+00 000 000 000]", CAP, False, "tx2", tk.spacing(before=6))])]))
    ctx.add(slide, "".join(out) + ctx.note())


def compositions(ctx):
    out = []
    # With an eyebrow in the package's style, the title layouts carry its placeholder: the closing slides show it.
    style = getattr(ctx, "style", None)
    eyebrow = {16: "[Eyebrow]"} if style is not None and style.eyebrow is not None else {}
    for n in (3, 4, 5):
        out.append(dict(name=f"next-steps-{n}-checklist", title=f"{WORDS[n]} next steps as a checklist",
                        tags=["next-steps"], layout="Title Only", kind="next-steps", count=n, variant=1,
                        draw=checklist(n, ctx.CW)))
        out.append(dict(name=f"next-steps-{n}-panel", title=f"{WORDS[n]} next steps beside a decision panel",
                        tags=["next-steps"], layout="Content Right Panel", kind="next-steps", count=n, variant=2,
                        draw=checklist(n, 7000000), placeholders={20: "Decision needed: [what we ask of you]"}))
    for v, (suffix, label, layout) in enumerate((("plain", "plain", "Title"), ("band", "on an accent band", "Title Band"),
                                                 ("accent", "on a full accent ground", "Title Accent")), 1):
        out.append(dict(name=f"closing-{suffix}", title=f"Closing slide, {label}", tags=["contact"], layout=layout,
                        kind="contact", count=0, variant=v, heading="Thank you",
                        placeholders={1: "[Where to reach me]"} | eyebrow, draw=_bare))
    out.append(dict(name="contact-card", title="A contact slide for one person, with three ways to reach them",
                    tags=["contact"], layout="Title Only", kind="contact", count=1, variant=1, draw=contact_card))
    out.append(dict(name="contact-two", title="A contact slide for two people", tags=["contact"],
                    layout="Title Only", kind="contact", count=2, variant=1, draw=contact_two))
    return out
