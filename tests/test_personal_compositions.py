"""The personal kit's registry (brokkr/compositions/): discovery, order, names, tags, layouts and the
index it writes; and a deck that uses a new layout of each kind builds and checks in both flavors."""
import importlib.util
import json
import shutil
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

# Typed out here, apart from compositions.TAGS: the allowed tags, the full list of the plan.
ALLOWED = {f"numbered-{n}" for n in range(2, 9)} | {
    "comparison", "table", "next-steps", "contact", "process", "process-up-to-5", "process-6-plus", "timeline",
    "hierarchy", "architecture", "flow", "chart", "image-layout", "title", "chapter", "quote", "content"}
KIND_ORDER = ["basic", "title", "chapter", "quote", "numbered", "comparison", "table", "next-steps", "contact",
              "process", "timeline", "hierarchy", "architecture", "flow", "chart", "image-layout"]
ENTRY_KEYS = {"kit", "slide", "title", "layout", "kind", "tags", "render", "hidden", "name"}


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


def index(pkg):
    return json.loads(pkg.file("library_index").read_text(encoding="utf-8"))


@pytest.mark.parametrize("flavor", FLAVORS)
def test_the_registry_finds_every_module_and_orders_the_kit(flavor):
    ctx = personal.Ctx(flavor, personal.flavor_palette(
        json.loads((ROOT / "tokens.json").read_text(encoding="utf-8")), flavor))
    entries = personal._compositions().discover(ctx)
    assert [e["name"] for e in entries][:6] == ["cards", "stations", "rules", "columns", "panel", "chart"]
    key = [(KIND_ORDER.index(e["kind"]), e.get("count", 0), e.get("variant", 0), e["name"]) for e in entries]
    assert key == sorted(key)


@flavors
def test_names_are_unique_and_every_tag_is_allowed(pkg):
    entries = index(pkg)["slides"]
    names = [e["name"] for e in entries]
    assert len(names) == len(set(names))
    for e in entries:
        assert e["tags"] and set(e["tags"]) <= ALLOWED, e["name"]


@flavors
def test_every_index_entry_has_the_library_shape_and_the_render_path(pkg):
    data = index(pkg)
    assert data["renders_dir"] == "renders" and data["count"] == len(data["slides"])
    for n, e in enumerate(data["slides"], 1):
        assert set(e) == ENTRY_KEYS, e["name"]
        assert (e["kit"], e["slide"], e["kind"], e["hidden"]) == ("personal", n, "kit", False)
        assert e["render"] == f"personal/slide-{n:03d}.png"


@flavors
def test_every_layout_a_composition_names_is_on_the_master(pkg):
    names = {l["name"] for l in pkg.tokens["layouts"]}
    assert {e["layout"] for e in index(pkg)["slides"]} <= names


@flavors
def test_the_kit_holds_one_slide_per_entry_on_its_layout(pkg):
    from pptx import Presentation
    prs = Presentation(str(pkg.root / "kits" / "personal.pptx"))
    entries = index(pkg)["slides"]
    assert [s.slide_layout.name for s in prs.slides] == [e["layout"] for e in entries]


