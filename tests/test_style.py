"""The builder's style hooks (Spec.style) and a package's own compositions (Spec.compositions), driven by the
serif fixture with every hook on: rounded cards and panels with a shadow, a border and their own fill, pill
badges and tags, an eyebrow above the titles, a script subtitle in the display font, the doc template's header
band, eyebrow and script styles and table colors, and the sheet's head row. Without a style nothing of it shows."""
import importlib.util
import json
import re
import sys
import types
import zipfile
from pathlib import Path

import pytest
import yaml

from brokkr import builder, deck
from brokkr.builder import shapes
from brokkr.package import load

pytest.importorskip("pptx")
from lxml import etree  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
spec_file = importlib.util.spec_from_file_location("serif_build_styled", REPO / "tests" / "fixtures" / "serif" / "build.py")
serif = importlib.util.module_from_spec(spec_file)
sys.dont_write_bytecode = True
spec_file.loader.exec_module(serif)

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
STYLE = serif.STYLE
TITLE_LAYOUTS = ("Title", "Title Band", "Title Accent", "Chapter", "Chapter Band", "Chapter Accent")
EYEBROW_IDX = "16"


def _mark(path):
    from PIL import Image
    Image.new("RGB", (64, 32), (255, 255, 255)).save(path)
    return path


@pytest.fixture(scope="module")
def styled(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("styled")
    return serif.build(tmp / "out", styled=True, mark=_mark(tmp / "mark.png"))


@pytest.fixture(scope="module")
def unstyled(tmp_path_factory):
    return builder.build_flavor(tmp_path_factory.mktemp("unstyled") / "paper", serif.spec(), "paper")


@pytest.fixture
def paper(styled, plain):
    package = load(styled / "paper")
    deck.use(package)
    yield package
    deck.use(plain)


def _parts(root, pattern, archive="kits/serif.pptx"):
    with zipfile.ZipFile(root / archive) as z:
        return {n: etree.fromstring(z.read(n)) for n in z.namelist() if re.fullmatch(pattern, n)}


def _slides(root):
    return _parts(root, r"ppt/slides/slide\d+\.xml")


def _layouts(root):
    return {x.find(f"{P}cSld").get("name"): x for x in _parts(root, r"ppt/slideLayouts/slideLayout\d+\.xml",
                                                               "master.pptx").values()}


def _ph(sp):
    """The p:ph of a layout shape, or None for a drawn shape (a rule, a band)."""
    return sp.find(f"{P}nvSpPr/{P}nvPr/{P}ph")


def _name(sp):
    return sp.find(f"{P}nvSpPr/{P}cNvPr").get("name")


def _box(sp):
    ext = sp.find(f"{P}spPr/{A}xfrm/{A}ext")
    return int(ext.get("cx")), int(ext.get("cy"))


def _adj(sp):
    geom = sp.find(f"{P}spPr/{A}prstGeom")
    gd = geom.find(f"{A}avLst/{A}gd")
    return geom.get("prst"), (gd.get("fmla") if gd is not None else None)


def _color(fill):
    """The color of an a:solidFill (or any color parent): a scheme slot's name, or #RRGGBB."""
    scheme, rgb = fill.find(f"{A}schemeClr"), fill.find(f"{A}srgbClr")
    return scheme.get("val") if scheme is not None else "#" + rgb.get("val")


def _palette(flavor, name):
    return serif.spec(styled=True).flavor(flavor).palette[name].upper()


def _want(radius, sp):
    return f"val {min(50000, round(radius * 100000 / min(_box(sp))))}"


def _shapes(root, test):
    return [(n, sp) for n, x in _slides(root).items() for sp in x.iter(f"{P}sp") if test(_name(sp))]


CARD = re.compile(r"Sheet").fullmatch
PANEL = re.compile(r"Highlight|Band \d+").fullmatch
BADGE = re.compile(r"(Badge|Marker) \d+").fullmatch


# --- the spec ------------------------------------------------------------------------------

def test_a_spec_has_no_style_and_no_own_compositions_by_default():
    spec = serif.spec()
    assert spec.style is None and spec.compositions == ()
    with pytest.raises(Exception):
        STYLE.card_radius = 1  # frozen


@pytest.mark.parametrize("size", [18, 23.5])
def test_a_script_subtitle_below_24_pt_is_refused(size):
    spec = serif.spec(styled=True)
    spec.style = builder.Style(script=builder.Script(size=size))
    with pytest.raises(ValueError, match="24 pt") as err:
        spec.check()
    assert "\n" not in str(err.value)


def test_a_script_subtitle_without_a_display_font_is_refused():
    spec = serif.spec(styled=True)
    spec.fonts.display = None
    with pytest.raises(ValueError, match="display font"):
        spec.check()


@pytest.mark.parametrize("style", [
    builder.Style(card_fill="dk3"), builder.Style(card_border="lt9"),
    builder.Style(shadow=builder.Shadow(slot="black", alpha=0.1, blur=1, distance=1)),
    builder.Style(eyebrow=builder.Eyebrow(slot="gold")), builder.Style(script=builder.Script(size=30, slot="x1"))])
def test_a_style_slot_outside_the_theme_is_refused(style):
    spec = serif.spec()
    spec.style = style
    with pytest.raises(ValueError, match="theme slot"):
        spec.check()


@pytest.mark.parametrize("style", [builder.Style(card_radius=-1), builder.Style(panel_radius=1.5),
                                   builder.Style(shadow=builder.Shadow(slot="tx1", alpha=0, blur=1, distance=1)),
                                   builder.Style(shadow=builder.Shadow(slot="tx1", alpha=0.1, blur=-1, distance=1)),
                                   builder.Style(eyebrow=builder.Eyebrow(slot="tx1", spacing=-0.1))])
def test_a_style_measure_out_of_range_is_refused(style):
    spec = serif.spec()
    spec.style = style
    with pytest.raises(ValueError, match="style"):
        spec.check()


@pytest.mark.parametrize("role", ["header_band", "eyebrow", "script", "table_head", "table_border"])
def test_a_styled_page_role_that_is_no_hex_color_is_refused_by_key(role):
    spec = serif.spec(styled=True)
    spec.flavors[0].page[role] = "#12345"
    with pytest.raises(ValueError, match=rf"page\.{role} is a color like #RRGGBB"):
        spec.check()


def test_a_doc_script_below_24_pt_or_without_a_display_font_is_refused():
    spec = serif.spec(styled=True)
    spec.scale.page_script = 20
    with pytest.raises(ValueError, match="24 pt"):
        spec.check()
    spec = serif.spec()
    spec.fonts.display = None
    spec.flavors[0].page["script"] = "#123456"
    with pytest.raises(ValueError, match="display font"):
        spec.check()


def test_a_mark_without_a_header_band_or_missing_is_refused(tmp_path):
    spec = serif.spec(mark=_mark(tmp_path / "m.png"))
    spec.flavors[0].mark = tmp_path / "m.png"
    with pytest.raises(ValueError, match="header_band"):
        spec.check()
    spec = serif.spec(styled=True, mark=tmp_path / "missing.png")
    with pytest.raises(ValueError, match="missing.png"):
        spec.check()


def test_the_fixture_names_palette_colors_that_sit_in_no_theme_slot():
    for flavor in ("paper", "ink"):
        fl = serif.spec(styled=True).flavor(flavor)
        for name in (STYLE.eyebrow.slot, STYLE.card_border, fl.page["eyebrow"], fl.page["table_border"]):
            assert name not in builder.THEME_SLOTS and fl.palette[name].lower() not in {
                v.lower() for v in fl.theme.values()}, name


@pytest.mark.parametrize("style", [builder.Style(card_border="nowhere"),
                                   builder.Style(eyebrow=builder.Eyebrow(slot="nowhere"))])
def test_a_style_color_in_no_slot_and_no_palette_is_refused_in_one_line(style):
    spec = serif.spec(styled=True)
    spec.style = style
    with pytest.raises(ValueError, match="'nowhere' is no theme slot .* and no palette color") as err:
        spec.check()
    assert "\n" not in str(err.value)


def test_a_palette_color_a_style_names_is_hex_checked():
    spec = serif.spec(styled=True)
    spec.flavors[1].palette["kicker"] = "gold"
    with pytest.raises(ValueError, match=r"palette\.kicker is a color like #RRGGBB"):
        spec.check()


@pytest.mark.parametrize("role", ["header_band", "eyebrow", "script", "table_head", "table_border"])
def test_a_page_role_in_no_palette_is_refused_in_one_line(role):
    spec = serif.spec(styled=True)
    spec.flavors[0].page[role] = "nowhere"
    with pytest.raises(ValueError, match=rf"page\.{role} is a color like #RRGGBB or a palette color") as err:
        spec.check()
    assert "\n" not in str(err.value)


def test_a_palette_color_resolves_per_flavor_in_the_master_and_the_kit(styled):
    for flavor in ("paper", "ink"):
        kicker = _palette(flavor, "kicker")
        title = _layouts(styled / flavor)["Title"]
        eyebrow = next(sp for sp in title.iter(f"{P}sp") if _ph(sp) is not None and _ph(sp).get("idx") == EYEBROW_IDX)
        assert _color(eyebrow.find(f".//{A}lvl1pPr/{A}defRPr/{A}solidFill")) == kicker, flavor
        accent = _layouts(styled / flavor)["Title Accent"]
        eyebrow = next(sp for sp in accent.iter(f"{P}sp") if _ph(sp) is not None and _ph(sp).get("idx") == EYEBROW_IDX)
        assert _color(eyebrow.find(f".//{A}lvl1pPr/{A}defRPr/{A}solidFill")) == "bg1", flavor
        kit = "".join(_slides(styled / flavor)[n] if isinstance(_slides(styled / flavor)[n], str) else
                      etree.tostring(_slides(styled / flavor)[n]).decode() for n in _slides(styled / flavor))
        assert f'srgbClr val="{kicker[1:]}"' in kit and 'schemeClr val="kicker"' not in kit, flavor
        assert 'schemeClr val="rule_soft"' not in kit, flavor
        assert _hex(flavor, "eyebrow") == kicker[1:]
        assert f'w:color w:val="{kicker[1:]}"' in _style(_doc(styled / flavor), "Eyebrow"), flavor


def test_ctx_resolves_its_style_colors_for_its_flavor():
    ctx = builder.Ctx(serif.spec(styled=True), "ink")
    assert ctx.style.eyebrow.slot == _palette("ink", "kicker") and ctx.style.card_border == _palette("ink", "rule_soft")
    assert ctx.style.card_fill == STYLE.card_fill and ctx.style.shadow == STYLE.shadow  # theme slots stay


# --- the helpers ------------------------------------------------------------------------------

def test_without_a_style_the_helpers_draw_what_rect_draws():
    box = (100, 200, 3000, 4000)
    assert shapes.card(5, "Sheet", box, None) == shapes.rect(5, "Sheet", box, fill="bg2")
    assert shapes.panel(5, "Band", box, None) == shapes.rect(5, "Band", box, fill="bg2")
    assert shapes.bar(5, "Bar", box, None) == shapes.rect(5, "Bar", box, fill="accent1")
    assert (shapes.badge(5, "Badge 1", box, None, geom="ellipse", fill="accent1", paras=[("1", 1400)])
            == shapes.rect(5, "Badge 1", box, geom="ellipse", fill="accent1", paras=[("1", 1400)]))
    assert shapes.tag(5, "Tag", box, None, fill="accent1") == shapes.rect(5, "Tag", box, fill="accent1")
    plain = builder.Style()
    assert shapes.card(5, "Sheet", box, plain) == shapes.rect(5, "Sheet", box, fill="bg2")


def test_ctx_script_draws_in_the_display_font_and_the_script_slot():
    import dataclasses
    ctx = builder.Ctx(serif.spec(styled=True), "paper")
    sp = etree.fromstring(f"<r {shapes.NS}>{ctx.script(5, 'Script', (0, 0, 4000000, 600000), 'Willkommen', 2800)}</r>")
    rpr = sp.find(f".//{A}rPr")
    assert rpr.get("sz") == "2800" and rpr.find(f"{A}latin").get("typeface") == serif.DISPLAY
    assert rpr.find(f"{A}solidFill/{A}schemeClr").get("val") == STYLE.script.slot
    over = etree.fromstring(f"<r {shapes.NS}>{ctx.script(6, 'S', (0, 0, 1, 1), 'x', 3600, algn='ctr', slot='bg1')}</r>")
    assert over.find(f".//{A}rPr/{A}solidFill/{A}schemeClr").get("val") == "bg1"
    assert over.find(f".//{A}pPr").get("algn") == "ctr"
    with pytest.raises(ValueError, match="24 pt"):
        ctx.script(7, "S", (0, 0, 1, 1), "x", 2300)
    plain = serif.spec()
    bare = dataclasses.replace(plain, fonts=dataclasses.replace(plain.fonts, display=None))
    with pytest.raises(ValueError, match="display font"):
        builder.Ctx(bare, "paper").script(8, "S", (0, 0, 1, 1), "x", 2800)


def test_a_bar_on_a_rounded_card_keeps_off_its_corners():
    style = builder.Style(card_radius=100000)
    assert 'x="100000" y="0"/><a:ext cx="800000" cy="38100"' in shapes.bar(5, "Bar", (0, 0, 1000000, 38100), style)
    assert 'x="0" y="100000"/><a:ext cx="38100" cy="800000"' in shapes.bar(5, "Bar", (0, 0, 38100, 1000000), style)


# --- the slides ------------------------------------------------------------------------------

@pytest.mark.parametrize("flavor", ["paper", "ink"])
def test_every_card_is_rounded_bordered_filled_and_shadowed(styled, flavor):
    cards = _shapes(styled / flavor, CARD)
    assert len(cards) > 40
    sh = STYLE.shadow
    for where, sp in cards:
        assert _adj(sp) == ("roundRect", _want(STYLE.card_radius, sp)), where
        pr = sp.find(f"{P}spPr")
        fill = pr.find(f"{A}solidFill/{A}schemeClr").get("val")
        # an accent card (a hierarchy's root) keeps its accent: its text is bg1, which card_fill would hide
        if fill != STYLE.card_fill:
            assert fill.startswith("accent"), where
            assert {c.get("val") for c in sp.iterfind(f".//{A}rPr/{A}solidFill/{A}schemeClr")} == {"bg1"}, where
        assert _color(pr.find(f"{A}ln/{A}solidFill")) == _palette(flavor, STYLE.card_border), where
        shadow = pr.find(f"{A}effectLst/{A}outerShdw")
        assert shadow is not None, where
        assert (shadow.get("blurRad"), shadow.get("dist"), shadow.get("dir")) == (
            str(sh.blur), str(sh.distance), str(sh.direction * 60000))
        clr = shadow.find(f"{A}schemeClr")
        assert clr.get("val") == sh.slot and clr.find(f"{A}alpha").get("val") == "10000"


def test_every_panel_is_rounded_by_the_panel_radius(styled):
    panels = _shapes(styled / "paper", PANEL)
    assert len(panels) >= 4
    for where, sp in panels:
        assert _adj(sp) == ("roundRect", _want(STYLE.panel_radius, sp)), where


def test_every_number_badge_is_a_pill(styled):
    badges = [(n, sp) for n, sp in _shapes(styled / "paper", BADGE) if "".join(sp.itertext()).strip().isdigit()]
    assert len(badges) > 60
    for where, sp in badges:
        assert _adj(sp) == ("roundRect", "val 50000"), where


def test_the_own_composition_draws_a_pill_tag_and_an_eyebrow(styled):
    tags = _shapes(styled / "paper", re.compile(r"Tag \d").fullmatch)
    assert tags and all(_adj(sp) == ("roundRect", "val 50000") for _, sp in tags)
    eyebrows = _shapes(styled / "paper", re.compile(r"Eyebrow \d").fullmatch)
    assert eyebrows
    for _, sp in eyebrows:
        rpr = sp.find(f".//{A}r/{A}rPr")
        assert rpr.get("cap") == "all" and rpr.get("spc") == str(round(0.24 * 14 * 100))
        assert _color(rpr.find(f"{A}solidFill")) == _palette("paper", STYLE.eyebrow.slot)


def test_the_title_and_chapter_layouts_carry_an_eyebrow_above_the_title(styled):
    layouts = _layouts(styled / "paper")
    for name in TITLE_LAYOUTS:
        lay = layouts[name]
        eyebrow = [sp for sp in lay.iter(f"{P}sp") if (sp.find(f".//{P}ph") is not None
                                                       and sp.find(f".//{P}ph").get("idx") == EYEBROW_IDX)]
        assert len(eyebrow) == 1, name
        rpr = eyebrow[0].find(f".//{A}lvl1pPr/{A}defRPr")
        assert rpr.get("cap") == "all" and rpr.get("spc") == str(round(0.24 * 14 * 100)), name
        assert rpr.get("sz") == "1400", name
        title = next(sp for sp in lay.iter(f"{P}sp") if _ph(sp) is not None and _ph(sp).get("type") in ("title", "ctrTitle"))
        ey = eyebrow[0].find(f"{P}spPr/{A}xfrm/{A}off")
        ty = title.find(f"{P}spPr/{A}xfrm/{A}off")
        ey_h = int(eyebrow[0].find(f"{P}spPr/{A}xfrm/{A}ext").get("cy"))
        assert int(ey.get("y")) + ey_h <= int(ty.get("y")), name
    for name in ("Content", "Title Only", "Quote", "Agenda"):
        assert not [ph for ph in layouts[name].iter(f"{P}ph") if ph.get("idx") == EYEBROW_IDX], name


def test_the_design_yaml_names_the_eyebrow_placeholder_beside_the_source_line(styled):
    layouts_ = yaml.safe_load((styled / "paper" / "design.yaml").read_text(encoding="utf-8"))["layouts"]
    assert layouts_["eyebrow_idx"] == int(EYEBROW_IDX) and layouts_["source_idx"] == 13
    for kind in ("title", "chapter", "title-band", "title-accent", "chapter-band", "chapter-accent"):
        assert layouts_["types"][kind]["slots"] == [1], kind
    assert builder.layouts_yaml(serif.spec()) == builder.LAYOUTS_YAML


def test_ctx_carries_the_style_and_the_eyebrow_index():
    styled_ctx, plain_ctx = builder.Ctx(serif.spec(styled=True), "paper"), builder.Ctx(serif.spec(), "paper")
    assert styled_ctx.style.card_radius == STYLE.card_radius and styled_ctx.EYEBROW_IDX == int(EYEBROW_IDX)
    assert plain_ctx.style is None and plain_ctx.EYEBROW_IDX is None


def test_the_kit_title_and_chapter_slides_show_the_eyebrow(styled):
    index = json.loads((styled / "paper" / "library" / "index.json").read_text(encoding="utf-8"))["slides"]
    slides = _slides(styled / "paper")
    for e in index:
        if e["layout"] in TITLE_LAYOUTS:
            x = slides[f"ppt/slides/slide{e['slide']}.xml"]
            assert any(ph.get("idx") == EYEBROW_IDX for ph in x.iter(f"{P}ph")), e["name"]


def test_no_display_font_run_is_below_24_pt(styled):
    display = serif.DISPLAY
    found = 0
    for flavor in ("paper", "ink"):
        root = styled / flavor
        parts = list(_slides(root).values()) + list(_layouts(root).values())
        for x in parts:
            for latin in x.iter(f"{A}latin"):
                if latin.get("typeface") == display:
                    found += 1
                    assert int(latin.getparent().get("sz")) >= 2400
    assert found >= 12  # the six title and chapter layouts' subtitles, in both flavors


def test_the_script_subtitle_takes_its_size_slot_and_the_display_font(styled):
    layouts = _layouts(styled / "paper")
    for name in TITLE_LAYOUTS:
        sub = next(sp for sp in layouts[name].iter(f"{P}sp") if _ph(sp) is not None and _ph(sp).get("type") == "subTitle")
        rpr = sub.find(f".//{A}lvl1pPr/{A}defRPr")
        assert rpr.get("sz") == "2800" and rpr.find(f"{A}latin").get("typeface") == serif.DISPLAY, name
        on_accent = name.endswith("Accent")
        assert rpr.find(f"{A}solidFill/{A}schemeClr").get("val") == ("bg1" if on_accent else "accent1"), name


# --- a package's own compositions ---------------------------------------------------------------

def test_the_own_composition_comes_after_the_shared_ones_in_kit_and_library(styled, unstyled):
    index = json.loads((styled / "paper" / "library" / "index.json").read_text(encoding="utf-8"))
    shared = json.loads((unstyled / "library" / "index.json").read_text(encoding="utf-8"))
    assert [e["name"] for e in index["slides"]] == [e["name"] for e in shared["slides"]] + ["serif-offer-cards"]
    assert index["count"] == len(_slides(styled / "paper"))
    last = index["slides"][-1]
    assert (last["kit"], last["layout"], last["tags"]) == ("serif", "Title Only", ["content"])


def _kit_deck(ref, n, tmp_path):
    slide = {"type": "title-only", "layout": "Title Only", "claim": "A composition", "library": ref,
             "elements": [{"text": f"Text {k}", "slot": k} for k in range(1, n + 1)]}
    src, out = tmp_path / "kit.yaml", tmp_path / "kit.pptx"
    src.write_text(yaml.safe_dump({"title": "Kit", "mode": "show", "language": "en", "slides": [slide]}),
                   encoding="utf-8")
    deck.build_pptx(src, out)
    return out


def test_the_own_composition_builds_and_passes_deck_check(paper, tmp_path):
    index = json.loads(paper.file("library_index").read_text(encoding="utf-8"))["slides"]
    ref = f"serif#{index[-1]['slide']}"
    fields = deck.kit_fields(ref)
    assert len(fields) == 6
    assert deck.check_pptx(_kit_deck(ref, len(fields), tmp_path)) == []


def test_every_styled_kit_composition_builds_and_checks(paper, tmp_path):
    entries = json.loads(paper.file("library_index").read_text(encoding="utf-8"))["slides"]
    drawn = 0
    for e in entries:
        if e["layout"] != "Title Only":
            continue
        ref = f"{e['kit']}#{e['slide']}"
        assert deck.check_pptx(_kit_deck(ref, len(deck.kit_fields(ref)), tmp_path)) == [], ref
        drawn += 1
    assert drawn > 80


def _deck(tmp_path, *slides):
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump({"title": "T", "mode": "show", "language": "en", "slides": list(slides)},
                                  allow_unicode=True), encoding="utf-8")
    return src, out


