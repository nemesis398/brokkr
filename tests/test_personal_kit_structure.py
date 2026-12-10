"""The personal kit's hierarchy, architecture and flow compositions (packages/personal/compositions/): every one
builds into a deck in both flavors and checks, keeps to the master's margins and the type scale, and leaves
a deck that fills fewer fields without a stray line."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

from brokkr import deck
from brokkr.package import load

pytest.importorskip("pptx")

ROOT = Path(__file__).resolve().parent.parent / "packages" / "personal"
spec = importlib.util.spec_from_file_location("personal_build", ROOT / "build.py")
personal = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(personal)
FLAVORS = ("mocha", "latte")
KINDS = {"hierarchy", "architecture", "flow"}  # the tags of the kinds this file covers
SIZES = {1400, 1600, 1800, 2000}  # the type scale below the title: caption, body levels 3 and 2, body level 1
SCHEME = {"bg1", "tx1", "bg2", "tx2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6"}
X0, X1, Y0, Y1 = 600000, 600000 + 10992000, 1800000, 5750000


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("kit")
    personal.build(out, ROOT / "mocha" / "fonts")
    return out


@pytest.fixture
def pkg(built, plain, request):
    package = load(built / request.param)
    deck.use(package)
    yield package
    deck.use(plain)


flavors = pytest.mark.parametrize("pkg", FLAVORS, indirect=True)


def mine(pkg):
    """(slide number, entry) of every composition of the three kinds."""
    data = json.loads(pkg.file("library_index").read_text(encoding="utf-8"))["slides"]
    return [(n, e) for n, e in enumerate(data, 1) if KINDS & set(e["tags"])]


def deck_of(pkg, tmp_path, name, keep=None):
    """Build a deck with one slide per composition, each filling `keep(n)` of its fields (all by default)."""
    slides = []
    for n, e in mine(pkg):
        ref = f"personal#{n}"
        fields = len(deck.kit_fields(ref))
        count = fields if keep is None else keep(fields)
        slides.append({"type": "title-only", "layout": e["layout"], "claim": f"The {e['name']} drawing", "library": ref,
                       "elements": [{"text": f"Text {k}", "slot": k} for k in range(1, count + 1)]})
    src, out = tmp_path / f"{name}.yaml", tmp_path / f"{name}.pptx"
    src.write_text(yaml.safe_dump({"title": "Kit", "mode": "show", "language": "en", "slides": slides}),
                   encoding="utf-8")
    deck.build_pptx(src, out)
    return out, slides


# What each kind holds: its tag and the names of its compositions.
WANT = {
    "hierarchy": ["hierarchy-tree-3", "hierarchy-org-chart", "hierarchy-tree-4", "hierarchy-tree-levels",
                  "hierarchy-pyramid"],
    "architecture": ["architecture-layers-3", "architecture-layers-4", "architecture-hub-4", "architecture-layers-5",
                     "architecture-hub-6"],
    "flow": ["flow-boxes-3", "flow-boxes-4", "flow-branch", "flow-loop-4", "flow-loop-6"],
}


@flavors
def test_each_kind_holds_its_variants_in_order(pkg):
    found = {k: [e["name"] for _, e in mine(pkg) if k in e["tags"]] for k in WANT}
    assert found == WANT
    names = [e["name"] for _, e in mine(pkg)]
    assert len(names) == len(set(names))


@flavors
def test_every_composition_builds_into_a_deck_and_checks(pkg, tmp_path):
    out, _ = deck_of(pkg, tmp_path, "all")
    assert deck.check_pptx(out) == []


@flavors
def test_a_deck_that_fills_fewer_fields_still_checks_and_drops_the_rest(pkg, tmp_path):
    from pptx import Presentation
    for name, keep in (("one-less", lambda n: n - 1), ("two", lambda n: 2)):
        out, slides = deck_of(pkg, tmp_path, name, keep)
        assert deck.check_pptx(out) == [], name
        for slide, s in zip(Presentation(str(out)).slides, slides):  # the unfilled boxes are gone with their wires
            texts = [el for el in slide.shapes._spTree.iter(f"{deck.P}sp") if deck._text(el).strip()
                     and el.find(f".//{deck.P}ph") is None]
            assert len(texts) == len(s["elements"]), (name, s["claim"])


@flavors
def test_the_drawings_keep_to_the_margins_the_colors_and_the_type_scale(pkg):
    from pptx import Presentation
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    prs = Presentation(str(pkg.root / "kits" / "personal.pptx"))
    for n, e in mine(pkg):
        tree = prs.slides[n - 1].shapes._spTree
        top = [el for el in tree if el.tag in (f"{P}sp", f"{P}grpSp", f"{P}cxnSp") and el.find(f".//{P}ph") is None
               and not deck._cnvpr(el).get("name", "").startswith(("Note", "Sticker", "Link"))]
        assert top, e["name"]
        fields = [sp for el in top for sp in el.iter(f"{P}sp") if deck._is_field(sp)]
        assert 1 <= len(fields) <= 7, e["name"]
        for el in top:
            for sh in el.iter(f"{P}sp", f"{P}cxnSp", f"{P}grpSp"):
                x, y, cx, cy = deck._box(sh)
                assert X0 <= x and x + cx <= X1 and Y0 <= y and y + cy <= Y1, (e["name"], deck._cnvpr(sh).get("name"))
            assert not list(el.iter(f"{A}srgbClr")) and not list(el.iter(f"{A}latin")), e["name"]
            assert {c.get("val") for c in el.iter(f"{A}schemeClr")} <= SCHEME, e["name"]
            assert {int(r.get("sz")) for r in el.iter(f"{A}rPr", f"{A}endParaRPr")} <= SIZES, e["name"]
