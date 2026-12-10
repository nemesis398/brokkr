"""The personal package (packages/personal/build.py): two complete packages, personal-mocha and
personal-latte, made from ravnix's Mocha tokens and Catppuccin's published Latte palette."""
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
FONTS = ROOT / "mocha" / "fonts"  # the committed copy: the rebuild proves it faithful

FLAVORS = ("mocha", "latte")
NAMES = ("rosewater flamingo pink mauve red maroon peach yellow green teal sky sapphire blue lavender "
         "text subtext1 subtext0 overlay2 overlay1 overlay0 surface2 surface1 surface0 base mantle crust").split()

SAMPLE = {
    "title": "A sample deck", "mode": "show", "language": "en",
    "slides": [
        {"type": "title", "claim": "A sample deck", "elements": ["Built on the personal master"]},
        {"type": "chapter", "claim": "The palette", "elements": ["Where the colors come from"]},
        {"type": "content", "claim": "One accent carries the whole design",
         "elements": ["Mauve marks where you are", {"text": "Everything else stays quiet", "level": 2},
                      "Text sits on Base"],
         "source": "Source: Catppuccin palette", "notes": "Say it in one breath."},
        {"type": "content", "claim": "Twenty-six colors cover every role",
         "elements": [{"text": "26", "emphasis": "number"}, "colors in one flavor"]},
        {"type": "content", "claim": "A code box keeps its own ground",
         "elements": ["Settings live in one file:",
                      {"text": "accent: mauve\nflavor: latte\nfont: JetBrains Mono", "code": True, "lang": "yaml"}]},
    ],
}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("personal")
    personal.build(out, FONTS)
    return out


@pytest.fixture
def pkg(built, plain, request):
    """The personal package of the test's flavor, in use for deck for the test's length."""
    package = load(built / request.param)
    deck.use(package)
    yield package
    deck.use(plain)


flavors = pytest.mark.parametrize("pkg", FLAVORS, indirect=True)