def test_a_title_slide_fills_its_eyebrow_from_the_eyebrow_key_and_checks(paper, tmp_path):
    src, out = _deck(tmp_path,
                     {"type": "title", "claim": "A styled deck", "eyebrow": "Über Größe", "elements": ["Set in a script"]},
                     {"type": "chapter-band", "claim": "A chapter", "eyebrow": "Kapitel", "elements": ["What it covers"]},
                     {"type": "title", "claim": "No eyebrow", "elements": ["A subtitle"]})
    deck.build_pptx(src, out)
    assert deck.check_pptx(out) == []
    with zipfile.ZipFile(out) as z:
        first, second, third = (z.read(f"ppt/slides/slide{n}.xml").decode() for n in (1, 2, 3))
    assert "Über Größe" in first and f'idx="{EYEBROW_IDX}"' in first and "Set in a script" in first
    assert "Kapitel" in second and f'idx="{EYEBROW_IDX}"' in second
    assert f'idx="{EYEBROW_IDX}"' not in third  # an eyebrow placeholder left empty is dropped


@pytest.mark.parametrize("kind", ["title", "title-band", "title-accent", "chapter", "chapter-band", "chapter-accent"])
def test_a_two_line_title_under_an_eyebrow_fits_and_clears_the_subtitle(paper, tmp_path, kind):
    claim = "A title long enough to run onto a second line"
    src, out = _deck(tmp_path, {"type": kind, "claim": claim, "eyebrow": "Über Größe", "elements": ["What it covers"]})
    deck.build_pptx(src, out)
    assert deck.check_pptx(out) == []
    from pptx import Presentation
    slide = Presentation(str(out)).slides[0]
    by = {ph.placeholder_format.idx: ph for ph in slide.placeholders}
    title = next(ph for ph in slide.placeholders if ph.placeholder_format.type in (1, 3))  # TITLE, CENTER_TITLE
    eyebrow, sub = by[int(EYEBROW_IDX)], by[1]
    assert eyebrow.top + eyebrow.height <= title.top and title.top + title.height <= sub.top, kind


