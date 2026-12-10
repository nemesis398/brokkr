"""The shared builder (brokkr/builder/) driven by a second package: the serif fixture (tests/fixtures/serif/), a
proportional serif font, its own colors in a light and a dark flavor, the display font on the title layouts and
no code font. It builds a master and the kit, and a deck on it passes `deck check`. And the moved code names no
package, color or font of its own."""
import importlib.util
import json
import os
import re
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

from brokkr import artifact, builder, deck
from brokkr.__main__ import main
from brokkr.package import load

pytest.importorskip("pptx")

REPO = Path(__file__).resolve().parent.parent
spec_file = importlib.util.spec_from_file_location("serif_build", REPO / "tests" / "fixtures" / "serif" / "build.py")
serif = importlib.util.module_from_spec(spec_file)
sys.dont_write_bytecode = True
spec_file.loader.exec_module(serif)
FLAVORS = ("paper", "ink")
SERIF_DIR = os.environ.get("BROKKR_TEST_SERIF_DIR")  # DejaVu's truetype folder, for the font copy only

SAMPLE = {
    "title": "A serif deck", "mode": "show", "language": "en",
    "slides": [
        {"type": "title", "claim": "A serif deck", "elements": ["Set in a proportional serif"]},
        {"type": "chapter", "claim": "The colors", "elements": ["Made up for this fixture"]},
        {"type": "content", "claim": "One accent carries the whole design",
         "elements": ["The accent marks where you are", {"text": "Everything else stays quiet", "level": 2},
                      "Text sits on the ground"], "source": "Source: the fixture"},
        {"type": "content", "claim": "Twelve colors cover every role",
         "elements": [{"text": "12", "emphasis": "number"}, "colors in one flavor"]},
        {"type": "content", "claim": "A code box keeps its own ground",
         "elements": ["Settings live in one file:", {"text": "font: serif\nflavor: ink", "code": True,
                                                       "lang": "yaml"}]},
        {"type": "quote-band", "claim": "A quote", "elements": ["Less, but better.", "A designer"]},
    ],
}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return serif.build(tmp_path_factory.mktemp("serif"), SERIF_DIR)


@pytest.fixture
def pkg(built, plain, request):
    package = load(built / request.param)
    deck.use(package)
    yield package
    deck.use(plain)


flavors = pytest.mark.parametrize("pkg", FLAVORS, indirect=True)


