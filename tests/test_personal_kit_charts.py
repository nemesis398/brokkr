"""The personal kit's chart compositions: each is one real python-pptx chart with its workbook, in the flavor's
accents, and a deck that uses every one of them in both flavors builds and checks."""
import importlib.util
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

from brokkr import deck
from brokkr.__main__ import main
from brokkr.package import load

pytest.importorskip("pptx")

ROOT = Path(__file__).resolve().parent.parent / "packages" / "personal"
spec = importlib.util.spec_from_file_location("personal_build", ROOT / "build.py")
personal = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(personal)
FONTS = ROOT / "mocha" / "fonts"
FLAVORS = ("mocha", "latte")
NAMES = ["chart-bar", "chart-column", "chart-line", "chart-donut", "chart-stacked-bar", "chart-stacked-column"]
TYPES = {"chart-bar": "BAR_CLUSTERED", "chart-column": "COLUMN_CLUSTERED", "chart-line": "LINE_MARKERS",
         "chart-donut": "DOUGHNUT", "chart-stacked-bar": "BAR_STACKED", "chart-stacked-column": "COLUMN_STACKED"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("kit")
    personal.build(out, FONTS)
    return out


def entries(root, flavor):
    data = json.loads((root / flavor / "library" / "index.json").read_text(encoding="utf-8"))
    return {e["name"]: e for e in data["slides"]}


def kit_charts(root, flavor):
    from pptx import Presentation
    prs = Presentation(str(root / flavor / "kits" / "personal.pptx"))
    found = entries(root, flavor)
    return {n: prs.slides[found[n]["slide"] - 1] for n in NAMES}


@pytest.mark.parametrize("flavor", FLAVORS)
def test_the_charts_are_in_the_index_as_chart_entries_in_order(built, flavor):
    found = entries(built, flavor)
    assert all(found[n]["tags"] == ["chart"] and found[n]["layout"] == "Title Only" for n in NAMES)
    slides = [found[n]["slide"] for n in NAMES]
    assert slides == sorted(slides) and slides == list(range(slides[0], slides[0] + len(NAMES)))


@pytest.mark.parametrize("flavor", FLAVORS)
def test_each_composition_is_one_real_chart_with_a_workbook_and_scheme_colors_only(built, flavor):
    for name, slide in kit_charts(built, flavor).items():
        charts = [s for s in slide.shapes if s.has_chart]
        assert len(charts) == 1, name
        chart = charts[0].chart
        assert chart.chart_type.name == TYPES[name], name
        assert chart.part.chart_workbook.xlsx_part is not None, name
        xml = chart._chartSpace.xml
        assert "srgbClr" not in xml and "schemeClr" in xml, name
        assert "accent1" in xml, name
        assert not re.search(r"<c:(delete|varyColors|legendPos)/>", xml), name  # LibreOffice wants the value written
        ids = [int(i) for i in re.findall(r'<p:cNvPr id="(\d+)"', slide._element.xml)]
        assert len(ids) == len(set(ids)), name  # python-pptx's frame id does not collide with the drawn shapes
        box = charts[0]
        assert box.left >= personal.M and box.left + box.width <= personal.M + personal.CW, name
        assert 1800000 <= box.top and box.top + box.height <= 5750000, name


@pytest.mark.parametrize("flavor", FLAVORS)
def test_the_kits_charts_use_the_flavors_own_accents(built, flavor):
    from pptx import Presentation
    palette = json.loads((built / flavor / "tokens.json").read_text(encoding="utf-8"))["theme"]["colors"]
    prs = Presentation(str(built / flavor / "kits" / "personal.pptx"))
    theme = [p for p in prs.slide_masters[0].part.package.iter_parts() if p.partname.endswith("theme1.xml")][0]
    for slot in ("accent1", "accent2", "accent3"):
        assert re.search(rf'<a:{slot}><a:srgbClr val="{palette[slot][1:].upper()}"', theme.blob.decode()), slot


def test_the_kit_build_is_byte_identical_with_the_charts(tmp_path):
    personal.build(tmp_path / "a", FONTS)
    personal.build(tmp_path / "b", FONTS)
    for flavor in FLAVORS:
        a = (tmp_path / "a" / flavor / "kits" / "personal.pptx").read_bytes()
        assert a == (tmp_path / "b" / flavor / "kits" / "personal.pptx").read_bytes()
        with zipfile.ZipFile(tmp_path / "a" / flavor / "kits" / "personal.pptx") as z:
            assert len([n for n in z.namelist() if n.endswith(".xlsx")]) >= len(NAMES)


@pytest.mark.parametrize("flavor", FLAVORS)
def test_a_deck_with_every_chart_builds_checks_and_its_charts_take_new_data(built, flavor, tmp_path, capsys):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    found = entries(built, flavor)
    slides = [{"type": "title-only", "library": f"personal#{found[n]['slide']}", "claim": f"The {n} shows a result",
               "elements": [f"What the {n} shows"]} for n in NAMES]
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump({"title": "Charts", "mode": "show", "language": "en", "slides": slides}),
                   encoding="utf-8")
    root = str(built / flavor)
    assert main(["deck", "build", "--package", root, str(src), str(out)]) == 0
    assert main(["deck", "check", "--package", root, str(out)]) == 0
    assert capsys.readouterr().out.strip().endswith("ok")
    prs = Presentation(str(out))
    assert len(prs.slides) == len(NAMES)
    for slide, name in zip(prs.slides, NAMES):
        frames = [s for s in slide.shapes if s.has_chart]
        assert len(frames) == 1, name
        chart = frames[0].chart
        data = CategoryChartData()
        data.categories = ["Alpha", "Beta"]
        for k in range(len(list(chart.plots[0].series))):
            data.add_series(f"S{k}", (3 + k, 5 + k))
        chart.replace_data(data)  # what brokkr will do from deck.yaml
        assert list(chart.plots[0].categories) == ["Alpha", "Beta"], name
    prs.save(str(tmp_path / "again.pptx"))
    assert main(["deck", "check", "--package", root, str(tmp_path / "again.pptx")]) == 0