def test_on_a_band_the_eyebrow_keeps_clear_of_the_band_edge(styled):
    layouts = _layouts(styled / "paper")
    for name in ("Title Band", "Chapter Band"):
        sps = list(layouts[name].iter(f"{P}sp"))
        band = next(sp for sp in sps if _name(sp) == "Band")
        eyebrow = next(sp for sp in sps if _ph(sp) is not None and _ph(sp).get("idx") == EYEBROW_IDX)
        title = next(sp for sp in sps if _ph(sp) is not None and _ph(sp).get("type") in ("title", "ctrTitle"))
        def top(sp):
            return int(sp.find(f"{P}spPr/{A}xfrm/{A}off").get("y"))
        by, ey, ty = top(band), top(eyebrow), top(title)
        bcy, tcy = _box(band)[1], _box(title)[1]
        assert ey - by >= 120000 and by + bcy - (ty + tcy) >= 0, name


def test_the_eyebrow_is_no_element_and_no_slot(paper, tmp_path):
    src, out = _deck(tmp_path, {"type": "title", "claim": "A", "elements": ["Sub", {"text": "Kicker", "slot": 2}]})
    with pytest.raises(deck.DeckError, match="slot 2"):
        deck.build_pptx(src, out)
    src, out = _deck(tmp_path, {"type": "title", "claim": "A", "eyebrow": {"text": "Kicker", "detail": ["x"]}})
    with pytest.raises(deck.DeckError, match="eyebrow is a string"):
        deck.build_pptx(src, out)


