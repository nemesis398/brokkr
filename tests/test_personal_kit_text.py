"""The personal kit's text compositions (packages/personal/compositions/: numbered, comparison, table and closing):
the kinds and counts it holds, each one inside the master's margins with the flavor's colors and the type scale,
and a deck that uses every one builds and checks in both flavors."""
import importlib.util
import json
import re
import sys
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
KINDS = ("numbered", "comparison", "table", "next-steps", "contact")
SCALE = {1400, 1600, 1800, 2000, 2800}  # the type scale in use: caption, body levels 3 to 1, the large number
TEXT, DETAIL = "Short title", "A short detail"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("kit")
    personal.build(out, FONTS)
    return out


@pytest.fixture
def pkg(built, plain, request):
    package = load(built / request.param)
    deck.use(package)
    yield package
    deck.use(plain)


flavors = pytest.mark.parametrize("pkg", FLAVORS, indirect=True)


def mine(pkg):
    """The index entries of this module's kinds, with their registry kind, as (entry, kind)."""
    flavor = pkg.root.name
    ctx = personal.Ctx(flavor, personal.flavor_palette(
        json.loads((ROOT / "tokens.json").read_text(encoding="utf-8")), flavor))
    kinds = {e["name"]: e["kind"] for e in personal._compositions().discover(ctx)}
    entries = json.loads(pkg.file("library_index").read_text(encoding="utf-8"))["slides"]
    return [(e, kinds[e["name"]]) for e in entries if kinds[e["name"]] in KINDS]


@flavors
def test_the_kinds_and_counts_the_plan_names_are_all_there(pkg):
    got = mine(pkg)
    names = {e["name"] for e, _ in got}
    assert {k for _, k in got} == set(KINDS)
    for n in range(2, 9):
        assert {f"numbered-{n}-cards", f"numbered-{n}-rows"} <= names
        assert (f"numbered-{n}-circles" in names) == (n <= 6)
    assert {"comparison-2-columns", "comparison-3-columns", "comparison-before-after",
            "comparison-pros-cons"} <= names
    assert {"table-3-columns", "table-3-highlight", "table-5-columns", "table-5-highlight"} <= names
    assert {f"next-steps-{n}-{v}" for n in (3, 4, 5) for v in ("checklist", "panel")} <= names
    assert {"closing-plain", "closing-band", "closing-accent", "contact-card", "contact-two"} <= names
    tags = {e["name"]: e["tags"] for e, _ in got}
    assert all(tags[f"numbered-{n}-{v}"] == [f"numbered-{n}"] for n in range(2, 9) for v in ("cards", "rows"))
    assert tags["comparison-pros-cons"] == ["comparison"] and tags["table-5-highlight"] == ["table"]
    assert tags["next-steps-4-checklist"] == ["next-steps"] and tags["contact-card"] == ["contact"]


def walk(el, out):
    """Every drawn shape element of a slide with its name and box, groups included (a placeholder has no box)."""
    for child in el:
        tag = child.tag.split("}")[-1]
        if tag not in ("sp", "grpSp", "pic", "graphicFrame", "cxnSp") or child.find(".//{*}ph") is not None:
            continue
        xf = child.find(".//{*}xfrm")
        off, ext = xf.find("{*}off"), xf.find("{*}ext")
        out.append((next(child.iter("{*}cNvPr")).get("name"),
                    tuple(int(v) for v in (off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy")))))
        if tag == "grpSp":
            walk(child, out)
    return out


@flavors
def test_each_drawing_stays_in_the_margins_with_scheme_colors_and_the_type_scale(pkg):
    from pptx import Presentation
    prs = Presentation(str(pkg.root / "kits" / "personal.pptx"))
    M, CW = personal.M, personal.CW
    for e, _ in mine(pkg):
        slide = prs.slides[e["slide"] - 1]
        xml = slide._element.xml
        assert "srgbClr" not in xml and "<a:latin" not in xml, e["name"]
        assert {int(s) for s in re.findall(r' sz="(\d+)"', xml)} <= SCALE, e["name"]
        for name, (x, y, cx, cy) in walk(slide.shapes._spTree, []):
            if name.split(" ")[0] == "Note":
                continue
            assert M <= x and x + cx <= M + CW, (e["name"], name)
            assert 1800000 <= y and y + cy <= 5750000, (e["name"], name)
        assert len(deck.kit_fields(f"personal#{e['slide']}")) <= pkg.get("rules.max_elements"), e["name"]


def sample_slide(pkg, e):
    """A deck slide that fills every field of an entry: the text, and a detail for each line past the first."""
    layout, ref = e["layout"], f"personal#{e['slide']}"
    if layout not in ("Title Only", "Content Right Panel"):  # a master layout with no drawing
        kind = next(t for t, spec in pkg.get("layouts.types").items() if spec["name"] == layout)
        return {"type": kind, "claim": "A sample claim", "elements": ["A short subtitle"]}
    kslide = deck._kit_slide(ref)
    drawn = deck._fields(deck._kit_drawing(kslide))
    elements = []
    for n, field in enumerate(deck.kit_fields(ref), 1):
        el = {"text": TEXT, "slot": n}
        if field["detail"] is not None:
            lines = len(deck._text_paras(drawn[n - 1])) - 1
            el["detail"] = [DETAIL] * lines
        elements.append(el)
    return {"type": "title-only", "layout": layout, "claim": "A sample claim", "library": ref, "elements": elements}


@pytest.mark.parametrize("flavor", FLAVORS)
def test_a_deck_with_every_composition_builds_and_checks_in_both_flavors(built, plain, flavor, tmp_path, capsys):
    package = load(built / flavor)
    deck.use(package)
    try:
        slides = [sample_slide(package, e) for e, _ in mine(package)]
    finally:
        deck.use(plain)
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump({"title": "Text kit", "mode": "show", "language": "en", "slides": slides}),
                   encoding="utf-8")
    root = str(built / flavor)
    assert main(["deck", "build", "--package", root, str(src), str(out)]) == 0
    assert main(["deck", "check", "--package", root, str(out)]) == 0
    assert capsys.readouterr().out.strip().endswith("ok")
