"""The personal kit's process and timeline compositions (packages/personal/compositions/process.py and
timeline.py): every one builds into a deck in both flavors and passes `deck check`, and every drawing keeps
the kit's rules: inside the margins and below the title rule, at most seven text elements, scheme colors only,
sizes from the type scale."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
import yaml
from lxml import etree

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
KINDS = ("process", "timeline")
SCALE = {1400, 1600, 1800, 2000}
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("flow")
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
    data = json.loads(pkg.file("library_index").read_text(encoding="utf-8"))
    return [e for e in data["slides"] if e["name"].split("-")[0] in KINDS]


@flavors
def test_the_kinds_hold_the_counts_and_tags_of_the_plan(pkg):
    names = {e["name"]: e for e in mine(pkg)}
    for n in (3, 4, 5, 6):
        for v in ("chevrons", "line", "cards"):
            assert names[f"process-{v}-{n}"]["tags"] == ["process", "process-up-to-5" if n <= 5 else "process-6-plus"]
    assert names["process-snake-7"]["tags"] == ["process", "process-6-plus"]
    for n in (3, 4, 5, 6):
        assert f"timeline-horizontal-{n}" in names
    for n in (4, 5, 6):
        assert f"timeline-alternating-{n}" in names
    for n in (3, 4, 5):
        assert f"timeline-vertical-{n}" in names and f"timeline-bars-{n}" in names
    assert all(e["tags"][0] in KINDS for e in names.values())
    assert sum(e["name"].startswith("process") for e in names.values()) == 13


def fill(ref):
    """The elements that fill every field of a kit composition, a detail where the field has one."""
    out = []
    for f in deck.kit_fields(ref):
        el = {"text": f"Step {f['n']}", "slot": f["n"]}
        if f["detail"] is not None:
            el["detail"] = "Agree the scope"
        out.append(el)
    return out


@pytest.mark.parametrize("flavor", FLAVORS)
def test_a_deck_with_every_composition_builds_and_checks(built, plain, flavor, tmp_path, capsys):
    package = load(built / flavor)
    deck.use(package)
    entries = mine(package)
    assert len(entries) >= 20
    slides = [{"type": "title-only", "layout": e["layout"], "claim": "A flow of steps", "library": f"{e['kit']}#{e['slide']}",
               "elements": fill(f"{e['kit']}#{e['slide']}")} for e in entries]
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump({"title": "Flows", "mode": "show", "language": "en", "slides": slides}),
                   encoding="utf-8")
    root = str(built / flavor)
    assert main(["deck", "build", "--package", root, str(src), str(out)]) == 0
    assert main(["deck", "check", "--package", root, str(out)]) == 0
    assert capsys.readouterr().out.strip().endswith("ok")
    deck.use(plain)


@flavors
def test_every_drawing_keeps_the_kit_rules(pkg):
    from pptx import Presentation
    prs = Presentation(str(pkg.root / "kits" / "personal.pptx"))
    M, CW = personal.M, personal.CW
    for e in mine(pkg):
        slide = prs.slides[e["slide"] - 1]
        tree = slide.shapes._spTree
        drawn = [el for el in tree if el.tag in (P + "sp", P + "grpSp", P + "cxnSp")
                 and el.find(f".//{P}ph") is None]
        assert drawn[-1].find(f".//{P}cNvPr").get("name") == "Note 1", e["name"]
        fields = deck.kit_fields(f"{e['kit']}#{e['slide']}")
        assert 1 <= len(fields) <= pkg.get("rules.max_elements"), e["name"]
        for el in drawn[:-1]:
            for node in el.iter(P + "sp", P + "cxnSp", P + "grpSp"):
                x, y, cx, cy = deck._box(node)
                assert M <= x and x + cx <= M + CW, (e["name"], node.find(f".//{P}cNvPr").get("name"))
                assert 1800000 <= y and y + cy <= 5750000, (e["name"], node.find(f".//{P}cNvPr").get("name"))
        text = "".join(etree.tostring(el, encoding="unicode") for el in drawn)
        assert "srgbClr" not in text and "<a:latin" not in text, e["name"]
        assert {int(s) for s in re.findall(r'sz="(\d+)"', text)} <= SCALE, e["name"]