def files(root):
    """Every file under root by relative path, but the renders: build.py --renders writes them, a build keeps them."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(Path(root).rglob("*"))
            if p.is_file() and "library/renders/" not in p.relative_to(root).as_posix()}


def lum(hex6):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(hex6[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def blend(fg, bg, alpha):
    return "".join("%02x" % round(alpha * int(fg[i:i + 2], 16) + (1 - alpha) * int(bg[i:i + 2], 16))
                   for i in (0, 2, 4))


# --- the package -----------------------------------------------------------------

@flavors
def test_the_package_loads_and_names_its_flavor(pkg, request):
    flavor = request.node.callspec.params["pkg"]
    assert pkg.name == f"personal-{flavor}"
    assert pkg.tokens["name"] == f"personal-{flavor}"
    assert pkg.tokens["palette"]["flavor"] == flavor
    assert pkg.get("rules.icon_source") == "any"
    assert pkg.pictograms == {} and pkg.library


@flavors
def test_the_tokens_hold_the_flavors_26_colors_and_the_accent(pkg):
    colors = pkg.tokens["brand"]["colors"]
    assert [n for n in colors if n != "accent"] == NAMES
    assert all(re.fullmatch(r"#[0-9a-f]{6}", c["hex"]) for c in colors.values())
    assert colors["accent"] == colors["mauve"]
    assert pkg.tokens["accent"]["selected"] == "mauve"


def test_the_latte_table_is_the_published_one_in_the_mocha_names():
    assert list(personal.LATTE) == NAMES
    assert personal.LATTE["base"] == "#eff1f5" and personal.LATTE["text"] == "#4c4f69"
    assert len(set(personal.LATTE.values())) == 26


def test_latte_tokens_carry_no_mocha_color(built):
    mocha = json.loads((built / "mocha" / "tokens.json").read_text(encoding="utf-8"))
    latte = json.loads((built / "latte" / "tokens.json").read_text(encoding="utf-8"))
    mocha_hex = {c["hex"] for c in mocha["brand"]["colors"].values()}
    assert not mocha_hex & set(re.findall(r"#[0-9a-fA-F]{6}\b", json.dumps(latte)))
    assert latte["roles"]["canvas"]["hex"] == personal.LATTE["base"]
    assert latte["diagram"]["mermaid"]["background"] == personal.LATTE["base"]


@flavors
def test_the_font_is_one_family_everywhere(pkg):
    assert deck.token_fonts() == ["JetBrains Mono"]
    assert pkg.get("code.font") == "JetBrains Mono"


@flavors
def test_the_slide_type_scale_stands(pkg):
    from pptx import Presentation
    prs = Presentation(str(pkg.file("master")))
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    styles = prs.slide_masters[0]._element.find(f"{P}txStyles")
    assert styles.find(f"{P}titleStyle/{A}lvl1pPr/{A}defRPr").get("sz") == "3600"
    assert styles.find(f"{P}bodyStyle/{A}lvl1pPr/{A}defRPr").get("sz") == "2000"
    assert pkg.get("sizes.strip_pt") == 14 and pkg.get("sizes.display_number_pt") == 72
    assert deck._template_floor(prs) == 1400  # nothing on the master or a layout is below the caption
    assert (prs.slide_width, prs.slide_height) == (12192000, 6858000)


# --- the gate: a sample deck builds and checks ----------------------------------------

@flavors
def test_a_five_slide_sample_deck_builds_and_checks(pkg, tmp_path, capsys):
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump(SAMPLE, allow_unicode=True), encoding="utf-8")
    assert main(["deck", "build", "--package", str(pkg.root), str(src), str(out)]) == 0
    assert main(["deck", "check", "--package", str(pkg.root), str(out)]) == 0
    assert capsys.readouterr().out.strip().endswith("ok")
    from pptx import Presentation
    prs = Presentation(str(out))
    assert [s.slide_layout.name for s in prs.slides] == ["Title", "Chapter", "Content", "Content", "Content"]
    xml = "".join(zipfile.ZipFile(out).read(f"ppt/slides/slide{n}.xml").decode() for n in range(1, 6))
    assert 'sz="7200"' in xml and 'val="accent1"' in xml  # the display number in the accent


@flavors
def test_every_kit_composition_builds_with_its_fields_filled(pkg, tmp_path):
    entries = json.loads(pkg.file("library_index").read_text(encoding="utf-8"))["slides"]
    for e in entries:
        if e["layout"] not in ("Title Only", "Content Right Panel"):
            continue  # a master layout with no drawing: the picture, title, chapter and quote compositions
        ref = f"{e['kit']}#{e['slide']}"
        n = len(deck.kit_fields(ref))
        assert 1 <= n <= pkg.get("rules.max_elements"), ref
        slide = {"type": "title-only", "layout": e["layout"], "claim": "A composition", "library": ref,
                 "elements": [{"text": f"Text {k}", "slot": k} for k in range(1, n + 1)]}
        src, out = tmp_path / "kit.yaml", tmp_path / "kit.pptx"
        src.write_text(yaml.safe_dump({"title": "Kit", "mode": "show", "language": "en", "slides": [slide]}),
                       encoding="utf-8")
        deck.build_pptx(src, out)
        assert deck.check_pptx(out) == [], ref


@flavors
def test_every_layout_the_types_name_is_on_the_master(pkg):
    names = {l["name"] for l in pkg.tokens["layouts"]}
    assert {t["name"] for t in pkg.get("layouts.types").values()} <= names
    assert {"Content Left Panel", "Content Right Panel", "Blank"} <= names


# --- the colors read on their ground ---------------------------------------------------

@flavors
def test_the_chapter_strip_reads_on_the_ground(pkg):
    ground, ink, accent = pkg.color("ground"), pkg.color("ink"), pkg.color("accent")
    muted = blend(ink, ground, pkg.get("sizes.strip_muted_pct") / 100)
    assert contrast(muted, ground) >= 4.5
    assert contrast(accent, ground) >= 4.5


@flavors
def test_text_and_numbers_read_on_every_ground(pkg):
    colors = {n: c["hex"][1:] for n, c in pkg.tokens["brand"]["colors"].items()}
    theme = {k: v[1:] for k, v in pkg.tokens["theme"]["colors"].items()}
    dark = pkg.name.endswith("mocha")
    bg1, tx1, bg2, tx2 = (theme[k] for k in (("dk1", "lt1", "dk2", "lt2") if dark else ("lt1", "dk1", "lt2", "dk2")))
    assert bg1.lower() == pkg.color("ground").lower()
    assert contrast(tx1, bg1) >= 7
    assert contrast(tx1, bg2) >= 4.5  # the side panel
    assert contrast(tx2, bg1) >= 4.5  # the footer, the source line, the muted detail
    assert contrast(theme["accent1"], bg1) >= 3 and contrast(theme["accent1"], bg2) >= 3  # the display number
    assert contrast(bg1, theme["accent1"]) >= 4.5  # a badge's number on the accent
    assert theme["accent1"].lower() == colors["mauve"].lower()


@flavors
def test_code_reads_on_its_ground(pkg):
    from brokkr import code
    ground = pkg.color(pkg.get("code.ground"))
    assert contrast(pkg.color(pkg.get("code.text")), ground) >= 4.5
    assert contrast(pkg.color(pkg.get("code.key")), ground) >= 3  # code is set at the body size, 20 pt
    for token, color in code.syntax(pkg).items():
        assert contrast(color.lstrip("#"), ground) >= 3, token


# --- the build is repeatable ----------------------------------------------------------

def test_a_rebuild_gives_the_same_files(built, tmp_path):
    personal.build(tmp_path, FONTS)
    assert files(tmp_path) == files(built)


def test_the_committed_package_is_what_the_build_writes(built):
    for flavor in FLAVORS:
        committed = files(ROOT / flavor)
        assert committed, f"packages/personal/{flavor} is not written; run python3 packages/personal/build.py"
        assert committed == files(built / flavor)


def test_the_build_leaves_the_source_tokens_alone(built, tmp_path):
    before = (ROOT / "tokens.json").read_bytes()
    personal.build(tmp_path / "out", FONTS)
    assert (ROOT / "tokens.json").read_bytes() == before


# --- the master's first body level and the package's files ------------------------------

def _body_levels(path):
    from lxml import etree
    with zipfile.ZipFile(path) as z:
        master = next(n for n in z.namelist() if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml", n))
        root = etree.fromstring(z.read(master))
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
          "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
    return [root.find(f"p:txStyles/p:bodyStyle/a:lvl{n}pPr", ns) for n in range(1, 10)], ns


@pytest.mark.parametrize("flavor", FLAVORS)
def test_the_first_body_level_has_no_bullet_and_no_indent(built, flavor):
    levels, ns = _body_levels(built / flavor / "master.pptx")
    first = levels[0]
    assert first.find("a:buNone", ns) is not None and first.find("a:buChar", ns) is None
    assert (first.get("marL"), first.get("indent")) == ("0", "0")


@pytest.mark.parametrize("flavor", FLAVORS)
def test_the_lower_body_levels_keep_a_bullet_with_a_hanging_indent(built, flavor):
    levels, ns = _body_levels(built / flavor / "master.pptx")
    for n, lvl in enumerate(levels[1:], start=2):
        assert lvl.find("a:buChar", ns) is not None and lvl.find("a:buNone", ns) is None, n
        assert int(lvl.get("marL")) > 0 and int(lvl.get("indent")) < 0, n


@pytest.mark.parametrize("flavor", FLAVORS)
def test_no_pptx_carries_a_stock_thumbnail(built, flavor):
    pptx = sorted((built / flavor).rglob("*.pptx"))
    assert pptx
    for path in pptx:
        with zipfile.ZipFile(path) as z:
            assert not [n for n in z.namelist() if "thumbnail" in n], path.name
            assert b"thumbnail" not in z.read("_rels/.rels"), path.name