@pytest.mark.parametrize("slide", [{"type": "content", "claim": "A", "eyebrow": "Kicker", "elements": ["Text"]},
                                   {"type": "title-only", "claim": "A", "eyebrow": "Kicker"}])
def test_an_eyebrow_on_a_layout_without_its_placeholder_is_refused_in_one_line(paper, tmp_path, slide):
    src, out = _deck(tmp_path, slide)
    with pytest.raises(deck.DeckError, match="has no eyebrow placeholder") as err:
        deck.build_pptx(src, out)
    assert "\n" not in str(err.value)


def test_an_eyebrow_in_a_package_without_one_is_refused_in_one_line(plain, tmp_path):
    src, out = _deck(tmp_path, {"type": "title", "claim": "A", "eyebrow": "Kicker", "elements": ["Sub"]})
    with pytest.raises(deck.DeckError, match="has no eyebrow placeholder"):
        deck.build_pptx(src, out)


def test_a_kit_title_slide_has_no_eyebrow_field(paper):
    entries = json.loads(paper.file("library_index").read_text(encoding="utf-8"))["slides"]
    for e in entries:
        if e["layout"] in TITLE_LAYOUTS:
            names = [f["name"] for f in deck.kit_fields(f"{e['kit']}#{e['slide']}")]
            assert "Eyebrow" not in names, (e["name"], names)


