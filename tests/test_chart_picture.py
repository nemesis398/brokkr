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
    entries = build.build_kit(dest, "charts", [("two charts", "Title Only", build.chart),
                                               ("linked chart", "Title Only", build.chart)])
    path = dest / "kits" / "charts.pptx"
    prs = Presentation(str(path))
    slide = prs.slides[0]
    left = next(sh for sh in slide.shapes if sh.has_chart)
    left.name = "Left chart"
    shares = CategoryChartData(number_format="0.0")
    shares.categories = ["One", "Two", "Three"]
    shares.add_series("Series", (3, 5, 4))
    shares.add_series("Other", (2, 1, 3))
    left.chart.replace_data(shares)
    for ser, color in zip(left.chart.plots[0].series, (MSO_THEME_COLOR.ACCENT_1, MSO_THEME_COLOR.ACCENT_2)):
        ser.format.fill.solid()
        ser.format.fill.fore_color.theme_color = color
    pie = CategoryChartData()
    pie.categories = ["Ours", "Theirs"]
    pie.add_series("Share", (0.4, 0.6))
    slide.shapes.add_chart(XL_CHART_TYPE.PIE, 7200000, 1400000, 4000000, 3400000, pie).name = "Right chart"
    linked = next(sh for sh in prs.slides[1].shapes if sh.has_chart).chart  # its data in a workbook outside
    part, space = linked.part, linked._chartSpace
    embedded = space.xlsx_part_rId
    space.get_or_add_externalData().rId = part.relate_to("file:///C:/Reports/builds.xlsx", OLE, is_external=True)
    part.drop_rel(embedded)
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
LINKED_CHART = "charts#2"
OLE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject"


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
    three = {**DATA, "series": DATA["series"] + [{"name": "Retries", "values": [1, 0, 2, 1]}], "name": "Left chart"}
    out = build_deck(tmp_path, [chart_slide(three, TWO_CHARTS)])
    got = charts(out)
    left, right = got["Left chart"], got["Right chart"]
    assert left.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED
    assert [list(s.values) for s in left.plots[0].series] == [[12, 18, 15, 21], [3, 2, 4, 1.5], [1, 0, 2, 1]]
    looks = [ser.find(f"{C}spPr").xml for ser in left._chartSpace.iter(f"{C}ser")]
    # the kit's two series keep their colors, the added third takes the look of the kit's last one
    assert ["accent1" in x for x in looks] == [True, False, False]
    assert ["accent2" in x for x in looks] == [False, True, True]
    for ser in left._chartSpace.iter(f"{C}ser"):  # every series in the number format of the kit's first
        assert ser.find(f"{C}val/{C}numRef/{C}numCache/{C}formatCode").text == "0.0"
    assert right.chart_type == XL_CHART_TYPE.PIE
    assert [list(s.values) for s in right.plots[0].series] == [[0.4, 0.6]]
    assert deck.check_pptx(out) == []


def test_one_kit_chart_on_two_slides_gets_independent_data(tmp_path):
    other = {"categories": ["Q1", "Q2"], "series": [{"name": "Tickets", "values": [7, 9]}]}
    out = build_deck(tmp_path, [chart_slide(DATA), {"type": "content", "claim": "Between", "elements": ["Text"]},
                                chart_slide(other)])
    prs = Presentation(str(out))
    first, second = ([sh.chart for sh in prs.slides[n].shapes if getattr(sh, "has_chart", False)][0] for n in (0, 2))
    assert first.part.partname != second.part.partname
    assert first.part.chart_workbook.xlsx_part.partname != second.part.chart_workbook.xlsx_part.partname
    assert [(s.name, list(s.values)) for s in first.plots[0].series] == [
        ("Builds", [12, 18, 15, 21]), ("Failures", [3, 2, 4, 1.5])]
    assert [(s.name, list(s.values)) for s in second.plots[0].series] == [("Tickets", [7, 9])]
    assert workbook_rows(first)[0][1:] == ["Builds", "Failures"]
    assert workbook_rows(second) == [[None, "Tickets"], ["Q1", 7], ["Q2", 9]]


def test_a_chart_linked_to_an_outside_workbook_is_refused_in_one_line(tmp_path, extra):
    slides = [{"type": "content", "claim": "Before the chart", "elements": ["Text"]}, chart_slide(DATA, LINKED_CHART)]
    with pytest.raises(deck.DeckError, match=r"^slide 2: chart .*outside workbook") as e:
        build_deck(tmp_path, slides)
    assert "\n" not in str(e.value)