def lum(hex6):
    def ch(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex6.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# --- the spec ------------------------------------------------------------------------------

def test_a_flavor_without_a_theme_slot_or_a_page_role_is_refused():
    spec = serif.spec()
    spec.flavors[0].theme.pop("accent6")
    with pytest.raises(ValueError, match="accent6"):
        spec.check()
    spec = serif.spec()
    spec.flavors[1].page.pop("rule_soft")
    with pytest.raises(ValueError, match="rule_soft"):
        spec.check()


def test_the_default_design_needs_the_roles():
    spec = serif.spec()
    spec.flavors[0].roles.pop("accent_soft")
    with pytest.raises(ValueError, match="accent_soft"):
        spec.check()


def test_the_moved_code_names_no_package_color_or_font():
    names = re.compile(r"personal|catppuccin|mocha|latte|jetbrains|mauve|ravnix|dejavu|serif", re.I)
    hexes = re.compile(r"#[0-9a-fA-F]{6}\b")
    for folder in ("builder", "compositions"):
        for path in sorted((REPO / "brokkr" / folder).glob("*.py")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                assert not names.search(line), f"{path.name}:{n}: {line.strip()}"
                assert not hexes.search(line), f"{path.name}:{n}: {line.strip()}"


# --- the fixture package -------------------------------------------------------------------

@flavors
def test_the_package_loads_with_its_name_fonts_and_theme(pkg, request):
    flavor = request.node.callspec.params["pkg"]
    assert pkg.name == f"serif-{flavor}"
    assert pkg.tokens["theme"]["fonts"] == {"major": "DejaVu Serif", "minor": "DejaVu Serif",
                                            "display": "DejaVu Serif Condensed"}
    want = serif.spec().flavor(flavor).theme
    colors = pkg.tokens["theme"]["colors"]
    ground, text = ("dk1", "lt1") if flavor == "ink" else ("lt1", "dk1")
    assert (colors[ground], colors[text], colors["accent1"]) == (
        want["bg1"].upper(), want["tx1"].upper(), want["accent1"].upper())
    theme = zipfile.ZipFile(pkg.root / "master.pptx").read("ppt/theme/theme1.xml").decode()
    assert '<a:latin typeface="DejaVu Serif"/>' in theme and "Calibri" not in theme.split("<a:fontScheme")[1][:400]


@flavors
def test_the_title_layouts_set_the_script_line_in_the_display_font(pkg):
    from pptx import Presentation
    prs = Presentation(str(pkg.root / "master.pptx"))
    for layout in prs.slide_masters[0].slide_layouts:
        xml = layout._element.xml
        has = 'typeface="DejaVu Serif Condensed"' in xml
        assert has == (layout.name in ("Title", "Title Band", "Title Accent")), layout.name


@flavors
def test_the_code_font_falls_back_to_the_body_font_and_no_char_em(pkg):
    assert pkg.get("code.font") == "DejaVu Serif"
    assert pkg.get("sizes.char_em", None) is None  # proportional: the fit check measures, it does not count
    assert pkg.get("code.em", None) is None  # nor is the serif's code sized as fixed-width type


@flavors
def test_proportional_code_is_measured_not_counted(pkg):
    narrow, wide = deck._code_size(["iiiiiiiiii"], 20), deck._code_size(["MMMMMMMMMM"], 20)
    assert narrow[0] < wide[0] and narrow[1] == wide[1]


def test_the_default_design_needs_the_cap_height():
    spec = serif.spec()
    spec.fonts.cap_height = None
    with pytest.raises(ValueError, match="cap_height"):
        spec.check()


@flavors
def test_the_cap_height_is_the_fonts_own(pkg):
    assert pkg.get("sizes.cap_height") == serif.spec().fonts.cap_height == 0.729  # DejaVu Serif's H: 1493 of 2048


def test_a_code_font_needs_its_em_width():
    spec = serif.spec()
    spec.fonts.code = "Some Mono"
    with pytest.raises(ValueError, match="code_em"):
        spec.check()
    spec.fonts.code_em = 0.6
    spec.check()
    assert "  em: 0.6\n" in builder.default_design(spec, spec.flavors[0])


def test_a_fixed_width_body_gives_the_code_its_char_em():
    spec = serif.spec()
    spec.char_em = 0.6
    assert "  em: 0.6\n" in builder.default_design(spec, spec.flavors[0])


@flavors
def test_the_kit_has_every_composition_on_the_master(pkg):
    from pptx import Presentation
    index = json.loads(pkg.file("library_index").read_text(encoding="utf-8"))
    assert index["count"] == len(index["slides"]) > 100
    assert {e["kit"] for e in index["slides"]} == {"serif"}
    prs = Presentation(str(pkg.root / "kits" / "serif.pptx"))
    assert [s.slide_layout.name for s in prs.slides] == [e["layout"] for e in index["slides"]]


@flavors
def test_a_sample_deck_builds_and_checks(pkg, tmp_path, capsys):
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump(SAMPLE, allow_unicode=True), encoding="utf-8")
    assert main(["deck", "build", "--package", str(pkg.root), str(src), str(out)]) == 0
    assert main(["deck", "check", "--package", str(pkg.root), str(out)]) == 0
    assert capsys.readouterr().out.strip().endswith("ok")


@flavors
def test_every_kit_composition_builds_and_checks(pkg, tmp_path):
    entries = json.loads(pkg.file("library_index").read_text(encoding="utf-8"))["slides"]
    drawn = 0
    for e in entries:
        if e["layout"] not in ("Title Only", "Content Right Panel"):
            continue  # a master layout with no drawing
        ref = f"{e['kit']}#{e['slide']}"
        n = len(deck.kit_fields(ref))
        slide = {"type": "title-only", "layout": e["layout"], "claim": "A composition", "library": ref,
                 "elements": [{"text": f"Text {k}", "slot": k} for k in range(1, n + 1)]}
        src, out = tmp_path / "kit.yaml", tmp_path / "kit.pptx"
        src.write_text(yaml.safe_dump({"title": "Kit", "mode": "show", "language": "en", "slides": [slide]}),
                       encoding="utf-8")
        deck.build_pptx(src, out)
        assert deck.check_pptx(out) == [], ref
        drawn += 1
    assert drawn > 80


@flavors
def test_the_page_templates_take_the_serif_and_the_page_colors(pkg, request):
    flavor = request.node.callspec.params["pkg"]
    page = serif.spec().flavor(flavor).page
    styles = zipfile.ZipFile(pkg.file("doc_template")).read("word/styles.xml").decode()
    assert 'w:ascii="DejaVu Serif"' in styles and "Serif Table" in styles
    assert page["accent"].lstrip("#").upper() in styles
    sheet = zipfile.ZipFile(pkg.file("sheet_template")).read("xl/styles.xml").decode()
    assert 'val="DejaVu Serif"' in sheet


@flavors
def test_text_and_accent_read_on_the_grounds(pkg, request):
    fl = serif.spec().flavor(request.node.callspec.params["pkg"])
    t = fl.theme
    assert contrast(t["tx1"], t["bg1"]) >= 7 and contrast(t["tx1"], t["bg2"]) >= 4.5
    assert contrast(t["tx2"], t["bg1"]) >= 4.5
    assert contrast(t["accent1"], t["bg1"]) >= 3 and contrast(t["bg1"], t["accent1"]) >= 3  # a band's title
    p = fl.page
    assert contrast(p["text"], p["ground"]) >= 7 and contrast(p["muted"], p["ground"]) >= 4.5


def test_every_kit_size_comes_from_the_scale(scaled):
    """A scale other than the default: every run in the kit takes one of its sizes, none below its caption."""
    scale, root = scaled
    allowed = {scale.hp(v) for v in (scale.title, scale.caption, scale.display, scale.quote, scale.number,
                                     *scale.body.values())}
    found = {}
    with zipfile.ZipFile(root / "kits" / "serif.pptx") as z:
        for name in z.namelist():
            if re.fullmatch(r"ppt/(slides/slide\d+|charts/chart\d+)\.xml", name):
                for sz in re.findall(r'\bsz="(\d+)"', z.read(name).decode()):
                    found.setdefault(int(sz), set()).add(name)
    assert found
    stray = {sz: sorted(names)[:3] for sz, names in found.items() if sz not in allowed or sz < scale.hp(scale.caption)}
    assert not stray, stray


def test_a_rebuild_gives_the_same_files(built, tmp_path):
    again = serif.build(tmp_path, SERIF_DIR)
    for flavor in FLAVORS:
        a, b = built / flavor, again / flavor
        files = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
        assert files == sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
        for f in files:
            assert (a / f).read_bytes() == (b / f).read_bytes(), f


@pytest.mark.skipif(not SERIF_DIR, reason="BROKKR_TEST_SERIF_DIR (DejaVu's truetype folder) is not set")
def test_the_fonts_folder_holds_the_serif_and_the_display_font(built):
    names = sorted(p.name for p in (built / "paper" / "fonts").iterdir())
    assert names == sorted(serif.FONT_FILES)
    assert load(built / "paper").get("artifact.embed_fonts", False) is False  # no license carried, none embedded


# --- what a package may restyle ------------------------------------------------------------

TITLE_PH = re.compile(r'<p:ph type="(?:title|ctrTitle)"')


def _shapes(xml):
    return re.findall(r"<p:sp>.*?</p:sp>", xml, re.S)


@pytest.fixture(scope="module")
def restyled(tmp_path_factory):
    """The paper flavor with its slide titles in tx2, one heading color on the page and a rule under the title."""
    spec = serif.spec(SERIF_DIR)
    fl = spec.flavor("paper")
    fl.title_slot = "tx2"
    fl.page["heading"] = "#123456"
    fl.page["title_rule"] = "#654321"
    return builder.build_flavor(tmp_path_factory.mktemp("restyled") / "paper", spec, "paper")


def test_a_title_slot_outside_the_theme_is_refused():
    spec = serif.spec()
    spec.flavors[0].title_slot = "dk3"
    with pytest.raises(ValueError, match="dk3"):
        spec.check()


def test_the_title_slot_colors_every_title(restyled):
    with zipfile.ZipFile(restyled / "master.pptx") as z:
        master = z.read("ppt/slideMasters/slideMaster1.xml").decode()
        style = re.search(r"<p:titleStyle>.*?</p:titleStyle>", master, re.S).group(0)
        assert re.findall(r'<a:schemeClr val="(\w+)"/>', style) == ["tx2"]
        titles = 0
        for name in z.namelist():
            if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", name):
                for sp in _shapes(z.read(name).decode()):
                    if TITLE_PH.search(sp):
                        titles += 1
                        own = re.findall(r'<a:schemeClr val="(\w+)"/>', sp)
                        assert own in ([], ["bg1"]), (name, own)  # the master's tx2, or bg1 on an accent ground
        assert titles >= 20
    with zipfile.ZipFile(restyled / "kits" / "serif.pptx") as z:
        for name in z.namelist():
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", name):
                for sp in _shapes(z.read(name).decode()):
                    if TITLE_PH.search(sp):
                        assert "schemeClr" not in sp and "srgbClr" not in sp, name  # it takes the layout's


def _title_color(page):
    """(the --title custom property, the color the h1 rule takes) of a deck page."""
    var = re.search(r"--title: (#\w+);", page).group(1)
    h1 = re.search(r"\nh1 \{[^}]*?color: ([^;]+);", page).group(1)
    return var, h1


def test_the_deck_artifact_draws_titles_in_the_masters_title_color(built, restyled, plain, tmp_path):
    source = tmp_path / "deck.yaml"
    source.write_text(yaml.safe_dump(SAMPLE), encoding="utf-8")
    try:
        default = artifact.deck_page(load(built / "paper"), source)
        slotted = artifact.deck_page(load(restyled), source)
    finally:
        deck.use(plain)
    assert _title_color(default) == ("#26242C", "var(--title)")  # tx1, as before
    assert _title_color(slotted) == ("#55525E", "var(--title)")  # the flavor's tx2


def _doc_style(root, style_id):
    styles = zipfile.ZipFile(root / "doc-template.docx").read("word/styles.xml").decode()
    return re.search(rf'<w:style [^>]*w:styleId="{style_id}".*?</w:style>', styles, re.S).group(0)


def _color(style):
    return re.search(r'<w:color w:val="(\w+)"/>', style).group(1)


def test_the_page_heading_role_colors_every_heading(built, restyled):
    page = serif.spec().flavor("paper").page
    default = [_color(_doc_style(built / "paper", f"Heading{n}")) for n in (1, 2, 3)]
    assert default == [page[r].lstrip("#").upper() for r in ("accent", "text", "secondary")]
    assert [_color(_doc_style(restyled, f"Heading{n}")) for n in (1, 2, 3)] == ["123456"] * 3


@pytest.mark.parametrize("role", ["heading", "title_rule"])
@pytest.mark.parametrize("bad", ["123456", "#12345", "#12345g", '#123456"/><w:x', "red", 123456, None])
def test_an_optional_page_role_that_is_no_hex_color_is_refused_by_key(role, bad):
    spec = serif.spec()
    spec.flavors[0].page[role] = bad
    with pytest.raises(ValueError, match=rf"page\.{role} is a color like #RRGGBB") as err:
        spec.check()
    assert "\n" not in str(err.value)


@pytest.mark.parametrize("where,key", [("page", "ground"), ("page", "text"), ("page", "rule_soft"),
                                       ("theme", "bg1"), ("theme", "accent6"), ("theme", "folHlink")])
@pytest.mark.parametrize("bad", ["#12345", '#123456"/><w:x', "red"])
def test_a_theme_or_page_color_that_is_no_hex_color_is_refused_by_key(where, key, bad):
    spec = serif.spec()
    getattr(spec.flavors[0], where)[key] = bad
    with pytest.raises(ValueError, match=rf"{where}\.{key} is a color like #RRGGBB") as err:
        spec.check()
    assert "\n" not in str(err.value)


def test_the_title_rule_role_draws_a_rule_under_the_doc_title(built, restyled):
    assert "<w:pBdr>" not in _doc_style(built / "paper", "Title")
    border = re.search(r"<w:pBdr><w:bottom ([^>]*)/></w:pBdr>", _doc_style(restyled, "Title"))
    assert border and 'w:color="654321"' in border.group(1)


@pytest.mark.parametrize("body,caption", [({1: 18, 2: 20}, 14), ({1: 20, 2: 18, 3: 12}, 14), ({1: 20, 2: 13}, 14)])
def test_a_scale_out_of_order_or_below_its_caption_is_refused(body, caption):
    spec = serif.spec()
    spec.scale = builder.TypeScale(body=body, caption=caption)
    with pytest.raises(ValueError, match="type scale"):
        spec.check()


@pytest.fixture(scope="module")
def scaled(tmp_path_factory):
    """The paper flavor on a scale larger than the default."""
    scale = builder.TypeScale(title=40, body={1: 26, 2: 23, 3: 21}, caption=19, display=80, quote=32, number=30)
    spec = serif.spec(SERIF_DIR)
    spec.scale = scale
    return scale, builder.build_flavor(tmp_path_factory.mktemp("scaled") / "paper", spec, "paper")


def test_no_fixed_line_is_shorter_than_its_type(scaled):
    _, root = scaled
    short = []
    with zipfile.ZipFile(root / "kits" / "serif.pptx") as z:
        for name in z.namelist():
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", name):
                for p in re.findall(r"<a:p>.*?</a:p>", z.read(name).decode(), re.S):
                    line = re.search(r'<a:lnSpc><a:spcPts val="(\d+)"/>', p)
                    if line:
                        short += [(name, int(sz), int(line.group(1))) for sz in re.findall(r'\bsz="(\d+)"', p)
                                  if int(sz) > int(line.group(1))]
    assert not short, short[:5]