def _module(name, entries):
    mod = types.ModuleType(name)
    mod.compositions = lambda ctx: entries
    return mod


def test_an_own_composition_named_like_a_shared_one_is_refused_in_one_line(tmp_path):
    spec = serif.spec()
    spec.compositions = (_module("clash", [dict(name="numbered-3-cards", title="X", tags=["content"],
                                                layout="Title Only", kind="basic", draw=lambda s, c: None)]),)
    with pytest.raises(ValueError, match="numbered-3-cards") as err:
        builder.build_flavor(tmp_path / "paper", spec, "paper")
    assert "\n" not in str(err.value) and "clash" in str(err.value)


def test_an_own_composition_that_breaks_the_contract_is_refused(tmp_path):
    spec = serif.spec()
    spec.compositions = (_module("bad", [dict(name="x", title="X", tags=["unheard-of"], layout="Title Only",
                                              kind="basic", draw=lambda s, c: None)]),)
    with pytest.raises(ValueError, match="allowed list"):
        builder.build_flavor(tmp_path / "paper", spec, "paper")


def test_an_own_composition_module_without_compositions_is_refused():
    spec = serif.spec()
    spec.compositions = (types.ModuleType("empty"),)
    with pytest.raises(ValueError, match="empty"):
        spec.check()


# --- the page templates ---------------------------------------------------------------------------