@pytest.mark.parametrize("chart, match", [
    ({"categories": ["A"], "series": [{"name": "S", "values": [1]}], "kind": "bar"}, r"unknown key \['kind'\]"),
    ({"categories": [], "series": [{"name": "S", "values": []}]}, "categories"),
    ({"categories": ["A", 2], "series": [{"name": "S", "values": [1, 2]}]}, "categories"),
    ({"categories": [2024, 2025], "series": [{"name": "S", "values": [1, 2]}]}, r'categories.*\["2024", "2025"\]'),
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


# --- pictures ---------------------------------------------------------------------

def image(path, size, fmt="PNG"):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (43, 108, 176)).save(path, fmt)


def picture_slide(picture, layout="Picture"):
    return {"type": "picture", "layout": layout, "claim": "The new hall from above", "picture": picture}


def placeholders(out, n=1):
    return {ph.placeholder_format.idx: ph for ph in Presentation(str(out)).slides[n - 1].placeholders}


def visible_aspect(pic, size):
    w, h = size
    return (w * (1 - pic.crop_left - pic.crop_right)) / (h * (1 - pic.crop_top - pic.crop_bottom))


@pytest.mark.parametrize("name, size, fmt", [("wide.png", (400, 100), "PNG"), ("tall.jpg", (100, 300), "JPEG")])
def test_a_picture_fills_its_placeholder_cropped_not_distorted(tmp_path, extra, name, size, fmt):
    from pptx.shapes.placeholder import PlaceholderPicture
    image(tmp_path / "pictures" / name, size, fmt)  # relative to deck.yaml, not to the working directory
    out = build_deck(tmp_path, [picture_slide(f"pictures/{name}")])
    pic = placeholders(out)[21]
    assert isinstance(pic, PlaceholderPicture) and pic.image.size == size
    assert (pic.width, pic.height) == PICTURE_BOX[2:]
    assert visible_aspect(pic, size) == pytest.approx(PICTURE_BOX[2] / PICTURE_BOX[3], rel=1e-3)
    assert deck.check_pptx(out) == []


def test_an_svg_is_rendered_for_its_placeholder_and_cropped(tmp_path, extra):
    (tmp_path / "plan.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100" viewBox="0 0 300 100">'
        '<rect width="300" height="100" fill="#2B6CB0"/><circle cx="150" cy="50" r="40" fill="#FFFFFF"/></svg>')
    out = build_deck(tmp_path, [picture_slide("plan.svg")])
    pic = placeholders(out)[21]
    assert pic.image.content_type == "image/png"
    w, h = pic.image.size
    assert w / h == pytest.approx(3, rel=1e-2)
    assert h >= PICTURE_BOX[3] / 914400 * 150  # rendered for the placeholder, not at its own 100 px
    assert visible_aspect(pic, (w, h)) == pytest.approx(2, rel=1e-2)
    assert deck.check_pptx(out) == []


def test_slot_picks_one_of_two_picture_placeholders(tmp_path, extra):
    image(tmp_path / "hall.png", (200, 160))
    phs = placeholders(build_deck(tmp_path, [picture_slide({"path": "hall.png", "slot": 2}, "Two Pictures")]))
    assert 22 in phs and 21 not in phs  # the empty one is dropped like any unused placeholder
    assert phs[22].image.size == (200, 160)


@pytest.mark.parametrize("width, height", [(10, 1000), (1000, 20)])  # 1:100 and 50:1
def test_an_svg_of_extreme_aspect_ratio_is_capped_and_cropped(tmp_path, extra, width, height):
    (tmp_path / "strip.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" fill="#2B6CB0"/></svg>')
    out = build_deck(tmp_path, [picture_slide("strip.svg")])
    pic = placeholders(out)[21]
    w, h = pic.image.size
    assert max(w, h) <= deck.SVG_LONG_SIDE
    assert visible_aspect(pic, (w, h)) == pytest.approx(2, rel=1e-2)
    assert deck.check_pptx(out) == []


@pytest.mark.parametrize("picture, layout, match", [
    ("missing.png", "Picture", r"picture 'missing\.png' not found"),
    ("broken.png", "Picture", r"picture 'broken\.png'.*cannot open"),
    ("broken.svg", "Picture", r"picture 'broken\.svg'.*SVG"),
    ("anim.gif", "Picture", r"PNG, JPEG or SVG"),
    ("fake.png", "Picture", r"GIF.*PNG, JPEG or SVG"),
    ("ok.png", "Content", r"no picture placeholder"),
    ("ok.png", "Two Pictures", r"2 picture placeholders.*slot"),
    ({"path": "ok.png", "slot": 3}, "Two Pictures", r"slot 3.*2 picture placeholders"),
    ({"path": "ok.png", "slot": 0}, "Two Pictures", r"slot is 1 or more"),
    ({"path": "ok.png", "width": 3}, "Picture", r"picture: unknown key \['width'\]"),
    (3, "Picture", r"path"),
])
def test_a_picture_that_cannot_be_placed_is_refused_in_one_line(tmp_path, extra, picture, layout, match):
    image(tmp_path / "ok.png", (200, 100))
    image(tmp_path / "anim.gif", (10, 10), "GIF")
    image(tmp_path / "fake.png", (10, 10), "GIF")
    (tmp_path / "broken.png").write_bytes(b"not a picture at all")
    (tmp_path / "broken.svg").write_text("<svg")
    slides = [{"type": "content", "claim": "Before the picture", "elements": ["Text"]}, picture_slide(picture, layout)]
    with pytest.raises(deck.DeckError, match=rf"^slide 2: .*{match}") as e:
        build_deck(tmp_path, slides)
    assert "\n" not in str(e.value)
