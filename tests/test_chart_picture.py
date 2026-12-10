"""Charts and pictures from deck.yaml: a copied kit chart takes the deck's data, a picture
placeholder takes the deck's picture. Every name and number here is invented."""
import io
import json

import pytest
import yaml

import build  # the plain fixture's builder, on the path through conftest
from brokkr import deck
from brokkr.package import load

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402
from pptx.chart.data import CategoryChartData  # noqa: E402
from pptx.enum.chart import XL_CHART_TYPE  # noqa: E402
from pptx.enum.dml import MSO_THEME_COLOR  # noqa: E402
from pptx.oxml import parse_xml  # noqa: E402

CHART = "basics#12"  # one clustered column chart with its workbook, and a note field
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
DATA = {"categories": ["Jan", "Feb", "Mar", "Apr"],
        "series": [{"name": "Builds", "values": [12, 18, 15, 21]},
                   {"name": "Failures", "values": [3, 2, 4, 1.5]}]}


def write(tmp_path, slides):
    p = tmp_path / "deck.yaml"
    p.write_text(yaml.safe_dump({"title": "Chart deck", "mode": "show", "language": "en", "slides": slides},
                                allow_unicode=True), encoding="utf-8")
    return p


def build_deck(tmp_path, slides):
    out = tmp_path / "out.pptx"
    deck.build_pptx(write(tmp_path, slides), out)
    return out


def chart_slide(chart, library=CHART):
    return {"type": "title-only", "claim": "Builds grew in spring", "library": library,
            "elements": ["Builds per week"], "chart": chart}


def charts(pptx_path, n=1):
    return {sh.name: sh.chart for sh in Presentation(str(pptx_path)).slides[n - 1].shapes
            if getattr(sh, "has_chart", False)}


def workbook_rows(chart):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob))
    return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]


# --- a package with more: a kit slide with two charts, layouts with picture placeholders ---

PICTURE_BOX = (600000, 1400000, 6000000, 3000000)  # 2:1


@pytest.fixture(scope="module")
def extra_dir(tmp_path_factory):
    dest = build.build(tmp_path_factory.mktemp("extra"))
    entries = build.build_kit(dest, "charts", [("two charts", "Title Only", build.chart)])
    path = dest / "kits" / "charts.pptx"
    prs = Presentation(str(path))
    slide = prs.slides[0]
    left = next(sh for sh in slide.shapes if sh.has_chart)
    left.name = "Left chart"
    shares = CategoryChartData(number_format="0.0")
    shares.categories = ["One", "Two", "Three"]
    shares.add_series("Series", (3, 5, 4))
    left.chart.replace_data(shares)
    fill = left.chart.plots[0].series[0].format.fill
    fill.solid()
    fill.fore_color.theme_color = MSO_THEME_COLOR.ACCENT_1
    pie = CategoryChartData()
    pie.categories = ["Ours", "Theirs"]
    pie.add_series("Share", (0.4, 0.6))
    slide.shapes.add_chart(XL_CHART_TYPE.PIE, 7200000, 1400000, 4000000, 3400000, pie).name = "Right chart"
    prs.save(str(path))
    index = dest / "library" / "index.json"
    data = json.loads(index.read_text(encoding="utf-8"))
    data["slides"] += entries
    index.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    prs = Presentation(str(dest / "master.pptx"))
    layouts = {l.name: l for l in prs.slide_masters[0].slide_layouts}
    one = build._title() + build.ph(4, "Picture", "pic", 21, PICTURE_BOX)
    two = (build._title() + build.ph(4, "Picture A", "pic", 21, (600000, 1400000, 5000000, 4000000))
           + build.ph(5, "Picture B", "pic", 22, (6400000, 1400000, 5000000, 4000000)))
    layouts["Blank"].part._element = parse_xml(build._layout_xml("Picture", one).encode())
    layouts["Content Left Panel"].part._element = parse_xml(build._layout_xml("Two Pictures", two).encode())
    prs.save(str(dest / "master.pptx"))
    build.write_tokens(dest)
    return dest


@pytest.fixture
def extra(extra_dir, plain):
    deck.use(load(extra_dir))
    yield extra_dir
    deck.use(plain)


TWO_CHARTS = "charts#1"


# --- charts -----------------------------------------------------------------------