def _doc(root, part="word/styles.xml"):
    return zipfile.ZipFile(root / "doc-template.docx").read(part).decode()


def _style(styles, style_id):
    m = re.search(rf'<w:style [^>]*w:styleId="{style_id}".*?</w:style>', styles, re.S)
    return m.group(0) if m else None


def _hex(flavor, role):
    fl = serif.spec(styled=True).flavor(flavor)
    return fl.palette.get(fl.page[role], fl.page[role]).lstrip("#").upper()


def test_the_doc_template_gains_the_eyebrow_and_script_styles(styled):
    styles = _doc(styled / "paper")
    eyebrow = _style(styles, "Eyebrow")
    assert eyebrow and "<w:caps/>" in eyebrow and f'w:color w:val="{_hex("paper", "eyebrow")}"' in eyebrow
    assert re.search(r'<w:spacing w:val="(\d+)"/>', eyebrow).group(1) == str(round(0.24 * 10 * 20))
    script = _style(styles, "Scriptsubtitle")
    assert script and f'w:ascii="{serif.DISPLAY}"' in script and f'w:color w:val="{_hex("paper", "script")}"' in script
    assert '<w:sz w:val="48"/>' in script


def test_the_doc_table_takes_the_head_fill_and_the_border(styled):
    table = _style(_doc(styled / "paper"), "SerifTable")
    head = re.search(r'<w:tblStylePr w:type="firstRow">.*?</w:tblStylePr>', table, re.S).group(0)
    assert f'w:fill="{_hex("paper", "table_head")}"' in head
    borders = re.search(r"<w:tblBorders>(.*?)</w:tblBorders>", table, re.S).group(1)
    assert set(re.findall(r'w:color="(\w+)"', borders)) == {_hex("paper", "table_border")}
    assert {"top", "left", "bottom", "right", "insideH", "insideV"} <= set(re.findall(r"<w:(\w+) w:val", borders))


