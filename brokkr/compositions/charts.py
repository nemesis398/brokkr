"""The chart compositions: bar, column, line, donut, stacked bar and stacked column.

Each is one real python-pptx chart with its embedded workbook (so brokkr can refill it with `replace_data`),
drawn in the master's scheme colors only: the series take accent1 to accent4, the text tx1 and tx2, the
gridlines bg2. Under the chart (beside it for the donut) sits one text field that says what the chart shows.
The sample data is invented.
"""
from lxml import etree

CATEGORIES = ["Category A", "Category B", "Category C", "Category D", "Category E"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
CHART_Y, CHART_H = 1800000, 3400000  # the chart's band; its text sits below, ending at 5750000
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _theme(color_format, name):
    from pptx.enum.dml import MSO_THEME_COLOR as T
    color_format.theme_color = getattr(T, name)


def _fill(fmt, name):
    fmt.fill.solid()
    _theme(fmt.fill.fore_color, name)


def _line(fmt, name, width=None):
    fmt.line.fill.solid()
    _theme(fmt.line.fill.fore_color, name)
    if width:
        from pptx.util import Pt
        fmt.line.width = Pt(width)


def _transparent(chart):
    """No fill and no outline on the chart's frame, so the slide's ground shows through (placed where the
    schema wants it: after c:chart, before c:txPr)."""
    space = chart._chartSpace
    for old in space.findall(f"{C}spPr"):
        space.remove(old)
    sp = etree.fromstring('<c:spPr xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                          '<a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>')
    space.find(f"{C}chart").addnext(sp)


def _explicit(chart):
    """python-pptx leaves out an attribute that has its schema default (a bare c:delete, c:varyColors,
    c:legendPos), which PowerPoint reads right and LibreOffice does not; write them out. Also no fill on the
    plot area, which would otherwise paint a light panel."""
    space = chart._chartSpace
    for tag, default in (("delete", "1"), ("varyColors", "1"), ("legendPos", "r")):
        for el in space.iter(f"{C}{tag}"):
            if el.get("val") is None:
                el.set("val", default)
    area = space.find(f"{C}chart/{C}plotArea")
    for old in area.findall(f"{C}spPr"):
        area.remove(old)
    area.append(etree.fromstring('<c:spPr xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                                 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                                 '<a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'))


def _base(ctx, chart, legend=False):
    from pptx.enum.chart import XL_LEGEND_POSITION
    from pptx.util import Pt
    chart.font.size = Pt(ctx.CAPTION_PT / 100)
    _theme(chart.font.color, "TEXT_1")
    chart.has_title = False
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(ctx.CAPTION_PT / 100)
        _theme(chart.legend.font.color, "TEXT_1")
    _transparent(chart)


def _axes(chart, value=True, grid=True):
    """Quiet axes: muted labels, a bg2 category line, bg2 gridlines (or no value axis at all)."""
    cat, val = chart.category_axis, chart.value_axis
    _theme(cat.tick_labels.font.color, "TEXT_2")
    _line(cat.format, "BACKGROUND_2", 1)
    cat.has_major_gridlines = False
    val.has_major_gridlines = grid
    if grid:
        _line(val.major_gridlines.format, "BACKGROUND_2", 0.75)
    val.format.line.fill.background()
    if value:
        _theme(val.tick_labels.font.color, "TEXT_2")
    else:
        val.visible = False


def _labels(ctx, plot, color, position=None, fmt=None, bold=False):
    from pptx.util import Pt
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.show_value = True
    dl.font.size = Pt(ctx.CAPTION_PT / 100)
    dl.font.bold = bold
    _theme(dl.font.color, color)
    if position is not None:
        dl.position = position
    if fmt:
        dl.number_format, dl.number_format_is_linked = fmt, False


def _text(ctx, box, first, second):
    return ctx.text(ctx.ids(), "Chart note", box, [(first, ctx.BODY[1], False, "tx1"), (second, ctx.CAPTION_PT, False, "tx2")],
                    ppr=ctx.SPACED)


def _frame(slide, ctx, kind, data, box):
    """The chart itself: added last, so python-pptx numbers it after the shapes ctx has drawn. The caller styles
    it and ends with _explicit(chart)."""
    return slide.shapes.add_chart(kind, *box, data).chart


def _data(series, categories=CATEGORIES):
    from pptx.chart.data import CategoryChartData
    data = CategoryChartData()
    data.categories = categories
    for name, values in series:
        data.add_series(name, values)
    return data


def _note_under(ctx, slide):
    ctx.add(slide, ctx.text(ctx.ids(), "Chart note", (ctx.M, 5250000, ctx.CW, 500000),
                            [("[What the chart shows]", ctx.BODY[1], False, "tx1")]) + ctx.note())


def _accents(chart):
    for k, series in enumerate(chart.plots[0].series, 1):
        _fill(series.format, f"ACCENT_{k}")


def bar(slide, ctx):
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
    _note_under(ctx, slide)
    ch = _frame(slide, ctx, XL_CHART_TYPE.BAR_CLUSTERED, _data([("Series", (42, 35, 28, 21, 14))]),
                (ctx.M, CHART_Y, ctx.CW, CHART_H))
    _base(ctx, ch)
    ch.category_axis.reverse_order = True  # the first category on top
    _axes(ch, value=False, grid=False)
    plot = ch.plots[0]
    plot.gap_width = 60
    plot.vary_by_categories = False
    _accents(ch)
    _labels(ctx, plot, "TEXT_1", XL_LABEL_POSITION.OUTSIDE_END)


def column(slide, ctx):
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
    _note_under(ctx, slide)
    ch = _frame(slide, ctx, XL_CHART_TYPE.COLUMN_CLUSTERED, _data([("Series", (14, 21, 28, 35, 42))]),
                (ctx.M, CHART_Y, ctx.CW, CHART_H))
    _base(ctx, ch)
    _axes(ch, value=True, grid=True)
    plot = ch.plots[0]
    plot.gap_width = 70
    plot.vary_by_categories = False
    _accents(ch)
    _labels(ctx, plot, "TEXT_1", XL_LABEL_POSITION.OUTSIDE_END)


def line(slide, ctx):
    from pptx.enum.chart import XL_CHART_TYPE, XL_MARKER_STYLE
    from pptx.util import Pt
    _note_under(ctx, slide)
    ch = _frame(slide, ctx, XL_CHART_TYPE.LINE_MARKERS, _data([
        ("Series 1", (12, 18, 17, 25, 31, 36)), ("Series 2", (9, 11, 16, 15, 22, 24)),
        ("Series 3", (5, 6, 8, 11, 12, 15))], MONTHS), (ctx.M, CHART_Y, ctx.CW, CHART_H))
    _base(ctx, ch, legend=True)
    _axes(ch, value=True, grid=True)
    for series, name in zip(ch.plots[0].series, ("ACCENT_1", "ACCENT_2", "ACCENT_3")):
        series.smooth = False
        _line(series.format, name, 2.5)
        series.marker.style = XL_MARKER_STYLE.CIRCLE
        series.marker.size = 8
        _fill(series.marker.format, name)
        _line(series.marker.format, name)


def donut(slide, ctx):
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Pt
    ctx.add(slide, _text(ctx, (6900000, 2400000, ctx.M + ctx.CW - 6900000, 2000000), "[What it shows]",
                         "[The share that matters]") + ctx.note())
    ch = _frame(slide, ctx, XL_CHART_TYPE.DOUGHNUT, _data([("Share", (45, 25, 20, 10))], CATEGORIES[:4]),
                (ctx.M, CHART_Y, 6000000, CHART_H))
    _base(ctx, ch, legend=True)
    ch.legend.position = XL_LEGEND_POSITION.RIGHT
    plot = ch.plots[0]
    plot.vary_by_categories = True
    series = plot.series[0]
    for k in range(4):
        pt = series.points[k]
        _fill(pt.format, f"ACCENT_{k + 1}")
        _line(pt.format, "BACKGROUND_1", 2)
    _labels(ctx, plot, "BACKGROUND_1", fmt='0"%"', bold=True)
    hole = ch._chartSpace.find(f".//{C}holeSize")
    if hole is not None:
        hole.set("val", "58")


def _stacked(kind):
    def draw(slide, ctx):
        from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
        chart_type = {"bar": XL_CHART_TYPE.BAR_STACKED, "column": XL_CHART_TYPE.COLUMN_STACKED}[kind]
        _note_under(ctx, slide)
        ch = _frame(slide, ctx, chart_type, _data([
            ("Series 1", (20, 24, 28, 31)), ("Series 2", (14, 15, 19, 22)), ("Series 3", (8, 10, 11, 14))],
            ["Q1", "Q2", "Q3", "Q4"]), (ctx.M, CHART_Y, ctx.CW, CHART_H))
        _base(ctx, ch, legend=True)
        if kind == "bar":
            ch.category_axis.reverse_order = True
        _axes(ch, value=False, grid=False)
        plot = ch.plots[0]
        plot.gap_width = 55
        plot.overlap = 100
        _accents(ch)
        _labels(ctx, plot, "BACKGROUND_1", XL_LABEL_POSITION.CENTER, bold=True)
    return draw


def _done(draw):
    """A draw function that ends by writing every chart on the slide out explicitly."""
    def run(slide, ctx):
        draw(slide, ctx)
        for shape in slide.shapes:
            if shape.has_chart:
                _explicit(shape.chart)
    return run


def compositions(ctx):
    return [
        dict(name="chart-bar", title="A bar chart, one series, with value labels", tags=["chart"], layout="Title Only",
             kind="chart", variant=1, heading="A bar chart", draw=_done(bar)),
        dict(name="chart-column", title="A column chart, one series, with gridlines", tags=["chart"],
             layout="Title Only", kind="chart", variant=2, heading="A column chart", draw=_done(column)),
        dict(name="chart-line", title="A line chart, three series, with a legend", tags=["chart"],
             layout="Title Only", kind="chart", variant=3, heading="A line chart", draw=_done(line)),
        dict(name="chart-donut", title="A donut chart with its legend and a note beside it", tags=["chart"],
             layout="Title Only", kind="chart", variant=4, heading="A donut chart", draw=_done(donut)),
        dict(name="chart-stacked-bar", title="A stacked bar chart, three series", tags=["chart"],
             layout="Title Only", kind="chart", variant=5, heading="A stacked bar chart",
             draw=_done(_stacked("bar"))),
        dict(name="chart-stacked-column", title="A stacked column chart, three series", tags=["chart"],
             layout="Title Only", kind="chart", variant=6, heading="A stacked column chart",
             draw=_done(_stacked("column"))),
    ]