def test_a_module_that_breaks_the_contract_is_refused(tmp_path):
    pkg_dir = tmp_path / "compositions"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text((ROOT.parent.parent / "brokkr" / "compositions" / "__init__.py").read_text(encoding="utf-8"),
                                         encoding="utf-8")
    (pkg_dir / "bad.py").write_text(
        "def compositions(ctx):\n    return [dict(name='x', title='X', tags=['unheard-of'], layout='Title Only',"
        " kind='basic', draw=lambda s, c: None)]\n", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("bad_compositions", pkg_dir / "__init__.py",
                                                  submodule_search_locations=[str(pkg_dir)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["bad_compositions"] = mod
    spec.loader.exec_module(mod)
    with pytest.raises(ValueError, match="allowed list"):
        mod.discover(None)


# --- the renders -----------------------------------------------------------------------

needs_builder = pytest.mark.skipif(
    not (shutil.which("podman") and shutil.which("pdftoppm") and deck.morph_test.BUILDER_DIR.exists()),
    reason="needs podman, pdftoppm and the Document Builder (BROKKR_BUILDER_DIR)")


@needs_builder
def test_the_renders_step_writes_one_png_per_entry_and_a_build_keeps_them(tmp_path):
    personal.build(tmp_path, FONTS)
    assert personal.render_kits(tmp_path) == 2 * len(json.loads(
        (tmp_path / "mocha" / "library" / "index.json").read_text(encoding="utf-8"))["slides"])
    for flavor in FLAVORS:
        data = json.loads((tmp_path / flavor / "library" / "index.json").read_text(encoding="utf-8"))
        pngs = sorted(p.relative_to(tmp_path / flavor / "library" / "renders").as_posix()
                      for p in (tmp_path / flavor / "library" / "renders").rglob("*.png"))
        assert pngs == sorted(e["render"] for e in data["slides"])
    personal.build(tmp_path, FONTS)  # the rebuild leaves the renders where they are
    assert (tmp_path / "mocha" / "library" / "renders" / "personal" / "slide-001.png").is_file()


def _tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(Path(root).rglob("*")) if p.is_file()}


def test_a_build_that_fails_leaves_the_flavors_as_they_were(built, tmp_path, monkeypatch):
    dest = tmp_path / "pkg"
    shutil.copytree(built, dest)
    for flavor in FLAVORS:  # a render that --renders wrote, which no build makes
        (dest / flavor / "library" / "renders" / "personal").mkdir(parents=True, exist_ok=True)
        (dest / flavor / "library" / "renders" / "personal" / "slide-001.png").write_bytes(b"kept")
    before = _tree(dest)
    empty = tmp_path / "no-fonts"
    empty.mkdir()
    with pytest.raises(SystemExit):  # the likely failure: a font folder without the font files
        personal.build(dest, empty)
    assert _tree(dest) == before
    monkeypatch.delenv("JETBRAINS_MONO_DIR", raising=False)  # the README has users set it
    with pytest.raises(SystemExit):  # no font folder at all
        personal.build(dest, None)
    assert _tree(dest) == before

    def broken(*args, **kwargs):
        raise RuntimeError("the kit failed")

    monkeypatch.setattr(personal.builder, "build_kit", broken)  # a failure after the flavor is half written
    with pytest.raises(RuntimeError):
        personal.build(dest, FONTS)
    assert _tree(dest) == before
    assert not [p for p in dest.iterdir() if p.name not in FLAVORS]  # no staging folder is left


@pytest.mark.parametrize("flavor", FLAVORS)
def test_the_committed_renders_are_one_per_entry(flavor):
    lib = ROOT / flavor / "library"
    data = json.loads((lib / "index.json").read_text(encoding="utf-8"))
    pngs = sorted(p.relative_to(lib / "renders").as_posix() for p in (lib / "renders").rglob("*.png"))
    assert pngs == sorted(e["render"] for e in data["slides"]), "run python3 packages/personal/build.py --renders"


# --- the master's new layouts ------------------------------------------------------------

NEW_LAYOUT_SLIDES = [  # one slide per new layout; the picture layouts leave their pictures to be placed by hand
    {"type": "title-band", "claim": "A title on a band", "elements": ["Its subtitle"]},
    {"type": "title-accent", "claim": "A title on the accent", "elements": ["Its subtitle"]},
    {"type": "chapter-band", "claim": "A chapter on a band", "elements": ["Its subtitle"]},
    {"type": "chapter-accent", "claim": "A chapter on the accent", "elements": ["Its subtitle"]},
    {"type": "quote-band", "claim": "A quote with a band", "elements": ["Say it once and mean it.", "Ada Example"]},
    {"type": "quote-accent", "claim": "A quote on the accent", "elements": ["Say it once.", "Ada Example"]},
    {"type": "image-left", "claim": "An image left with text.", "elements": ["Text beside the picture"]},
    {"type": "image-right", "claim": "An image right with text.", "elements": ["Text beside the picture"]},
    {"type": "image-full", "claim": "A full-bleed image with a title."},
    {"type": "image-grid-2", "claim": "Two images side by side."},
    {"type": "image-grid-3", "claim": "Three images in a row."},
    {"type": "image-grid-4", "claim": "Four images in a grid."},
    {"type": "image-caption", "claim": "One image with a caption.", "elements": ["The caption of the image"]},
]
LAYOUT_NAMES = ["Title Band", "Title Accent", "Chapter Band", "Chapter Accent", "Quote Band", "Quote Accent",
                "Image Left", "Image Right", "Image Full", "Image Grid 2", "Image Grid 3", "Image Grid 4",
                "Image Caption"]


@pytest.mark.parametrize("flavor", FLAVORS)
def test_a_deck_with_every_new_layout_builds_and_checks(built, flavor, tmp_path, capsys):
    from pptx import Presentation
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump({"title": "New layouts", "mode": "show", "language": "en",
                                   "slides": NEW_LAYOUT_SLIDES}), encoding="utf-8")
    root = str(built / flavor)
    assert main(["deck", "build", "--package", root, str(src), str(out)]) == 0
    assert main(["deck", "check", "--package", root, str(out)]) == 0
    assert capsys.readouterr().out.strip().endswith("ok")
    assert [s.slide_layout.name for s in Presentation(str(out)).slides] == LAYOUT_NAMES


@flavors
def test_the_picture_layouts_hold_their_picture_placeholders_inside_the_margins(pkg):
    pics = {}
    for layout in pkg.tokens["layouts"]:
        got = [p for p in layout["placeholders"] if p["type"] == "pic"]
        if layout["name"].startswith("Image"):
            pics[layout["name"]] = got
    assert {k: len(v) for k, v in pics.items()} == {
        "Image Left": 1, "Image Right": 1, "Image Full": 1, "Image Grid 2": 2, "Image Grid 3": 3,
        "Image Grid 4": 4, "Image Caption": 1}
    for name, got in pics.items():
        assert len({p["idx"] for p in got}) == len(got), name
        for p in got:  # no two pictures of a layout overlap
            for q in got:
                if p is not q:
                    assert (p["x"] + p["cx"] <= q["x"] or q["x"] + q["cx"] <= p["x"]
                            or p["y"] + p["cy"] <= q["y"] or q["y"] + q["cy"] <= p["y"]), name


@flavors
def test_the_new_layouts_are_types_and_the_chapter_and_quote_lists_hold_their_variants(pkg):
    types = pkg.get("layouts.types")
    assert {types[t]["name"] for t in types} >= set(LAYOUT_NAMES)
    assert set(pkg.get("layouts.chapter")) == {"Chapter", "Chapter Band"}
    assert set(pkg.get("layouts.quote")) == {"Quote", "Quote Band", "Quote Accent"}
    assert {"Title Band", "Title Accent", "Chapter Accent", "Quote Accent"} <= set(pkg.get("rules.named_layouts"))


@flavors
def test_the_attribution_sits_a_clear_gap_below_the_quote_box_and_inside_the_content_bottom(pkg):
    layouts = {l["name"]: l for l in pkg.tokens["layouts"]}
    for name in ("Quote", "Quote Band", "Quote Accent"):
        by = {p["idx"]: p for p in layouts[name]["placeholders"]}
        quote, attribution = by["14"], by["15"]  # the quote's and the attribution's body placeholders
        assert attribution["y"] - (quote["y"] + quote["cy"]) >= 300000, name
        assert attribution["y"] + attribution["cy"] <= 5750000, name


@flavors
def test_the_layout_compositions_are_in_the_index_with_their_tags(pkg):
    by_name = {e["name"]: e for e in index(pkg)["slides"]}
    assert {n: by_name[n]["layout"] for n in by_name if n.startswith("image-")} == {
        "image-left": "Image Left", "image-right": "Image Right", "image-full": "Image Full",
        "image-caption": "Image Caption", "image-grid-2": "Image Grid 2", "image-grid-3": "Image Grid 3",
        "image-grid-4": "Image Grid 4"}
    for kind in ("title", "chapter", "quote"):
        assert [e["layout"] for e in by_name.values() if e["tags"] == [kind]] == {
            "title": ["Title", "Title Band", "Title Accent"], "chapter": ["Chapter", "Chapter Band", "Chapter Accent"],
            "quote": ["Quote", "Quote Band", "Quote Accent"]}[kind]
    assert all(e["tags"] == ["image-layout"] for n, e in by_name.items() if n.startswith("image-"))


@flavors
def test_a_chapter_band_with_an_agenda_gets_its_progress_strip(pkg, tmp_path):
    from pptx import Presentation
    deck_yaml = {"title": "Agenda", "mode": "show", "language": "en", "slides": [
        {"type": "agenda", "claim": "Agenda", "elements": ["One", "Two"]},
        {"type": "chapter-band", "claim": "One", "elements": ["The first"]}]}
    src, out = tmp_path / "d.yaml", tmp_path / "d.pptx"
    src.write_text(yaml.safe_dump(deck_yaml), encoding="utf-8")
    deck.build_pptx(src, out)
    assert deck.check_pptx(out) == []
    names = [sh.name for sh in Presentation(str(out)).slides[1].shapes]
    assert [n for n in names if n.startswith("!!agenda-")] == ["!!agenda-1", "!!agenda-2"]