def test_the_doc_header_is_a_band_with_the_mark(styled):
    with zipfile.ZipFile(styled / "paper" / "doc-template.docx") as z:
        headers = [n for n in z.namelist() if re.fullmatch(r"word/header\d+\.xml", n)]
        assert headers
        header = z.read(headers[0]).decode()
        assert f'w:fill="{_hex("paper", "header_band")}"' in header and "<w:drawing>" in header
        assert any(n.startswith("word/media/") for n in z.namelist())
        document = z.read("word/document.xml").decode()
    # the shading starts at the page's top edge: no header distance, and no paragraph spacing, which a renderer
    # leaves unshaded; the band's height comes from borders in its own color, which the shading fills
    assert 'w:header="0"' in document
    band = re.search(r"<w:pPr>.*?</w:pPr>", header, re.S).group(0)
    spacing = re.search(r"<w:spacing [^>]*/>", band).group(0)
    assert 'w:before="0"' in spacing and 'w:after="0"' in spacing
    for edge in ("top", "bottom"):
        border = re.search(rf"<w:{edge} [^>]*/>", band).group(0)
        assert f'w:color="{_hex("paper", "header_band")}"' in border and int(re.search(r'w:space="(\d+)"', border).group(1)) > 0


def test_the_sheet_head_row_takes_the_head_fill(styled):
    sheet = zipfile.ZipFile(styled / "paper" / "sheet-template.xltx").read("xl/styles.xml").decode()
    assert f'rgb="00{_hex("paper", "table_head")}"' in sheet or _hex("paper", "table_head") in sheet


