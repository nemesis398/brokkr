"""A package's logo (Flavor.logo), its own layouts (Spec.layouts), a drawing that draws the logo itself
(ctx.logo) and the pill check of `deck check`, driven by the serif fixture with a logo drawn here: a disc and a
bar, dark for light grounds and white for dark ones; on the accent the image follows the text there."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

from brokkr import builder, deck
from brokkr.builder import master as master_mod
from brokkr.package import load

pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
spec_file = importlib.util.spec_from_file_location("serif_build_logo", REPO / "tests" / "fixtures" / "serif" / "build.py")
serif = importlib.util.module_from_spec(spec_file)
sys.dont_write_bytecode = True
spec_file.loader.exec_module(serif)

W, M = builder.W, builder.M
WIDTH = 900000  # the fixture logo's width, EMU; its PNG is twice as wide as high
ACCENT_LAYOUTS = {"Title Accent", "Chapter Accent", "Quote Accent", "Quote Band", "Cover"}
TEXT_KINDS = {"title", "ctrTitle", "body", "subTitle", "obj"}


def _draw(path, ink, size=(240, 120)):
    """A generic logo: a ring in INK on a clear ground, cut by a clear bar."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = size
    d.ellipse((0, 0, w - 1, h - 1), fill=ink)
    d.ellipse((w // 5, h // 5, w - 1 - w // 5, h - 1 - h // 5), fill=(0, 0, 0, 0))
    d.rectangle((0, 2 * h // 5, w - 1, 3 * h // 5), fill=(0, 0, 0, 0))
    im.save(path)
    return path


def _logo(tmp, width=WIDTH, size=(240, 120)):
    return builder.Logo(on_light=_draw(tmp / "logo-dark.png", (38, 36, 44, 255), size),
                        on_dark=_draw(tmp / "logo-white.png", (255, 255, 255, 255), size), width=width)


@pytest.fixture(scope="module")
def logo(tmp_path_factory):
    return _logo(tmp_path_factory.mktemp("logo"))


@pytest.fixture(scope="module")
def branded(tmp_path_factory, logo):
    return serif.build(tmp_path_factory.mktemp("branded") / "out", styled=True, logo=logo)


@pytest.fixture
def paper(branded, plain):
    package = load(branded / "paper")
    deck.use(package)
    yield package
    deck.use(plain)


def _box(shape):
    return (shape.left, shape.top, shape.width, shape.height)


def _logos(owner):
    return [s for s in owner.shapes if s.shape_type is not None and s.name == "Logo" and hasattr(s, "image")]


def _kind(shape):
    ph = shape._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}ph")
    return None if ph is None else ph.get("type", "obj")


def _overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _master(root):
    return Presentation(root / "master.pptx").slide_masters[0]


# --- the spec ------------------------------------------------------------------------------------

def test_a_logo_and_own_layouts_are_off_by_default():
    spec = serif.spec()
    assert spec.layouts == () and all(fl.logo is None for fl in spec.flavors)


def test_a_missing_logo_file_is_refused(tmp_path, logo):
    bad = builder.Logo(on_light=tmp_path / "gone.png", on_dark=logo.on_dark, width=WIDTH)
    with pytest.raises(ValueError, match="logo"):
        serif.spec(styled=True, logo=bad).check()


@pytest.mark.parametrize("width", [0, -5, 1.5, True])
def test_a_logo_width_that_is_no_positive_emu_is_refused(logo, width):
    with pytest.raises(ValueError, match="logo.width"):
        serif.spec(styled=True, logo=builder.Logo(logo.on_light, logo.on_dark, width)).check()


def test_a_logo_that_reaches_below_the_title_rule_is_refused(tmp_path):
    tall = _logo(tmp_path, size=(60, 240))
    with pytest.raises(ValueError, match="title rule"):
        serif.spec(styled=True, logo=tall).check()


@pytest.mark.parametrize("key", ["on_light", "on_dark"])
def test_a_logo_image_that_is_no_image_is_refused(tmp_path, logo, key):
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"no picture here")
    bad = builder.Logo(**{"on_light": logo.on_light, "on_dark": logo.on_dark, "width": WIDTH, key: broken})
    with pytest.raises(ValueError, match=f"logo.{key}"):
        serif.spec(styled=True, logo=bad).check()


def test_two_logo_images_more_than_one_percent_apart_in_aspect_are_refused(tmp_path, logo):
    near = builder.Logo(logo.on_light, _draw(tmp_path / "near.png", (255, 255, 255, 255), (240, 121)), WIDTH)
    serif.spec(styled=True, logo=near).check()  # 0.8 % apart
    far = builder.Logo(logo.on_light, _draw(tmp_path / "far.png", (255, 255, 255, 255), (240, 123)), WIDTH)
    with pytest.raises(ValueError, match="aspect"):
        serif.spec(styled=True, logo=far).check()  # 2.5 % apart


def test_a_logo_that_ends_on_the_top_of_a_band_is_taken_and_one_past_it_refused(tmp_path):
    # Twice as high as wide: at 460000 EMU it ends 920000 below its top, 380000, on Title Band's band, 1300000.
    spec = serif.spec(styled=True, logo=_logo(tmp_path, width=460000, size=(120, 240)))
    spec.check()
    spec = serif.spec(styled=True, logo=_logo(tmp_path, width=461000, size=(120, 240)))
    with pytest.raises(ValueError, match=r"'Title Band'.*1300000") as e:
        spec.check()
    assert "\n" not in str(e.value)


def test_a_logo_that_leaves_a_title_half_its_width_is_taken_and_one_that_leaves_less_refused(tmp_path):
    # Image Left's title starts at 5900000 and ends on the right margin, 5692000 wide; the logo's gap, 200000,
    # and a logo 2646000 wide leave it 2846000, half of it.
    spec = serif.spec(styled=True, logo=_logo(tmp_path, width=2646000, size=(480, 60)))
    spec.check()
    spec = serif.spec(styled=True, logo=_logo(tmp_path, width=2648000, size=(480, 60)))
    with pytest.raises(ValueError, match=r"'Image Left'.*2844000.*5692000") as e:
        spec.check()
    assert "\n" not in str(e.value)


@pytest.mark.parametrize("layout, word", [
    (builder.Layout(name="Title"), "brokkr's own"),
    (builder.Layout(name="Cover", ground="dark"), "ground"),
    (builder.Layout(name="Cover", furniture=("date",)), "furniture"),
    (builder.Layout(name="Cover", color="nowhere"), "nowhere"),
    (builder.Layout(name="Cover <x>"), "name"),
    (builder.Layout(name="Cover", type="title"), "type"),
])
def test_an_own_layout_that_breaks_the_contract_is_refused_in_one_line(logo, layout, word):
    spec = serif.spec(styled=True, logo=logo)
    spec.layouts = (layout,)
    with pytest.raises(ValueError, match=word) as e:
        spec.check()
    assert "\n" not in str(e.value)


def test_two_own_layouts_of_one_name_are_refused(logo):
    spec = serif.spec(styled=True, logo=logo)
    spec.layouts = (builder.Layout(name="Cover"), builder.Layout(name="Cover"))
    with pytest.raises(ValueError, match="twice"):
        spec.check()


# --- the logo on the master and every layout -----------------------------------------------------

@pytest.mark.parametrize("flavor", ["paper", "ink"])
def test_the_master_and_every_layout_carry_the_logo_top_right_inside_the_margin(branded, logo, flavor):
    m = _master(branded / flavor)
    want = (W - M - WIDTH, master_mod.LOGO_TOP, WIDTH, WIDTH // 2)
    owners = [m, *m.slide_layouts]
    for owner in owners:
        found = _logos(owner)
        assert len(found) == 1, getattr(owner, "name", "master")
        assert _box(found[0]) == want, owner.name
    assert len(owners) == 1 + 24 + 1


@pytest.mark.parametrize("flavor", ["paper", "ink"])
def test_a_layout_takes_the_logo_of_its_ground(branded, logo, flavor):
    m = _master(branded / flavor)
    light, dark = Path(logo.on_light).read_bytes(), Path(logo.on_dark).read_bytes()
    on_ground = dark if flavor == "ink" else light
    assert _logos(m)[0].image.blob == on_ground
    on_accent = light if flavor == "ink" else dark  # the accent's text is bg1: dark on ink's light accent
    for layout in m.slide_layouts:
        want = on_accent if layout.name in ACCENT_LAYOUTS else on_ground
        assert _logos(layout)[0].image.blob == want, layout.name


@pytest.mark.parametrize("dark, on, want", [
    (False, "ground", "on_light"), (True, "ground", "on_dark"),
    (False, "accent", "on_dark"), (True, "accent", "on_light"),
    (False, "light", "on_light"), (True, "light", "on_light"),
    (False, "dark", "on_dark"), (True, "dark", "on_dark"),
])
def test_the_logos_image_follows_the_text_on_its_ground(dark, on, want):
    assert master_mod.logo_key(dark, on) == want


@pytest.mark.parametrize("flavor", ["paper", "ink"])
def test_ctx_logo_takes_a_light_or_a_dark_ground_for_a_photo(logo, flavor):
    ctx = builder.Ctx(serif.spec(styled=True, logo=logo), flavor)
    assert 'r:embed="brokkr-logo-on_light"' in ctx.logo(on="light")
    assert 'r:embed="brokkr-logo-on_dark"' in ctx.logo(on="dark")


@pytest.mark.parametrize("flavor", ["paper", "ink"])
def test_no_text_box_of_any_layout_runs_under_the_logo(branded, flavor):
    m = _master(branded / flavor)
    for owner in [m, *m.slide_layouts]:
        x, y, cx, cy = _box(_logos(owner)[0])
        clear = (x - master_mod.LOGO_GAP, y, cx + master_mod.LOGO_GAP, cy)
        for shape in owner.placeholders:
            if _kind(shape) in TEXT_KINDS:
                assert not _overlap(_box(shape), clear), (getattr(owner, "name", "master"), shape.name)


def test_a_title_box_beside_the_logo_ends_left_of_it(branded):
    layouts = {l.name: l for l in _master(branded / "paper").slide_layouts}
    title = next(p for p in layouts["Content"].placeholders if _kind(p) == "title")
    assert title.left == M and title.left + title.width == W - M - WIDTH - master_mod.LOGO_GAP


def test_without_a_logo_no_layout_carries_a_picture(tmp_path):
    root = builder.build_flavor(tmp_path / "paper", serif.spec(styled=True), "paper")
    m = _master(root)
    assert not any(_logos(o) for o in [m, *m.slide_layouts])


# --- the package's own layouts -------------------------------------------------------------------

def test_an_own_layout_joins_the_master_after_brokkrs_on_its_ground(branded):
    m = _master(branded / "paper")
    names = [l.name for l in m.slide_layouts]
    assert names[-1] == "Cover" and len(names) == 25
    cover = m.slide_layouts[-1]
    ground = next(s for s in cover.shapes if s.name == "Ground")
    assert _box(ground) == (0, 0, W, builder.H)
    assert ground.fill.fore_color.theme_color is not None


def test_an_own_layout_carries_only_its_furniture_in_its_color(branded):
    for flavor in ("paper", "ink"):
        cover = _master(branded / flavor).slide_layouts[-1]
        kinds = [_kind(p) for p in cover.placeholders]
        assert kinds == ["sldNum"], kinds
        xml = cover.placeholders[0]._element.xml
        assert f'<a:srgbClr val="{serif.COLORS[flavor]["theme"]["bg1"][1:].upper()}"/>' in xml


def test_an_own_layout_is_registered_in_design_yaml_and_the_tokens(branded):
    for flavor in ("paper", "ink"):
        root = branded / flavor
        design = yaml.safe_load((root / "design.yaml").read_text(encoding="utf-8"))
        assert design["layouts"]["types"]["cover"] == {"name": "Cover", "slots": []}
        tokens = json.loads((root / "tokens.json").read_text(encoding="utf-8"))
        assert "Cover" in [l["name"] for l in tokens["layouts"]]
        load(root)


def test_without_own_layouts_the_layouts_yaml_is_what_it_was():
    assert builder.layouts_yaml(serif.spec()) == builder.LAYOUTS_YAML


# --- a drawing that draws the logo itself ---------------------------------------------------------

def test_ctx_logo_draws_nothing_without_a_logo_and_refuses_an_unknown_ground(logo):
    assert builder.Ctx(serif.spec(styled=True), "paper").logo(on="accent") == ""
    with pytest.raises(ValueError, match="ground"):
        builder.Ctx(serif.spec(styled=True, logo=logo), "paper").logo(on="photo")


def test_the_cover_draws_the_logo_on_top_in_the_masters_spot(branded, logo):
    for flavor in ("paper", "ink"):
        prs = Presentation(branded / flavor / "kits" / "serif.pptx")
        slide = prs.slides[-1]
        assert slide.slide_layout.name == "Cover"
        drawn = [s for s in slide.shapes if s.name != "Note 1"]
        assert drawn[-1].name == "Logo"
        assert _box(drawn[-1]) == _box(_logos(_master(branded / flavor))[0])
        want = logo.on_light if flavor == "ink" else logo.on_dark  # the image the accent's text asks for
        assert drawn[-1].image.blob == Path(want).read_bytes()


# --- decks on the logo, the own layout and the cover ----------------------------------------------

def _deck(tmp_path, *slides):
    src, out = tmp_path / "deck.yaml", tmp_path / "deck.pptx"
    src.write_text(yaml.safe_dump({"title": "T", "mode": "show", "language": "en", "slides": list(slides)},
                                  allow_unicode=True), encoding="utf-8")
    deck.build_pptx(src, out)
    return out


def _ref(package, name):
    entries = json.loads(package.file("library_index").read_text(encoding="utf-8"))["slides"]
    e = next(e for e in entries if e["name"] == name)
    return f"{e['kit']}#{e['slide']}"


def test_a_deck_on_the_logo_layouts_and_the_cover_checks(paper, tmp_path):
    out = _deck(tmp_path,
                {"type": "title-accent", "claim": "A branded deck", "elements": ["On the accent"]},
                {"type": "content", "claim": "A content slide under the logo", "elements": ["One point", "Another"]},
                {"type": "cover", "library": _ref(paper, "serif-cover"),
                 "elements": ["A line on the cover"]})
    assert deck.check_pptx(out) == []
    prs = Presentation(out)
    assert [s.slide_layout.name for s in prs.slides] == ["Title Accent", "Content", "Cover"]
    assert [s.name for s in prs.slides[2].shapes if s.name == "Logo"] == ["Logo"]


def _photo_slides(tmp_path):
    from PIL import Image
    Image.new("RGB", (400, 300), (90, 120, 150)).save(tmp_path / "photo.png")
    return ({"type": "image-right", "layout": "Image Right", "claim": "A photo on the right", "elements": ["One point"],
             "picture": "photo.png"},
            {"type": "image-full", "layout": "Image Full", "claim": "A photo over the top", "picture": "photo.png"},
            {"type": "image-left", "layout": "Image Left", "claim": "A photo on the left", "elements": ["One point"],
             "picture": "photo.png"})


def test_a_picture_that_reaches_the_logos_corner_gets_the_dark_ground_logo_on_top(paper, logo, tmp_path):
    out = _deck(tmp_path, *_photo_slides(tmp_path))
    assert deck.check_pptx(out) == []
    prs = Presentation(out)
    spot = _box(_logos(prs.slide_masters[0])[0])
    right, full, left = prs.slides
    for slide in (right, full):
        shapes = list(slide.shapes)
        pictures = [k for k, s in enumerate(shapes) if s.is_placeholder and _kind(s) == "pic"]
        drawn = [k for k, s in enumerate(shapes) if s.name == "Logo"]
        assert len(pictures) == 1 and len(drawn) == 1, slide.slide_layout.name
        assert drawn[0] > pictures[0]
        assert _box(shapes[drawn[0]]) == spot
        assert shapes[drawn[0]].image.blob == Path(logo.on_dark).read_bytes()
    assert not [s for s in left.shapes if s.name == "Logo"]  # its picture stays clear of the corner


@pytest.fixture
def bare(tmp_path_factory, plain):
    package = load(serif.build(tmp_path_factory.mktemp("bare") / "out", styled=True) / "paper")
    deck.use(package)
    yield package
    deck.use(plain)


def test_without_a_logo_a_picture_gets_no_logo(bare, tmp_path):
    prs = Presentation(_deck(tmp_path, *_photo_slides(tmp_path)))
    assert not [s for slide in prs.slides for s in slide.shapes if s.name == "Logo"]


def _on_top(slide):
    shapes = list(slide.shapes)
    furniture = [i for i, s in enumerate(shapes) if s.is_placeholder and _kind(s) in ("sldNum", "ftr", "dt")]
    drawing = [i for i, s in enumerate(shapes) if not s.is_placeholder]
    return furniture, drawing


def test_a_slides_footer_and_number_sit_on_top_of_the_kit_drawing(paper, tmp_path):
    cover = {"type": "cover", "library": _ref(paper, "serif-cover"), "elements": ["A line on the cover"]}
    ref = _ref(paper, "serif-offer-cards")
    offer = {"type": "title-only", "layout": "Title Only", "claim": "Two offers", "library": ref,
             "elements": [{"text": f"Text {f['n']}", "slot": f["n"]} for f in deck.kit_fields(ref)]}
    for slide in Presentation(_deck(tmp_path, cover, offer)).slides:
        furniture, drawing = _on_top(slide)
        assert furniture and drawing
        assert min(furniture) > max(drawing)
    assert len(furniture) == 2  # the Title Only slide: footer and number


# --- the pill check ------------------------------------------------------------------------------

def _offer(paper, tmp_path, tag):
    ref = _ref(paper, "serif-offer-cards")
    fields = deck.kit_fields(ref)
    texts = [tag if f["name"].startswith("Tag") else f"Text {f['n']}" for f in fields]
    slide = {"type": "title-only", "layout": "Title Only", "claim": "Two offers", "library": ref,
             "elements": [{"text": t, "slot": k} for k, t in enumerate(texts, 1)]}
    return _deck(tmp_path, slide)


def test_a_tag_that_fits_its_pill_checks(paper, tmp_path):
    assert deck.check_pptx(_offer(paper, tmp_path, "New")) == []


def test_a_tag_that_wraps_in_its_pill_is_refused(paper, tmp_path):
    with pytest.raises(deck.DeckError, match="the text in 'Tag 1' wraps in its pill"):
        _offer(paper, tmp_path, "Booked out for the whole season")


def test_a_tag_that_fits_its_box_but_not_the_pills_straight_part_is_refused(paper, tmp_path):
    # The box is 1600000 EMU wide; a pill's text stays off its round ends, so a text that a square box of the
    # same width would hold on one line wraps in the pill.
    assert not deck.pill_text_fits_width("MMMMMMMMM", 14.0, 1600000, 400000)
    assert deck.pill_text_fits_width("New", 14.0, 1600000, 400000)


def _drawn(xml):
    from pptx.oxml import parse_xml
    from brokkr.builder.shapes import NS
    return parse_xml(f"<p:spTree {NS}>{xml}</p:spTree>")[0]


def test_the_pill_check_takes_tags_and_badges_never_a_card_rounded_as_far(logo):
    import dataclasses
    from brokkr.builder import shapes
    style = dataclasses.replace(serif.spec(styled=True).style, card_radius=200000, panel_radius=200000, pills=True)
    box, words = (0, 0, 3000000, 400000), [("A card's first line", 1400, False, "tx1"), ("and its second", 1400)]
    card = _drawn(shapes.card(5, "Sheet", box, style, paras=words))  # a short wide card, its radius half its height
    panel = _drawn(shapes.panel(6, "Band", box, style, paras=words))
    assert 'fmla="val 50000"' in shapes.card(5, "Sheet", box, style)  # as round as a pill
    assert not deck._is_pill(card) and not deck._is_pill(panel)
    assert deck._is_pill(_drawn(shapes.tag(7, "Tag", (0, 0, 1600000, 400000), style, paras=words)))
    assert deck._is_pill(_drawn(shapes.badge(8, "Badge", (0, 0, 800000, 400000), style, paras=words)))
