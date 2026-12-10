"""The six first compositions of the kit: cards, stations, rules, columns, panel and a chart.

Each holds a text and its detail in one shape (a first paragraph at 20 pt, the rest at 14 pt), so a kit
slide takes at most seven elements.
"""


def cards(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    out = []
    for k in range(3):
        x, y, cw, ch = M + k * 3746000, 1900000, 3500000, 2500000
        out.append(ctx.group(i(), f"Card {k + 1}", [
            ctx.rect(i(), "Sheet", (x, y, cw, ch), fill="bg2"),
            ctx.rect(i(), "Bar", (x, y, cw, 38100), fill="accent1"),
            ctx.rect(i(), f"Badge {k + 1}", (x + 200000, y + 250000, 400000, 400000), fill="accent1", geom="ellipse",
                     paras=[(f"0{k + 1}", CAP, True, "bg1")], algn="ctr", anchor="ctr", nowrap=True),
            ctx.text(i(), f"Card text {k + 1}", (x + 200000, y + 800000, cw - 400000, 1500000),
                     [(f"[Key point {'ABC'[k]}]", ctx.BODY[1], False, "tx1"), ("[What makes it]", CAP, False, "tx1")],
                     ppr=ctx.SPACED)]))
    ctx.add(slide, "".join(out) + ctx.note())


def stations(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    out = [ctx.rect(i(), "Path", (M, 2400000, ctx.CW, 38100), fill="bg2")]
    for k in range(4):
        cx = 1900000 + k * 2750000
        out.append(ctx.group(i(), f"Station {k + 1}", [
            ctx.rect(i(), f"Marker {k + 1}", (cx - 200000, 2219050, 400000, 400000), fill="accent1", geom="ellipse",
                     paras=[(str(k + 1), CAP, True, "bg1")], algn="ctr", anchor="ctr"),
            ctx.text(i(), f"Stop {k + 1}", (cx - 1250000, 2900000, 2500000, 1400000),
                     [(f"[Stop {k + 1}]", ctx.BODY[1], True), ("[What happens]", CAP, False, "tx2")], algn="ctr",
                     ppr=ctx.SPACED)]))
    ctx.add(slide, "".join(out) + ctx.note())


def rules(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    out = []
    for k in range(4):
        y = 1900000 + k * 950000
        out.append(ctx.group(i(), f"Rule {k + 1}", [
            ctx.rect(i(), f"Badge {k + 1}", (M, y + 50000, 400000, 400000), fill="accent1",
                     paras=[(str(k + 1), CAP, True, "bg1")], algn="ctr", anchor="ctr"),
            ctx.text(i(), f"Rule text {k + 1}", (1150000, y, 9800000, 800000),
                     [(f"[Rule {k + 1}]", ctx.BODY[1], True), ("[In practice]", CAP, False, "tx2")])]))
    ctx.add(slide, "".join(out))


def columns(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    out = []
    for k in range(3):
        x = M + k * 3746000
        out.append(ctx.group(i(), f"Column {k + 1}", [
            ctx.rect(i(), "Bar", (x, 1900000, 3500000, 38100), fill="accent1"),
            ctx.text(i(), f"Column text {k + 1}", (x, 2050000, 3500000, 2800000),
                     [(f"[Column {k + 1}]", ctx.BODY[1], True), ("[First line]", CAP, False, "tx2"),
                      ("[Second line]", CAP, False, "tx2")], ppr=ctx.SPACED)]))
    ctx.add(slide, "".join(out))


def panel(slide, ctx):
    i, M, CAP = ctx.ids, ctx.M, ctx.CAPTION_PT
    out = []
    for k in range(2):
        x = M + k * 3600000
        out.append(ctx.group(i(), f"Column {k + 1}", [
            ctx.rect(i(), f"Badge {k + 1}", (x, 1900000, 400000, 400000), fill="accent1", geom="ellipse",
                     paras=[(str(k + 1), CAP, True, "bg1")], algn="ctr", anchor="ctr"),
            ctx.text(i(), f"Column text {k + 1}", (x, 2450000, 3300000, 3000000),
                     [("[Starting point]" if k == 0 else "[Insight]", ctx.BODY[1], True)]
                     + [(f"[{w} line]", CAP, False, "tx2") for w in ("First", "Second", "Third")],
                     ppr=ctx.SPACED)]))
    ctx.add(slide, "".join(out))


def chart(slide, ctx):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.enum.dml import MSO_THEME_COLOR
    from pptx.util import Pt
    ctx.add(slide, ctx.text(ctx.ids(), "Chart note", (ctx.M, 5300000, 7000000, 450000),
                            [("[What the chart shows]", ctx.BODY[1])]))
    data = CategoryChartData()
    data.categories = ["One", "Two", "Three"]
    data.add_series("Series", (3, 5, 4))
    frame = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, ctx.M, 1800000, 7000000, 3400000, data)
    ch = frame.chart
    ch.has_legend = False
    ch.font.size = Pt(ctx.CAPTION_PT / 100)
    ch.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
    ch.value_axis.major_gridlines.format.line.color.theme_color = MSO_THEME_COLOR.BACKGROUND_2
    from .charts import _explicit, _transparent
    _transparent(ch)
    _explicit(ch)


def compositions(ctx):
    return [
        dict(name="cards", title="Three numbered cards", tags=["numbered-3"], layout="Title Only", kind="basic",
             variant=1, draw=cards),
        dict(name="stations", title="A path of four stations", tags=["process", "process-up-to-5", "timeline"],
             layout="Title Only", kind="basic", variant=2, draw=stations),
        dict(name="rules", title="Four numbered rules", tags=["numbered-4"], layout="Title Only", kind="basic",
             variant=3, draw=rules),
        dict(name="columns", title="Three columns under bars", tags=["content"], layout="Title Only", kind="basic",
             variant=4, draw=columns),
        dict(name="panel", title="Two columns beside a recommendation panel", tags=["content"],
             layout="Content Right Panel", kind="basic", variant=5, draw=panel,
             placeholders={20: "Recommendation: [what to do next]"}),
        dict(name="chart", title="A column chart with a note", tags=["chart"], layout="Title Only", kind="basic",
             variant=6, draw=chart),
    ]