def test_a_styled_rebuild_gives_the_same_files(styled, tmp_path):
    again = serif.build(tmp_path / "out", styled=True, mark=_mark(tmp_path / "mark.png"))
    for flavor in ("paper", "ink"):
        a, b = styled / flavor, again / flavor
        files = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
        assert files == sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
        for f in files:
            assert (a / f).read_bytes() == (b / f).read_bytes(), f


# --- without a style ----------------------------------------------------------------------------

def test_without_a_style_no_hook_shows(unstyled):
    with zipfile.ZipFile(unstyled / "kits" / "serif.pptx") as z:
        kit = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/slides/slide"))
    assert "outerShdw" not in kit and 'cap="all"' not in kit and 'fmla="val' not in kit
    with zipfile.ZipFile(unstyled / "master.pptx") as z:
        master = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/slideLayouts/"))
    assert f'idx="{EYEBROW_IDX}"' not in master and 'cap="all"' not in master
    styles = _doc(unstyled)
    assert _style(styles, "Eyebrow") is None and _style(styles, "Scriptsubtitle") is None
    with zipfile.ZipFile(unstyled / "doc-template.docx") as z:
        assert not [n for n in z.namelist() if re.fullmatch(r"word/header\d+\.xml", n)]
    types_ = yaml.safe_load((unstyled / "design.yaml").read_text(encoding="utf-8"))["layouts"]["types"]
    assert types_["title"]["slots"] == [1]
    assert "eyebrow_idx" not in yaml.safe_load((unstyled / "design.yaml").read_text(encoding="utf-8"))["layouts"]