def test_a_kit_charts_data_is_replaced_in_the_xml_and_the_workbook(tmp_path):
    out = build_deck(tmp_path, [chart_slide(DATA)])
    (chart,) = charts(out).values()
    assert chart.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED
    plot = chart.plots[0]
    assert list(plot.categories) == DATA["categories"]
    assert [(s.name, list(s.values)) for s in plot.series] == [
        ("Builds", [12, 18, 15, 21]), ("Failures", [3, 2, 4, 1.5])]
    rows = workbook_rows(chart)
    assert rows[0][1:] == ["Builds", "Failures"]
    assert [r[0] for r in rows[1:]] == DATA["categories"]
    assert [r[1:] for r in rows[1:]] == [[12, 3], [18, 2], [15, 4], [21, 1.5]]
    assert deck.check_pptx(out) == []


def test_a_slide_without_chart_keeps_the_kits_data(tmp_path):
    slide = chart_slide(DATA)
    del slide["chart"]
    (chart,) = charts(build_deck(tmp_path, [slide])).values()
    assert [list(s.values) for s in chart.plots[0].series] == [[3, 5, 4]]


def test_the_named_chart_is_replaced_and_keeps_its_type_colors_and_number_format(tmp_path, extra):
    out = build_deck(tmp_path, [chart_slide({**DATA, "name": "Left chart"}, TWO_CHARTS)])
    got = charts(out)
    left, right = got["Left chart"], got["Right chart"]
    assert left.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED
    assert [list(s.values) for s in left.plots[0].series] == [[12, 18, 15, 21], [3, 2, 4, 1.5]]
    for ser in left._chartSpace.iter(f"{C}ser"):  # the added series takes the first one's look
        assert ser.find(f"{C}spPr") is not None and "accent1" in ser.find(f"{C}spPr").xml
        assert ser.find(f"{C}val/{C}numRef/{C}numCache/{C}formatCode").text == "0.0"
    assert right.chart_type == XL_CHART_TYPE.PIE
    assert [list(s.values) for s in right.plots[0].series] == [[0.4, 0.6]]
    assert deck.check_pptx(out) == []


@pytest.mark.parametrize("chart, match", [
    ({"categories": ["A"], "series": [{"name": "S", "values": [1]}], "kind": "bar"}, r"unknown key \['kind'\]"),
    ({"categories": [], "series": [{"name": "S", "values": []}]}, "categories"),
    ({"categories": ["A", 2], "series": [{"name": "S", "values": [1, 2]}]}, "categories"),
    ({"categories": ["A", "B"]}, "series"),
    ({"categories": ["A", "B"], "series": [{"name": "S", "values": [1]}]}, "2 categories"),
    ({"categories": ["A", "B"], "series": [{"name": "S", "values": [1, "2"]}]}, "number"),
    ({"categories": ["A", "B"], "series": [{"name": "S", "values": [1, True]}]}, "number"),
    ({"categories": ["A", "B"], "series": [{"values": [1, 2]}]}, "name"),
    ({"categories": ["A", "B"], "series": [{"name": "S", "values": [1, 2], "color": "red"}]}, "unknown key"),
    ({"categories": ["A", "B"], "series": [{"name": "S", "values": [1, 2]}], "name": 3}, "name"),
    ("A, B", "mapping"),
])
def test_a_malformed_chart_is_refused(tmp_path, chart, match):
    with pytest.raises(deck.DeckError, match=rf"^slide 1: chart.*{match}"):
        build_deck(tmp_path, [chart_slide(chart)])


def test_a_slide_with_no_chart_is_refused_by_number(tmp_path):
    slides = [{"type": "content", "claim": "No chart here", "elements": ["Plain text"]},
              {"type": "content", "claim": "Nor here", "elements": ["More text"], "chart": DATA}]
    with pytest.raises(deck.DeckError, match=r"^slide 2: .*no chart"):
        build_deck(tmp_path, slides)


def test_two_charts_without_a_name_are_refused(tmp_path, extra):
    with pytest.raises(deck.DeckError, match=r"^slide 1: .*2 charts.*'Left chart', 'Right chart'.*chart\.name"):
        build_deck(tmp_path, [chart_slide(DATA, TWO_CHARTS)])


def test_a_name_that_names_no_chart_is_refused(tmp_path, extra):
    with pytest.raises(deck.DeckError, match=r"^slide 1: .*'Middle chart'.*'Left chart', 'Right chart'"):
        build_deck(tmp_path, [chart_slide({**DATA, "name": "Middle chart"}, TWO_CHARTS)])
