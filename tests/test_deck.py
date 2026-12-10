"""deck.yaml to pptx on a package's own layouts, proven on the plain fixture package."""
import json
import os
import re
import shutil
import zipfile

import pytest
import yaml

from brokkr import deck

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402


def layout_names():
    return {l["name"] for l in deck.tokens()["layouts"]}


BASE = {
    "title": "Test deck",
    "mode": "show",
    "language": "en",
    "slides": [
        {"type": "title", "claim": "A test deck", "elements": ["Subtitle"]},
        {"type": "agenda", "claim": "Agenda",
         "elements": ["Where we stand", {"text": "Target picture", "detail": "What changes"}, "Way"]},
        {"type": "content", "claim": "A content slide with a short claim",
         "elements": ["First point", {"text": "Sub point", "level": 2}, "Second point"],
         "notes": "The speaker talks here.", "source": "Source: test"},
        {"type": "two-content", "claim": "Two columns compared",
         "elements": ["Left", {"text": "Right", "slot": 2}], "transition": "morph"},
        {"type": "quote", "claim": "Voices", "elements": ["A short quote.", {"text": "Someone", "slot": 2}]},
    ],
}


def write_deck(tmp_path, data):
    p = tmp_path / "deck.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return p


@pytest.fixture
def built(tmp_path):
    out = tmp_path / "out.pptx"
    deck.build_pptx(write_deck(tmp_path, BASE), out)
    return out


def tamper(pptx_path, n, old, new):
    """Rewrite slide n's XML in place, as a hand edit after the build would."""
    tmp = pptx_path.with_suffix(".tmp")
    with zipfile.ZipFile(pptx_path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == f"ppt/slides/slide{n}.xml":
                text = data.decode()
                assert old in text, old
                data = text.replace(old, new, 1).encode()
            zout.writestr(item, data)
    tmp.replace(pptx_path)


def slide_xml(pptx_path, n):
    with zipfile.ZipFile(pptx_path) as z:
        return z.read(f"ppt/slides/slide{n}.xml").decode()


def test_every_slide_uses_a_master_layout(built):
    prs = Presentation(built)
    assert len(prs.slides) == len(BASE["slides"])  # the master's own example slides are gone
    master_layouts = list(prs.slide_masters[0].slide_layouts)
    assert len(master_layouts) == len(deck.tokens()["layouts"])
    for s in prs.slides:
        assert s.slide_layout in master_layouts
        assert s.slide_layout.name in layout_names()
    names = [s.slide_layout.name for s in prs.slides]
    assert names[:3] == ["Title", "Agenda", "Content"]


def test_unknown_layout_is_refused(tmp_path):
    data = dict(BASE, slides=[{"type": "content", "layout": "Eigenes Layout", "claim": "X", "elements": ["a"]}])
    with pytest.raises(deck.DeckError, match="layout"):
        deck.build_pptx(write_deck(tmp_path, data), tmp_path / "o.pptx")


def test_no_run_below_its_placeholders_size(built):
    assert deck.check_pptx(built) == []
    # The builder sets no size at all; every size comes from the layout and the master.
    for n in range(1, len(BASE["slides"]) + 1):
        assert not re.search(r"<a:(rPr|defRPr|endParaRPr)\b[^>]*\bsz=", slide_xml(built, n))
    tamper(built, 3, '<a:rPr lang="en-US"', '<a:rPr lang="en-US" sz="1000"')
    problems = deck.check_pptx(built)
    assert any("below" in p and "slide 3" in p for p in problems), problems


def test_shrink_on_overflow_is_refused(built):
    tamper(built, 3, "<a:bodyPr/>", '<a:bodyPr><a:normAutofit fontScale="77500"/></a:bodyPr>')
    problems = deck.check_pptx(built)
    assert any("fontScale" in p for p in problems), problems


def test_a_size_in_the_source_is_refused(tmp_path):
    data = dict(BASE, slides=[{"type": "content", "claim": "X", "elements": [{"text": "a", "size": 12}]}])
    with pytest.raises(deck.DeckError, match="size"):
        deck.build_pptx(write_deck(tmp_path, data), tmp_path / "o.pptx")


def test_every_color_comes_from_the_tokens(built):
    allowed = deck.token_colors()
    assert {"14213D", "2B6CB0", "C3DAF0"} <= allowed
    for n in range(1, len(BASE["slides"]) + 1):
        xml = slide_xml(built, n)
        assert set(re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', xml)) <= allowed
        assert not re.search(r"<a:(sysClr|prstClr|scrgbClr|hslClr)\b", xml)
    assert deck.check_pptx(built) == []
    tamper(built, 3, "<p:spPr/>", '<p:spPr><a:solidFill><a:srgbClr val="FF0000"/></a:solidFill></p:spPr>')
    problems = deck.check_pptx(built)
    assert any("FF0000" in p for p in problems), problems


def test_more_than_seven_elements_is_refused(tmp_path):
    data = dict(BASE, slides=[{"type": "content", "claim": "Too many", "elements": [f"Point {i}" for i in range(8)]}])
    out = tmp_path / "o.pptx"
    with pytest.raises(deck.DeckError, match="more than 7"):
        deck.build_pptx(write_deck(tmp_path, data), out)
    assert not out.exists()


def test_seven_elements_are_fine(tmp_path):
    data = dict(BASE, slides=[{"type": "content", "claim": "Exactly seven", "elements": [f"Point {i}" for i in range(7)]}])
    deck.build_pptx(write_deck(tmp_path, data), tmp_path / "o.pptx")


def test_text_that_does_not_fit_is_refused_not_shrunk(tmp_path):
    long = "This sentence is far too long for one slide and goes on and on and on. " * 30
    data = dict(BASE, slides=[{"type": "content", "claim": "Too long", "elements": [long]}])
    with pytest.raises(deck.DeckError, match="shorten"):
        deck.build_pptx(write_deck(tmp_path, data), tmp_path / "o.pptx")


def test_speaker_notes_land_in_the_notes_page(built):
    prs = Presentation(built)
    s = prs.slides[2]
    assert s.has_notes_slide
    assert s.notes_slide.notes_text_frame.text == "The speaker talks here."
    assert not prs.slides[3].has_notes_slide or prs.slides[3].notes_slide.notes_text_frame.text == ""


def test_content_lands_in_the_placeholders(built):
    prs = Presentation(built)
    title, agenda, content, two, quote = prs.slides
    assert title.shapes.title.text == "A test deck"
    texts = {ph.placeholder_format.idx: ph.text_frame.text for ph in content.placeholders}
    assert texts[0] == "A content slide with a short claim"
    assert texts[10] == "First point\nSub point\nSecond point"
    assert texts[13] == "Source: test"
    body = next(ph for ph in content.placeholders if ph.placeholder_format.idx == 10)
    assert [p.level for p in body.text_frame.paragraphs] == [0, 1, 0]
    two_t = {ph.placeholder_format.idx: ph.text_frame.text for ph in two.placeholders}
    assert two_t[1] == "Left" and two_t[2] == "Right" and 13 not in two_t  # unused source line removed
    ag = [ph.text_frame.text for ph in agenda.placeholders if ph.placeholder_format.idx != 0]
    assert "01" in ag and "02" in ag and "03" in ag and "04" not in ag
    assert "Target picture\nWhat changes" in ag
    # footer and slide number come from the layout's own placeholders
    kinds = {str(ph.placeholder_format.type).split()[0] for ph in content.placeholders}
    assert any("FOOTER" in k for k in kinds) and any("SLIDE_NUMBER" in k for k in kinds)


def test_morph_is_written_where_asked(built):
    assert "<p159:morph" in slide_xml(built, 4)
    assert "morph" not in slide_xml(built, 3)


def test_library_reference_must_exist():
    with pytest.raises(deck.DeckError, match="library"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X", "elements": ["a"],
                                          "library": "no-kit#1"}]})
    entry = next(iter(deck.library().values()))
    deck.validate({**BASE, "slides": [{"type": "content", "claim": "X", "elements": ["a"],
                                      "library": f"{entry['kit']}#{entry['slide']}"}]})


def test_mode_and_language_are_checked():
    with pytest.raises(deck.DeckError, match="mode"):
        deck.validate({**BASE, "mode": "loud"})
    with pytest.raises(deck.DeckError, match="language"):
        deck.validate({**BASE, "language": "fr"})


@pytest.mark.skipif(not (shutil.which("podman") and shutil.which("pdftoppm") and deck.morph_test.BUILDER_DIR.exists()),
                    reason="render needs podman, pdftoppm and the Document Builder (BROKKR_BUILDER_DIR)")
def test_render_gives_one_png_per_slide(built, tmp_path):
    pngs = deck.render(built, tmp_path / "png")
    assert len(pngs) == len(BASE["slides"])
    assert all(p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" for p in pngs)


# --- fix round 1 ----------------------------------------------------------------

TEXT_FIELDS = [
    lambda c: {**BASE, "title": f"Deck{c}title"},
    lambda c: {**BASE, "footer": f"Foot{c}er"},
    lambda c: {**BASE, "slides": [{"type": "content", "claim": f"Claim{c}two", "elements": ["a"]}]},
    lambda c: {**BASE, "slides": [{"type": "content", "claim": "X", "elements": [f"a{c}b"]}]},
    lambda c: {**BASE, "slides": [{"type": "content", "claim": "X", "elements": [{"text": "a", "detail": f"d{c}e"}]}]},
    lambda c: {**BASE, "slides": [{"type": "content", "claim": "X", "elements": ["a"], "notes": f"n{c}m"}]},
    lambda c: {**BASE, "slides": [{"type": "content", "claim": "X", "elements": ["a"], "source": f"Source{c}x"}]},
]


@pytest.mark.parametrize("char", ["\n", "\v", "\t", "\r", "\x07", "\x7f", "\x85"])
@pytest.mark.parametrize("field", range(len(TEXT_FIELDS)))
def test_control_characters_are_refused(field, char):
    with pytest.raises(deck.DeckError, match="control character"):
        deck.validate(TEXT_FIELDS[field](char))


def test_a_newline_ladder_is_refused():
    data = {**BASE, "slides": [{"type": "content", "claim": "X", "elements": ["a\n" * 40 + "b"]}]}
    with pytest.raises(deck.DeckError, match="control character"):
        deck.validate(data)


def test_line_breaks_count_as_lines():
    assert deck._lines("a\vb\vc", 18, 500) == 3
    assert deck._lines("a\nb", 18, 500) == 2


def test_a_growing_box_past_the_footer_is_refused(tmp_path):
    long = "A chapter with a rather long subtitle that keeps on going"
    data = dict(BASE, slides=[{"type": "chapter", "claim": "Chapter", "elements": [long] * 7}])
    out = tmp_path / "o.pptx"
    with pytest.raises(deck.DeckError, match="shorten"):
        deck.build_pptx(write_deck(tmp_path, data), out)
    assert not out.exists()


def test_a_short_chapter_line_is_fine(tmp_path):
    data = dict(BASE, slides=[{"type": "chapter", "claim": "Chapter", "elements": ["Short subtitle"]}])
    deck.build_pptx(write_deck(tmp_path, data), tmp_path / "o.pptx")


GROUP = ('<p:grpSp><p:nvGrpSpPr><p:cNvPr id="90" name="Group"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
         '<p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id="91" name="Small"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
         '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="600"/>'
         '<a:t>tiny</a:t></a:r></a:p></p:txBody></p:sp></p:grpSp></p:spTree>')
TABLE = ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="92" name="Table"/><p:cNvGraphicFramePr/><p:nvPr/>'
         '</p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="1000000" cy="300000"/></p:xfrm>'
         '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl>'
         '<a:tblGrid><a:gridCol w="1000000"/></a:tblGrid><a:tr h="300000"><a:tc><a:txBody><a:bodyPr/>'
         '<a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="600"/><a:t>tiny</a:t></a:r></a:p></a:txBody>'
         '<a:tcPr/></a:tc></a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame></p:spTree>')


@pytest.mark.parametrize("shape", [GROUP, TABLE], ids=["group", "table"])
def test_small_text_inside_groups_and_tables_is_found(built, shape):
    tamper(built, 3, "</p:spTree>", shape)
    problems = deck.check_pptx(built)
    assert any("outside a placeholder" in p for p in problems), problems
    assert any("6 pt" in p and "below" in p for p in problems), problems


def test_an_undefined_level_falls_back_to_the_nearest_defined_one(built):
    tamper(built, 3, '<a:p><a:r><a:rPr lang="en-US"/><a:t>A content',
           '<a:p><a:pPr lvl="1"/><a:r><a:rPr lang="en-US" sz="1800"/><a:t>A content')
    problems = deck.check_pptx(built)
    assert any("below" in p and "18 pt" in p for p in problems), problems


def test_line_spacing_reduction_is_refused(built):
    tamper(built, 3, "<a:bodyPr/>", '<a:bodyPr><a:normAutofit lnSpcReduction="10000"/></a:bodyPr>')
    problems = deck.check_pptx(built)
    assert any("lnSpcReduction" in p for p in problems), problems


def test_a_default_size_in_a_slide_list_style_is_checked(built):
    tamper(built, 3, "<a:lstStyle/>", '<a:lstStyle><a:defPPr><a:defRPr sz="1000"/></a:defPPr></a:lstStyle>')
    problems = deck.check_pptx(built)
    assert any("below" in p and "10 pt" in p for p in problems), problems


def test_app_properties_count_the_built_slides(built):
    with zipfile.ZipFile(built) as z:
        app = z.read("docProps/app.xml").decode()
    assert f"<Slides>{len(BASE['slides'])}</Slides>" in app
    assert "<Notes>1</Notes>" in app
    assert "Example slide" not in app  # the dropped example slide's title


# --- kit compositions: the kit slide's drawing comes along and takes the deck's text ---

CARDS = "basics#1"  # three cards with numbers, a line under each
CHEVRONS = "basics#2"  # four chevrons, four tiles with pictures
LANDSCAPE = "basics#3"  # system landscape: zones, hexagons, connectors


def kit_deck(tmp_path, ref, elements, **extra):
    data = dict(BASE, slides=[dict({"type": "title-only", "library": ref, "claim": "Three questions stay open.",
                                     "elements": elements}, **extra)])
    out = tmp_path / "kit.pptx"
    deck.build_pptx(write_deck(tmp_path, data), out)
    return out


def all_shapes(shapes):
    for sh in shapes:
        yield sh
        if sh.shape_type == 6:
            yield from all_shapes(sh.shapes)


def run_sizes(pptx_path, text):
    prs = Presentation(pptx_path)
    return [r.font.size.pt for sh in all_shapes(prs.slides[0].shapes) if sh.has_text_frame
            for p in sh.text_frame.paragraphs for r in p.runs if r.text == text]


THREE = [{"text": "Billing run", "detail": "Does it stay beside the new tool?"},
         {"text": "Secret store", "detail": "When is onboarding live?"},
         {"text": "Cloud", "detail": "Do the other systems join?"}]


def test_kit_fields_list_the_text_fields_in_fill_order():
    fields = deck.kit_fields(CARDS)
    assert [f["text"].replace("\xa0", " ") for f in fields] == [
        "[Key point A]", "[What makes it]", "[Key point B]", "[What makes it]",
        "[Key point C]", "[What makes it]"]  # the badges 01 to 03 are the drawing's, not fields


def test_a_kit_slide_copies_the_drawing_and_fills_its_text(tmp_path):
    out = kit_deck(tmp_path, CARDS, THREE)
    prs = Presentation(out)
    names = [sh.name for sh in all_shapes(prs.slides[0].shapes)]
    assert names.count("Sheet") == 3 and names.count("Guide line") == 3
    texts = [sh.text_frame.text for sh in all_shapes(prs.slides[0].shapes) if sh.has_text_frame]
    for el in THREE:
        assert el["text"] in texts and el["detail"] in texts
    assert {"01", "02", "03"} <= set(texts)
    assert not any("[" in t or "Sample note" in t for t in texts)  # no kit placeholder, no kit note
    assert run_sizes(out, "Billing run") == [15.0] and run_sizes(out, "Does it stay beside the new tool?") == [12.0]
    assert deck.check_pptx(out) == []


def test_unfilled_parts_leave_with_their_drawing(tmp_path):
    out = kit_deck(tmp_path, CARDS, THREE[:2])
    prs = Presentation(out)
    names = [sh.name for sh in all_shapes(prs.slides[0].shapes)]
    texts = [sh.text_frame.text for sh in all_shapes(prs.slides[0].shapes) if sh.has_text_frame]
    assert names.count("Sheet") == 2 and "Card 3" not in names and "Row 3" not in names
    assert "03" not in texts


def test_a_detail_takes_the_second_style_of_a_two_style_shape(tmp_path):
    out = kit_deck(tmp_path, CHEVRONS, [{"text": "Change", "detail": "Adjust the playbook in the branch"}])
    prs = Presentation(out)
    chevron = next(sh for sh in all_shapes(prs.slides[0].shapes) if sh.has_text_frame and "Change" in sh.text_frame.text)
    assert [p.text for p in chevron.text_frame.paragraphs] == ["Change", "Adjust the playbook in the branch"]
    assert run_sizes(out, "Change") == [16.0] and run_sizes(out, "Adjust the playbook in the branch") == [10.0]


def test_slot_jumps_to_a_field_and_pictures_come_along(tmp_path):
    fields = deck.kit_fields(CHEVRONS)
    card = next(f["n"] for f in fields if f["text"] == "Click")
    out = kit_deck(tmp_path, CHEVRONS, [{"text": "Change"}, {"text": "Change", "slot": card, "detail": "In the branch."}])
    prs = Presentation(out)
    pics = [sh for sh in all_shapes(prs.slides[0].shapes) if sh.shape_type == 13]
    assert len(pics) == 1 and pics[0].image.blob[:4] == b"\x89PNG"
    xml = slide_xml(out, 1)
    assert "hlinkClick" not in xml and "Sample note" not in xml and "Entry" not in xml
    assert deck.check_pptx(out) == []


def test_a_removed_box_takes_its_frame_and_its_connectors(tmp_path):
    fields = {f["text"].replace("\xa0", " "): f["n"] for f in deck.kit_fields(LANDSCAPE)}
    out = kit_deck(tmp_path, LANDSCAPE, [
        {"text": "VM app-01", "slot": fields["Billing"]},
        {"text": "Scheduler", "slot": fields["Directory"]}])
    names = [sh.name for sh in all_shapes(Presentation(out).slides[0].shapes)]
    assert "System Directory" in names and "Connector 905" in names  # filled, and its line
    assert "System [Data platform]" not in names  # the label left, so its hexagon frame did
    assert "System [Third party]" not in names and "Connector 907" not in names
    assert "Zone Cloud" not in names and "Zone Own" in names
    assert deck.check_pptx(out) == []


def test_a_kit_slide_without_elements_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="blank"):
        kit_deck(tmp_path, CARDS, [])


def test_more_elements_than_kit_fields_are_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="text fields"):
        kit_deck(tmp_path, CARDS, [{"text": f"Point {i}"} for i in range(7)])


def test_kit_text_that_does_not_fit_is_refused_not_shrunk(tmp_path):
    long = "Does the billing run keep its own scheduler, or does the new platform replace it completely one day"
    with pytest.raises(deck.DeckError, match="shorten"):
        kit_deck(tmp_path, CARDS, [{"text": long}])


def test_a_kit_on_another_layout_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="drawn on"):
        kit_deck(tmp_path, CARDS, THREE, layout="Blank")


def test_check_refuses_a_kit_run_below_the_kit_size(tmp_path):
    out = kit_deck(tmp_path, CARDS, THREE)
    tamper(out, 1, 'sz="1500"', 'sz="1000"')
    problems = deck.check_pptx(out)
    assert any("below" in p and "15 pt" in p for p in problems), problems


def test_check_still_refuses_unmarked_text_outside_a_placeholder(tmp_path):
    out = kit_deck(tmp_path, CARDS, THREE)
    tamper(out, 1, deck.KIT_URI, "{00000000-0000-0000-0000-000000000000}")
    assert any("outside a placeholder" in p for p in deck.check_pptx(out))


TIGHT = "basics#10"  # four steps; a step name sits right above its line


def test_kit_text_no_longer_than_the_kits_own_fits(tmp_path):
    # The fit model measures the kit's own "Understand" as a hair taller than its box, so a
    # text that needs no more lines than the kit's own sample must pass all the same.
    steps = [{"text": t, "detail": "Adjust the playbook in the branch"} for t in ("Change", "Push", "Check", "Start")]
    out = kit_deck(tmp_path, TIGHT, steps)
    assert run_sizes(out, "Change") == [15.0]
    with pytest.raises(deck.DeckError, match="shorten"):
        kit_deck(tmp_path, TIGHT, [{"text": "Change it and then change it again right away until the state is right",
                                  "detail": "Adjust the playbook in the branch"}])


# --- lively round L1: pictograms, a code box, a display number ---------------------

SVG_URI = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
CODE = 'app_name: demo\napp_nr: "00"\n# Kernel first\n- name: kernel\n  version: 793'


def picto_svg(name, variant):
    return deck.pictograms()[name][variant].read_bytes()


def one_slide(tmp_path, slide):
    out = tmp_path / "o.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[slide])), out)
    return out


def pictograms_on(pptx_path, n=1):
    """(where, png blob, svg blob, svg content type) per pictogram blip on slide n: a
    picture bullet ('buBlip') or a picture ('blipFill')."""
    part = Presentation(pptx_path).slides[n - 1].part
    out = []
    for blip in part._element.iter(f"{deck.A}blip"):
        ext = [e for e in blip.iter(f"{deck.A}ext") if e.get("uri") == SVG_URI]
        if not ext:
            continue
        svg = part.related_part(ext[0][0].get(f"{deck.R}embed"))
        png = part.related_part(blip.get(f"{deck.R}embed")).blob
        out.append((deck._local(blip.getparent()), png, svg.blob, svg.content_type))
    return out


def test_an_unknown_pictogram_is_refused():
    with pytest.raises(deck.DeckError, match="pictogram"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                          "elements": [{"text": "a", "icon": "no-such-pictogram"}]}]})
    deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                      "elements": [{"text": "a", "icon": "server"}]}]})


def test_an_icon_on_a_content_element_is_a_picture_bullet(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "One server, one point.",
                               "elements": [{"text": "Server", "icon": "server"}, "Without a pictogram"]})
    [(where, png, svg, ctype)] = pictograms_on(out)
    assert where == "buBlip" and png[:8] == b"\x89PNG\r\n\x1a\n"
    assert svg == picto_svg("server", "light") and ctype == "image/svg+xml"
    body = next(ph for ph in Presentation(out).slides[0].placeholders if ph.placeholder_format.idx == 10)
    first, second = (p._p for p in body.text_frame.paragraphs)
    ppr = first.find(f"{deck.A}pPr")
    assert int(ppr.get("marL")) > 0 and int(ppr.get("marL")) + int(ppr.get("indent")) == 0  # the text moves right
    assert first.find(f".//{deck.A}buBlip") is not None and second.find(f".//{deck.A}buBlip") is None
    assert deck.check_pptx(out) == []


def test_the_pictogram_variant_follows_the_ground(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "layout": "Content Left Panel",
                               "claim": "Dark left, light right.",
                               "elements": [{"text": "In the dark panel", "icon": "server"},
                                            {"text": "On white", "icon": "server", "slot": 2}]})
    slide = Presentation(out).slides[0]

    def svg_in(idx):  # the SVG of the picture bullet in placeholder idx
        ph = next(ph for ph in slide.placeholders if ph.placeholder_format.idx == idx)
        ext = [e for e in ph._element.iter(f"{deck.A}ext") if e.get("uri") == SVG_URI]
        return slide.part.related_part(ext[0][0].get(f"{deck.R}embed")).blob

    assert svg_in(20) == picto_svg("server", "dark")  # the dark panel
    assert svg_in(1) == picto_svg("server", "light")  # the white area
    assert deck.check_pptx(out) == []


def test_an_icon_on_the_agenda_sits_beside_its_item(tmp_path):
    out = one_slide(tmp_path, {"type": "agenda", "claim": "Agenda",
                               "elements": ["Where we stand", {"text": "Target picture", "icon": "server"}, "Way"]})
    slide = Presentation(out).slides[0]
    with_icon = [ph.text_frame.text for ph in slide.placeholders
                 if ph._element.find(f".//{deck.A}buBlip") is not None]
    assert with_icon == ["Target picture"]  # the item, not its number
    assert deck.check_pptx(out) == []


def test_an_icon_replaces_a_kit_fields_number_badge(tmp_path):
    out = kit_deck(tmp_path, CARDS, [dict(THREE[0], icon="server"), dict(THREE[1], icon="cloud"), THREE[2]])
    shapes = list(all_shapes(Presentation(out).slides[0].shapes))
    pics = [sh for sh in shapes if sh.shape_type == 13]
    assert len(pics) == 2
    badge = next(f for f in deck._kit_drawing(deck._kit_slide(CARDS)) if deck._cnvpr(f).get("name") == "Card 1")
    bx, by, bw, bh = deck._box(next(sp for sp in badge.iter(f"{deck.P}sp") if deck._text(sp) == "01"))
    first = min(pics, key=lambda p: p.left)
    assert bx <= first.left and first.left + first.width <= bx + bw and by <= first.top
    assert first.top + first.height <= by + bh and first.width == first.height
    assert [svg for _, _, svg, _ in pictograms_on(out)] == [picto_svg("server", "light"), picto_svg("cloud", "light")]
    assert deck.check_pptx(out) == []


def kit_shapes(pptx_path):
    return [(sh.name, sh.text_frame.text if sh.has_text_frame else "", sh.shape_type,
             (sh.left, sh.top, sh.width, sh.height)) for sh in all_shapes(Presentation(pptx_path).slides[0].shapes)]


BUOYS = "basics#7"  # buoys: a number on a drawn marker


@pytest.mark.parametrize("ref, elements, i, badge", [
    (CARDS, THREE, 0, [("Badge 1", "01")]),
    # a station on a long thin path: the path and its centre line run through the badge and stay
    ("basics#6", [{"text": f"F{n}", "slot": n} for n in range(1, 6)], 2,
     [("Station 3", "3")]),
    # the number sits on a ground, a fill, a mark and a number field, all drawn round its centre
    (BUOYS, [{"text": f"F{n}", "slot": n} for n in range(1, 5)], 1,
     [("Fill", ""), ("Ground", ""), ("Mark", ""), ("Number", "02"), ("Number field", "")]),
])
def test_an_icon_swaps_only_the_badge_for_its_pictogram(tmp_path, ref, elements, i, badge):
    (tmp_path / "plain").mkdir()
    (tmp_path / "icon").mkdir()
    plain = kit_shapes(kit_deck(tmp_path / "plain", ref, elements))
    iconed = kit_shapes(kit_deck(tmp_path / "icon", ref,
                                 [dict(el, icon="server") if n == i else el for n, el in enumerate(elements)]))
    [pic] = [sh for sh in iconed if sh[2] == 13]
    rest = iter([sh for sh in iconed if sh[2] != 13])
    gone, nxt = [], next(rest, None)
    for sh in plain:  # what is left must be the plain build in order, minus what went
        if sh == nxt:
            nxt = next(rest, None)
        else:
            gone.append(sh)
    assert nxt is None  # nothing changed or moved, nothing new but the pictogram
    assert sorted((name, text) for name, text, _, _ in gone) == badge
    cx, cy = pic[3][0] + pic[3][2] / 2, pic[3][1] + pic[3][3] / 2
    assert all(x <= cx <= x + w and y <= cy <= y + h for _, _, _, (x, y, w, h) in gone)


def test_an_icon_on_a_kit_field_without_badge_sits_left_of_its_text(tmp_path):
    kit_sp = next(sp for sp in deck._fields(deck._kit_drawing(deck._kit_slide(CHEVRONS))))
    old_inset = int(kit_sp.find(f"{deck.P}txBody/{deck.A}bodyPr").get("lIns", 91440))
    out = kit_deck(tmp_path, CHEVRONS, [{"text": "Change", "detail": "Adjust in the branch", "icon": "server"}])
    shapes = list(all_shapes(Presentation(out).slides[0].shapes))
    field = next(sh for sh in shapes if sh.has_text_frame and "Change" in sh.text_frame.text)
    pic = next(sh for sh in shapes if sh.shape_type == 13 and sh.name.startswith("Pictogram server"))
    inset = int(field._element.find(f"{deck.P}txBody/{deck.A}bodyPr").get("lIns"))
    assert inset > old_inset + pic.width  # the text moves right past the pictogram
    assert field.left + old_inset <= pic.left and pic.left + pic.width <= field.left + inset
    assert field.top <= pic.top and pic.top + pic.height <= field.top + field.height
    assert deck.check_pptx(out) == []


def test_a_chapter_icon_is_drawn_large_above_the_title_on_white(tmp_path):
    import io
    from PIL import Image
    out = one_slide(tmp_path, {"type": "chapter", "claim": "Chapter",
                               "elements": [{"text": "Short subtitle", "icon": "server"}]})
    slide = Presentation(out).slides[0]
    [pic] = [sh for sh in slide.shapes if sh.shape_type == 13]
    title = slide.shapes.title
    assert pic.height >= 720000 and pic.width == pic.height  # large: at least 0.79 in
    assert pic.top + pic.height <= title.top and pic.left >= title.left
    assert slide._element.find(f".//{deck.A}buBlip") is None
    [(where, _, svg, _)] = pictograms_on(out)
    assert where == "blipFill" and svg == picto_svg("server", "light")
    # never on the dark part of the picture ground: the layout's picture under it is white there
    layout = slide.slide_layout
    blip = layout._element.find(f"{deck.P}cSld/{deck.P}bg/{deck.P}bgPr/{deck.A}blipFill/{deck.A}blip")
    img = Image.open(io.BytesIO(layout.part.related_part(blip.get(f"{deck.R}embed")).blob)).convert("L")
    sx, sy = img.width / 12192000, img.height / 6858000
    crop = img.crop((int(pic.left * sx), int(pic.top * sy), int((pic.left + pic.width) * sx),
                     int((pic.top + pic.height) * sy)))
    assert crop.getextrema()[0] > 235  # the darkest pixel under it is still white
    assert deck.check_pptx(out) == []


def test_two_icons_on_a_chapter_are_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="one pictogram"):
        one_slide(tmp_path, {"type": "chapter", "claim": "Chapter",
                             "elements": [{"text": "a", "icon": "server"}, {"text": "b", "icon": "cloud"}]})


def code_box(pptx_path):
    return next(sh for sh in Presentation(pptx_path).slides[0].shapes
                if not sh.is_placeholder and sh.has_text_frame and sh.name.startswith("Code"))


def test_code_goes_into_a_box_in_the_packages_code_colors_and_font(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "The role sets two variables.",
                               "elements": ["The role sets two variables:", {"text": CODE, "code": True}]})
    box = code_box(out)
    ground = deck.package().color("ground")
    assert box._element.find(f"{deck.P}spPr/{deck.A}solidFill/{deck.A}srgbClr").get("val") == ground
    assert [p.text for p in box.text_frame.paragraphs] == CODE.split("\n")
    runs = [r for p in box.text_frame.paragraphs for r in p.runs]
    assert {r.font.name for r in runs} == {deck.package().get("code.font")} and {r.font.size.pt for r in runs} == {18.0}
    colors = {r.text.strip(): str(r.font.color.rgb) for r in runs}
    assert colors["app_name"] == colors["name"] == colors["version"] == deck.package().color("accent_soft")  # keys in the key color
    assert colors['"00"'] == colors["# Kernel first"] == "FFFFFF"
    body = next(ph for ph in Presentation(out).slides[0].placeholders if ph.placeholder_format.idx == 10)
    assert body.text_frame.text == "The role sets two variables:"
    assert body.top < box.top and box.top + box.height <= body.top + body.height and box.left == body.left
    assert deck.check_pptx(out) == []


def test_code_alone_takes_the_top_of_its_slot(tmp_path):
    out = one_slide(tmp_path, {"type": "two-content", "claim": "The role left, the run right.",
                               "elements": ["The role", {"text": CODE, "code": True, "slot": 2}]})
    slide = Presentation(out).slides[0]
    layout_ph = next(ph for ph in slide.slide_layout.placeholders if ph.placeholder_format.idx == 2)
    assert 2 not in {ph.placeholder_format.idx for ph in slide.placeholders}
    box = code_box(out)
    assert (box.left, box.top, box.width) == (layout_ph.left, layout_ph.top, layout_ph.width)
    assert deck.check_pptx(out) == []


def test_a_line_break_is_fine_in_code_only():
    deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.", "elements": [{"text": CODE, "code": True}]}]})
    with pytest.raises(deck.DeckError, match="control character"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                          "elements": [{"text": "a:\tb", "code": True}]}]})


def test_code_on_a_kit_field_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="code means nothing"):
        kit_deck(tmp_path, CARDS, [{"text": "a: b", "code": True}])


def test_text_after_code_in_one_slot_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="after the code"):
        one_slide(tmp_path, {"type": "content", "claim": "X.", "elements": [{"text": CODE, "code": True}, "After"]})


def test_code_that_does_not_fit_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="shorten"):
        one_slide(tmp_path, {"type": "two-content", "claim": "X.",
                             "elements": [{"text": "key: " + "x" * 120, "code": True}]})
    with pytest.raises(deck.DeckError, match="shorten"):
        one_slide(tmp_path, {"type": "content", "claim": "X.",
                             "elements": [{"text": "\n".join(f"k{i}: v" for i in range(40)), "code": True}]})


def test_check_refuses_a_code_run_below_the_body_size(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "X.", "elements": [{"text": CODE, "code": True}]})
    tamper(out, 1, 'sz="1800"', 'sz="1000"')
    problems = deck.check_pptx(out)
    assert any("below" in p and "10 pt" in p for p in problems), problems


def test_check_still_refuses_unmarked_text_outside_a_placeholder_with_code(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "X.", "elements": [{"text": CODE, "code": True}]})
    tamper(out, 1, deck.CODE_URI, "{00000000-0000-0000-0000-000000000000}")
    assert any("outside a placeholder" in p for p in deck.check_pptx(out))


def test_emphasis_number_sets_a_display_number(tmp_path):
    out = one_slide(tmp_path, {"type": "two-content", "claim": "Over 340 sites run on the service.",
                               "elements": [{"text": "340+", "emphasis": "number", "detail": "active sites"},
                                            {"text": "Open around the clock", "slot": 2}]})
    assert run_sizes(out, "340+") == [60.0]  # larger than the kit's 36 pt, so it stands out in a panel
    assert deck.package().get("sizes.display_number_pt") > deck.tokens()["styles"]["body"]["1"]
    detail = [r for sh in Presentation(out).slides[0].shapes if sh.has_text_frame
              for p in sh.text_frame.paragraphs for r in p.runs if r.text == "active sites"]
    assert [r.font.size for r in detail] == [None]  # the detail keeps the template's size
    assert deck.check_pptx(out) == []


def test_a_display_number_takes_the_number_color_of_its_ground(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "layout": "Content Left Panel",
                               "claim": "Two numbers, two reasons.",
                               "elements": [{"text": "340+", "emphasis": "number"},
                                            {"text": "90 %", "emphasis": "number", "slot": 2}]})
    colors = {r.text: [c.get("val") for c in r._r.iterfind(f"{deck.A}rPr/{deck.A}solidFill/{deck.A}schemeClr")]
              for sh in Presentation(out).slides[0].shapes if sh.has_text_frame
              for p in sh.text_frame.paragraphs for r in p.runs if r.text in ("340+", "90 %")}
    assert colors == {"340+": ["bg1"], "90 %": ["tx2"]}  # the dark panel, the white area
    assert deck.check_pptx(out) == []


@pytest.mark.parametrize("text", ["Twelve sites", "340 active sites in the region", "1234567890123"])
def test_emphasis_on_anything_but_a_short_number_is_refused(text):
    with pytest.raises(deck.DeckError, match="number"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                          "elements": [{"text": text, "emphasis": "number"}]}]})


@pytest.mark.parametrize("text", ["340+", "90 %", "22.000+", "4,5", "1024", "< 5 min"])
def test_a_short_number_takes_emphasis(text):
    deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                      "elements": [{"text": text, "emphasis": "number"}]}]})


def test_emphasis_is_number_only():
    with pytest.raises(deck.DeckError, match="emphasis is 'number'"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                          "elements": [{"text": "340+", "emphasis": "large"}]}]})


def test_emphasis_on_a_kit_field_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="emphasis means nothing"):
        kit_deck(tmp_path, CARDS, [{"text": "340+", "emphasis": "number"}])


# --- builds, chapter progress and Morph ---------------------------------------

STEPS = "basics#4"  # three steps around a core, one group per step


def clicks(pptx_path, n=1):
    """Slide n's main sequence, one list per click: (spid, paragraph range or None, preset,
    filter, node type) per effect. Every effect sets the visibility of the shape it fades."""
    from lxml import etree
    root = etree.fromstring(slide_xml(pptx_path, n).encode())
    seq = root.find(f".//{deck.P}cTn[@nodeType='mainSeq']")
    if seq is None:
        return []
    out = []
    for click in seq.find(f"{deck.P}childTnLst"):
        effects = []
        for ctn in click.iter(f"{deck.P}cTn"):
            if ctn.get("presetClass") is None:
                continue
            anim, put = ctn.find(f".//{deck.P}animEffect"), ctn.find(f".//{deck.P}set")
            tgt = anim.find(f".//{deck.P}spTgt")
            assert etree.tostring(put.find(f".//{deck.P}spTgt")) == etree.tostring(tgt)
            assert put.find(f".//{deck.P}attrName").text == "style.visibility"
            rg = tgt.find(f".//{deck.P}pRg")
            effects.append((tgt.get("spid"), None if rg is None else (int(rg.get("st")), int(rg.get("end"))),
                            ctn.get("presetClass") + ctn.get("presetID"), anim.get("filter"), ctn.get("nodeType")))
        out.append(effects)
    return out


def builds(pptx_path, n=1):
    from lxml import etree
    root = etree.fromstring(slide_xml(pptx_path, n).encode())
    return {b.get("spid"): dict(b.attrib) for b in root.iter(f"{deck.P}bldP")}


def children(pptx_path, n=1):
    from lxml import etree
    return [deck._local(c) for c in etree.fromstring(slide_xml(pptx_path, n).encode())]


def test_click_is_true_or_false():
    with pytest.raises(deck.DeckError, match="click is true or false"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                          "elements": [{"text": "a", "click": "yes"}]}]})


def test_click_fades_each_element_in_on_its_own_click_in_element_order(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "Two steps follow each other.",
                               "elements": ["Always there", {"text": "First", "detail": "with detail", "click": True},
                                            {"text": "Second", "click": True}]})
    body = next(ph for ph in Presentation(out).slides[0].placeholders if ph.placeholder_format.idx == 10)
    sid = str(body.shape_id)
    assert clicks(out) == [[(sid, (1, 2), "entr10", "fade", "clickEffect")],
                           [(sid, (3, 3), "entr10", "fade", "clickEffect")]]
    assert builds(out)[sid]["build"] == "p"
    assert children(out) == ["cSld", "clrMapOvr", "timing"]
    assert deck.check_pptx(out) == []


def test_a_slide_without_click_has_no_timing(built):
    assert "<p:timing" not in slide_xml(built, 3)


def test_click_on_code_fades_in_its_box_and_code_boxes_stack(tmp_path):
    out = one_slide(tmp_path, {"type": "two-content", "claim": "The second run changes nothing.",
                               "transition": "morph",
                               "elements": ["Left", {"text": "Each module checks first", "slot": 2},
                                            {"text": "Run 1: changed=1", "slot": 2, "code": True},
                                            {"text": "Run 2: changed=0", "slot": 2, "code": True, "click": True}]})
    slide = Presentation(out).slides[0]
    first, second = sorted((sh for sh in slide.shapes if sh.name.startswith("Code")), key=lambda sh: sh.top)
    assert first.text_frame.text == "Run 1: changed=1" and second.text_frame.text == "Run 2: changed=0"
    assert second.top >= first.top + first.height
    assert clicks(out) == [[(str(second.shape_id), None, "entr10", "fade", "clickEffect")]]
    assert builds(out)[str(second.shape_id)].get("build") in (None, "whole")
    assert children(out) == ["cSld", "clrMapOvr", "AlternateContent", "timing"]
    assert deck.check_pptx(out) == []


def test_click_on_a_kit_field_brings_the_drawing_that_belongs_to_it(tmp_path):
    out = kit_deck(tmp_path, STEPS, ["Patch day"] + [
        {"text": t, "detail": d, "click": True} for t, d in
        (("Kernel", "updates the kernel"), ("Host agent", "updates the agent"),
         ("Operating system", "updates the system"))])
    slide = Presentation(out).slides[0]
    by_id = {str(sh.shape_id): sh for sh in slide.shapes}
    steps = clicks(out)
    assert len(steps) == 3
    for k, (step, word) in enumerate(zip(steps, ("Kernel", "Host agent", "Operating system"))):
        assert [nt for *_, nt in step] == ["clickEffect"] + ["withEffect"] * (len(step) - 1)
        assert all(e[1] is None and e[2:4] == ("entr10", "fade") for e in step)
        shapes = [by_id[e[0]] for e in step]  # every target is a top-level shape
        assert any(word in t.text_frame.text for sh in shapes for t in all_shapes([sh]) if t.has_text_frame)
        assert any(sh.name == f"Step {k + 1}" for sh in shapes)  # its group, with its connector
    core = next(sh for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text == "Patch day")
    assert str(core.shape_id) not in {e[0] for step in steps for e in step}
    assert deck.check_pptx(out) == []


def test_click_on_a_kit_field_brings_its_pictogram(tmp_path):
    out = kit_deck(tmp_path, CARDS, [dict(el, icon="server", click=True) for el in THREE])
    slide = Presentation(out).slides[0]
    kinds = {str(sh.shape_id): sh.shape_type for sh in slide.shapes}
    steps = clicks(out)
    assert len(steps) == 3
    targets = [e[0] for step in steps for e in step]
    assert len(targets) == len(set(targets))  # no shape appears twice
    for step in steps:
        assert sum(kinds[e[0]] == 13 for e in step) == 1  # the pictogram that replaced its badge
    assert deck.check_pptx(out) == []


AGENDA = {"type": "agenda", "claim": "Agenda",
          "elements": [{"text": "Where we stand"}, {"text": "Target picture", "detail": "What changes"}, "Way"]}


def test_a_chapter_carries_the_agenda_as_a_progress_strip(tmp_path):
    out = tmp_path / "o.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
        AGENDA, {"type": "chapter", "claim": "Target picture", "elements": ["What changes"]}])), out)
    prs = Presentation(out)
    slide = prs.slides[1]
    strip = sorted((sh for sh in slide.shapes if sh.name.startswith("!!agenda-")), key=lambda sh: sh.name)
    assert [sh.name for sh in strip] == ["!!agenda-1", "!!agenda-2", "!!agenda-3"]
    assert [sh.text_frame.text for sh in strip] == ["Where we stand", "Target picture", "Way"]
    runs = [sh.text_frame.paragraphs[0].runs[0] for sh in strip]
    accent = deck.package().color("accent")
    colors = [str(r.font.color.rgb) for r in runs]
    assert colors[1] == accent and colors[0] == colors[2] != accent
    floor = deck._template_floor(prs) / 100
    assert all(r.font.size.pt >= floor for r in runs)
    subtitle = next(ph for ph in slide.placeholders if deck._ph_kind(ph) == "SUBTITLE")
    footer = next(ph for ph in slide.slide_layout.placeholders if deck._ph_kind(ph) == "FOOTER")
    for sh in strip:
        assert sh.top >= subtitle.top + subtitle.height and sh.top + sh.height <= footer.top
        assert sh.left == subtitle.left  # aligned with the subtitle above it
    assert strip[0].top < strip[1].top < strip[2].top  # a column
    assert deck.check_pptx(out) == []


def test_morph_glides_the_agenda_into_every_chapter(tmp_path):
    out = tmp_path / "o.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
        AGENDA, {"type": "chapter", "claim": "Where we stand", "elements": ["Why"]},
        {"type": "content", "claim": "One point stands.", "elements": ["a"]},
        {"type": "chapter", "claim": "Way", "elements": ["How"]}])), out)
    agenda = Presentation(out).slides[0]
    names = {sh.name: sh.text_frame.text for sh in agenda.shapes if sh.name.startswith("!!agenda-")}
    assert names == {"!!agenda-1": "Where we stand", "!!agenda-2": "Target picture\nWhat changes", "!!agenda-3": "Way"}
    assert "<p159:morph" in slide_xml(out, 2) and "<p159:morph" in slide_xml(out, 4)
    assert "morph" not in slide_xml(out, 1) and "morph" not in slide_xml(out, 3)
    assert children(out, 2) == ["cSld", "clrMapOvr", "AlternateContent"]


def test_a_chapter_that_is_no_agenda_item_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="agenda item"):
        deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
            AGENDA, {"type": "chapter", "claim": "Something else", "elements": ["x"]}])), tmp_path / "o.pptx")


def test_check_refuses_a_build_that_points_at_no_shape(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "X.",
                               "elements": ["a", {"text": "b", "click": True}]})
    sid = clicks(out)[0][0][0]
    tamper(out, 1, f'<p:spTgt spid="{sid}">', '<p:spTgt spid="999">')
    assert any("999" in p for p in deck.check_pptx(out))


# --- the lively round's fix and polish lists -----------------------------------

def _rel_luminance(hex_or_rgb):
    rgb = bytes.fromhex(hex_or_rgb) if isinstance(hex_or_rgb, str) else bytes(round(c) for c in hex_or_rgb)

    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = sorted((_rel_luminance(a), _rel_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_the_progress_strip_is_the_packages_size_with_the_current_item_bold_and_readable_on_white(tmp_path):
    out = tmp_path / "o.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
        AGENDA, {"type": "chapter", "claim": "Target picture", "elements": ["What changes"]}])), out)
    slide = Presentation(out).slides[1]
    strip = sorted((sh for sh in slide.shapes if sh.name.startswith("!!agenda-")), key=lambda sh: sh.name)
    runs = [sh.text_frame.paragraphs[0].runs[0] for sh in strip]
    assert [r.font.size.pt for r in runs] == [float(deck.package().get("sizes.strip_pt"))] * 3
    assert [bool(r.font.bold) for r in runs] == [False, True, False]
    white = "FFFFFF"
    current = runs[1]._r.find(f"{deck.A}rPr/{deck.A}solidFill/{deck.A}srgbClr")
    assert current.find(f"{deck.A}alpha") is None
    assert _contrast(current.get("val"), white) >= 3.0  # large text: the strip size, bold
    for r in (runs[0], runs[2]):
        clr = r._r.find(f"{deck.A}rPr/{deck.A}solidFill/{deck.A}srgbClr")
        alpha = int(clr.find(f"{deck.A}alpha").get("val")) / 100_000
        blended = [alpha * c + (1 - alpha) * 255 for c in bytes.fromhex(clr.get("val"))]
        assert _contrast(blended, white) >= 4.5  # normal text: the strip size, regular


def test_click_on_an_agenda_item_fades_in_the_item_with_its_number(tmp_path):
    out = one_slide(tmp_path, {"type": "agenda", "claim": "Agenda",
                               "elements": ["Where we stand", {"text": "Target picture", "click": True}, "Way"]})
    shapes = {sh.text_frame.text: str(sh.shape_id) for sh in Presentation(out).slides[0].shapes
              if sh.has_text_frame}
    assert clicks(out) == [[(shapes["Target picture"], None, "entr10", "fade", "clickEffect"),
                            (shapes["02"], None, "entr10", "fade", "withEffect")]]
    assert deck.check_pptx(out) == []


def test_click_on_a_kit_field_that_shares_its_group_with_other_fields_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="builds only whole groups"):
        kit_deck(tmp_path, "basics#5", [{"text": "Up", "click": True}, "Up", "Up"])


def test_agenda_items_that_do_not_fit_the_progress_strip_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(deck, "STRIP_GAP", 1_200_000)  # leaves the strip less than a line
    with pytest.raises(deck.DeckError, match="do not fit the chapter's progress strip"):
        deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
            AGENDA, {"type": "chapter", "claim": "Target picture", "elements": ["x"]}])), tmp_path / "o.pptx")


def test_an_agenda_item_longer_than_a_strip_line_is_refused(tmp_path, monkeypatch):
    monkeypatch.setitem(deck.package().data["sizes"], "strip_pt", 40)  # the subtitle's width holds a few words at 40 pt
    long = "Target picture and the way there"
    with pytest.raises(deck.DeckError, match="longer than a line of the chapter's progress strip"):
        deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
            dict(AGENDA, elements=["Where we stand", long]),
            {"type": "chapter", "claim": long, "elements": ["x"]}])), tmp_path / "o.pptx")


@pytest.mark.parametrize("make", [
    lambda tmp: one_slide(tmp, {"type": "content", "claim": "Two steps follow each other.",
                                "elements": [{"text": "First", "click": True}, {"text": "Second", "click": True}]}),
    lambda tmp: kit_deck(tmp, STEPS, ["Patch day"] + [{"text": t, "detail": "d", "click": True}
                                                for t in ("A", "B", "C")]),
])
def test_the_timing_ids_run_in_document_order(tmp_path, make):
    from lxml import etree
    root = etree.fromstring(slide_xml(make(tmp_path), 1).encode())
    ids = [int(c.get("id")) for c in root.iter(f"{deck.P}cTn")]
    assert ids == list(range(1, len(ids) + 1))


def _bullet_gaps(pptx_path, n=1):
    """(gap, text size) in points per paragraph with a picture bullet on slide n: the room
    between the bullet's right edge and the text, the bullet being buSzPct of the text."""
    slide = Presentation(pptx_path).slides[n - 1]
    out = []
    for ph in slide.placeholders:
        for k, p in enumerate(ph.text_frame.paragraphs):
            ppr = p._p.find(f"{deck.A}pPr")
            if ppr is None or ppr.find(f"{deck.A}buBlip") is None:
                continue
            size = next((r.font.size.pt for r in p.runs if r.font.size is not None), None)
            size = size or deck.placeholder_size(ph, p.level) / 100
            pct = int(ppr.find(f"{deck.A}buSzPct").get("val")) / 100_000
            out.append((-int(ppr.get("indent")) / deck.EMU_PER_PT - size * pct, size))
    return out


@pytest.mark.parametrize("slide", [
    {"type": "content", "claim": "One server, one point.", "elements": [{"text": "Server", "icon": "server"}]},
    {"type": "agenda", "claim": "Agenda", "elements": ["Where we stand", {"text": "Target picture", "icon": "server"}]},
    {"type": "content", "layout": "Content Right Panel", "claim": "About 100 servers.",
     "elements": ["List", {"text": "100", "slot": 2, "emphasis": "number", "icon": "server"}]},
])
def test_a_picture_bullet_keeps_half_its_text_size_from_the_text(tmp_path, slide):
    gaps = _bullet_gaps(one_slide(tmp_path, slide))
    assert gaps and all(gap >= size / 2 - 0.1 for gap, size in gaps)


def test_a_picture_bullet_is_about_160_percent_of_its_text(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "One server, one point.",
                               "elements": [{"text": "Server", "icon": "server"}]})
    [pct] = [b.get("val") for b in Presentation(out).slides[0]._element.iter(f"{deck.A}buSzPct")]
    assert pct == "160000"


RULES = "basics#8"  # four rules, each with a small number badge


def test_a_pictogram_in_place_of_a_badge_takes_its_size_from_the_fields_text(tmp_path):
    rules = [{"text": f"Rule {w}", "detail": "in daily work", "icon": "server"} for w in ("one", "two")]
    out = kit_deck(tmp_path, RULES, rules)
    slide_shapes = list(all_shapes(Presentation(out).slides[0].shapes))
    pics = sorted((sh for sh in slide_shapes if sh.shape_type == 13), key=lambda sh: sh.top)
    badges = sorted((sp for t in deck._kit_drawing(deck._kit_slide(RULES)) for sp in t.iter(f"{deck.P}sp")
                     if deck.BADGE.fullmatch(deck._text(sp).strip())), key=lambda sp: deck._box(sp)[1])
    assert len(pics) == 2
    for pic, badge, rule in zip(pics, badges, rules):
        bx, by, bw, bh = deck._box(badge)
        field = next(sh for sh in slide_shapes if sh.has_text_frame and sh.text_frame.text == rule["text"])
        pt = field.text_frame.paragraphs[0].runs[0].font.size.pt
        assert pic.width == pic.height >= min(bw, bh)  # never smaller than the badge's box
        assert pic.height >= 1.2 * 0.7 * pt * deck.EMU_PER_PT  # about 1.3 times the text's cap height
        assert abs(pic.top + pic.height / 2 - (by + bh / 2)) <= 1  # on the badge's row
        inset = int(field._element.find(f"{deck.P}txBody/{deck.A}bodyPr").get("lIns", 91440))
        assert field.left + inset - (pic.left + pic.width) >= pt / 2 * deck.EMU_PER_PT
    assert deck.check_pptx(out) == []


# --- second look: short motion, click with, a kit's panel placeholder --------

PANEL_KIT = "basics#9"  # two columns with badge headings and the dark panel
PANEL = "Content Right Panel"


def test_motion_is_short_morph_in_0_7_s_and_fades_in_0_3_s(tmp_path):
    out = tmp_path / "o.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
        AGENDA, {"type": "chapter", "claim": "Where we stand", "elements": ["Why"]},
        {"type": "content", "claim": "Two steps follow.", "elements": ["a", {"text": "b", "click": True}]}])), out)
    chapter = slide_xml(out, 2)
    assert 'p14:dur="700"' in chapter and chapter.count('spd="fast"') == 2  # Morph and its fallback fade
    assert "slow" not in chapter and "2000" not in chapter
    from lxml import etree
    root = etree.fromstring(slide_xml(out, 3).encode())
    fades = [a.find(f".//{deck.P}cTn").get("dur") for a in root.iter(f"{deck.P}animEffect")]
    assert fades == ["300"]


def test_click_is_true_false_or_with():
    deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.", "elements": [
        {"text": "a", "click": True}, {"text": "b", "click": "with"}]}]})
    with pytest.raises(deck.DeckError, match="click is true or false"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.",
                                          "elements": [{"text": "a", "click": "along"}]}]})


@pytest.mark.parametrize("elements", [
    [{"text": "a", "click": "with"}],
    ["a", {"text": "b", "click": "with"}],
])
def test_click_with_needs_a_click_on_the_element_before(elements):
    with pytest.raises(deck.DeckError, match="joins the click"):
        deck.validate({**BASE, "slides": [{"type": "content", "claim": "X.", "elements": elements}]})


def test_click_with_joins_the_click_of_the_element_before(tmp_path):
    out = one_slide(tmp_path, {"type": "two-content", "claim": "The second run changes nothing.",
                               "elements": [{"text": "1", "emphasis": "number"}, {"text": "first run", "level": 2},
                                            {"text": "test: changed=1", "code": True},
                                            {"text": "0", "emphasis": "number", "slot": 2, "click": True},
                                            {"text": "second run", "level": 2, "slot": 2, "click": "with"},
                                            {"text": "test: changed=0", "code": True, "slot": 2, "click": "with"}]})
    slide = Presentation(out).slides[0]
    right = next(ph for ph in slide.placeholders if ph.placeholder_format.idx == 2)
    box = next(sh for sh in slide.shapes if sh.name.startswith("Code") and "changed=0" in sh.text_frame.text)
    rid, bid = str(right.shape_id), str(box.shape_id)
    assert clicks(out) == [[(rid, (0, 0), "entr10", "fade", "clickEffect"),
                            (rid, (1, 1), "entr10", "fade", "withEffect"),
                            (bid, None, "entr10", "fade", "withEffect")]]
    assert deck.check_pptx(out) == []


def test_click_with_on_a_kit_field_comes_with_the_field_before(tmp_path):
    out = kit_deck(tmp_path, STEPS, ["Patch day"] + [
        {"text": t, "detail": d, "click": c} for t, d, c in
        (("Kernel", "updates the kernel", True), ("Host agent", "updates the agent", "with"),
         ("Operating system", "updates the system", True))])
    steps = clicks(out)
    assert len(steps) == 2
    names = {str(sh.shape_id): sh.name for sh in Presentation(out).slides[0].shapes}
    assert {"Step 1", "Step 2"} <= {names[e[0]] for e in steps[0]}
    assert [nt for *_, nt in steps[0]] == ["clickEffect"] + ["withEffect"] * (len(steps[0]) - 1)


def test_kit_fields_list_the_panel_placeholder_after_the_drawn_fields():
    fields = deck.kit_fields(PANEL_KIT)
    assert [f["text"] for f in fields[:4:2]] == ["Starting point", "Insight"]
    assert len(fields) == 5 and fields[4]["part"] == "placeholder" and fields[4]["text"].startswith("Recommendation")


def panel_deck(tmp_path, panel):
    return kit_deck(tmp_path, PANEL_KIT, [
        {"text": "Now: internal systems", "detail": "test and staging", "icon": "server"},
        {"text": "Then: other systems", "detail": "after a decision", "icon": "cloud"}] + panel,
        layout=PANEL)


def test_a_kit_slide_fills_its_layouts_panel_placeholder_with_slot(tmp_path):
    out = panel_deck(tmp_path, [{"text": "100", "slot": 5, "emphasis": "number"},
                                {"text": "Servers in the target", "level": 2, "slot": 5}])
    slide = Presentation(out).slides[0]
    texts = [sh.text_frame.text for sh in all_shapes(slide.shapes) if sh.has_text_frame]
    assert "Now: internal systems" in texts and "after a decision" in texts  # the drawing came along
    assert not any("[" in t or "Release" in t for t in texts)
    phs = {ph.placeholder_format.idx: ph for ph in slide.placeholders}
    assert 1 not in phs  # the layout's left content placeholder is the drawing's area
    assert phs[20].text_frame.text == "100\nServers in the target"
    run = phs[20].text_frame.paragraphs[0].runs[0]
    assert run.font.size.pt == deck.package().get("sizes.display_number_pt")
    assert 'schemeClr val="bg1"' in slide_xml(out, 1)  # white on the dark panel
    assert len(pictograms_on(out)) == 2  # server and cloud in place of the badges
    assert deck.check_pptx(out) == []


def test_a_slot_past_the_panel_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="slot 6.*placeholder"):
        panel_deck(tmp_path, [{"text": "100", "slot": 6}])


def test_an_element_past_the_drawn_fields_without_slot_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="slot: 5"):
        panel_deck(tmp_path, ["Servers in the target"])


# A kit field holds several paragraphs (the panel kit's columns show three lines each): `detail`
# may be a list, one paragraph per entry, wherever a string detail works today.

def test_a_detail_list_is_one_paragraph_per_entry_and_a_string_stays_one():
    one = deck.validate(dict(BASE, slides=[{"type": "content", "claim": "X.", "elements": [
        {"text": "a", "detail": ["one", "two"]}, {"text": "b", "detail": "three"}, "c"]}]))
    els = one["slides"][0]["elements"]
    assert [els[0]["detail"], els[1]["detail"], els[2]["detail"]] == [["one", "two"], ["three"], []]


@pytest.mark.parametrize("bad", [[], [""], ["fine", 3], ["two\nlines"], {"a": 1}])
def test_a_detail_list_holds_one_line_strings(bad):
    with pytest.raises(deck.DeckError, match="detail"):
        deck.validate(dict(BASE, slides=[{"type": "content", "claim": "X.", "elements": [
            {"text": "a", "detail": bad}]}]))


def test_seven_elements_count_elements_not_detail_lines():
    seven = [{"text": f"Point {k}", "detail": ["one", "two", "three"]} for k in range(7)]
    deck.validate(dict(BASE, slides=[{"type": "content", "claim": "X.", "elements": seven}]))
    with pytest.raises(deck.DeckError, match="more than 7"):
        deck.validate(dict(BASE, slides=[{"type": "content", "claim": "X.", "elements": seven + ["eight"]}]))


def test_a_detail_list_fills_a_kit_field_with_the_kits_paragraph_style(tmp_path):
    lines = ["Test systems first", "Groundwork by the core team", "The old tool keeps running"]
    def style(ppr):  # attributes and children, without the namespace declarations
        return dict(ppr.attrib), [(c.tag, dict(c.attrib), [dict(g.attrib) for g in c]) for c in ppr]

    out2 = kit_deck(tmp_path, PANEL_KIT, [
        {"text": "Now: internal systems", "detail": lines, "icon": "server"},
        {"text": "Then: other systems", "detail": ["Only after a decision", "Then through the same interface"],
         "icon": "cloud"}, {"text": "100", "slot": 5, "emphasis": "number"}], layout=PANEL)
    shapes = [sh for sh in all_shapes(Presentation(out2).slides[0].shapes) if sh.has_text_frame]
    body = next(sh for sh in shapes if sh.text_frame.paragraphs[0].text == lines[0])
    assert [p.text for p in body.text_frame.paragraphs] == lines
    kit = next(sp for sp in deck._fields(deck._kit_drawing(deck._kit_slide(PANEL_KIT)))
               if deck._cnvpr(sp).get("name") == "TextBox 904")
    kit_ppr = style(deck._text_paras(kit)[0].find(f"{deck.A}pPr"))
    for p in body.text_frame.paragraphs:
        assert style(p._p.find(f"{deck.A}pPr")) == kit_ppr  # spacing after, line spacing
        assert [r.font.size.pt for r in p.runs] == [13]
    right = next(sh for sh in shapes if sh.text_frame.paragraphs[0].text == "Only after a decision")
    assert len(right.text_frame.paragraphs) == 2
    assert deck.check_pptx(out2) == []


def test_a_detail_list_on_a_two_style_kit_shape_takes_its_second_style(tmp_path):
    out = kit_deck(tmp_path, CHEVRONS, [{"text": "Change", "detail": ["In the branch", "adjust"]}])
    sizes = run_sizes(out, "In the branch")
    assert sizes and sizes == run_sizes(out, "adjust")
    assert sizes != run_sizes(out, "Change")


def test_a_detail_list_on_a_content_slot_and_the_agenda_is_one_paragraph_each(tmp_path):
    out = one_slide(tmp_path, {"type": "content", "claim": "Two lines of detail.",
                               "elements": [{"text": "First", "detail": ["one", "two"]}, "Second"]})
    ph = next(ph for ph in Presentation(out).slides[0].placeholders if ph.placeholder_format.idx != 0)
    assert [(p.text, p.level) for p in ph.text_frame.paragraphs] == [("First", 0), ("one", 1), ("two", 1),
                                                                      ("Second", 0)]
    out = one_slide(tmp_path, {"type": "agenda", "claim": "Agenda",
                               "elements": ["Where we stand", {"text": "Target picture", "detail": ["What changes"]}, "Way"]})
    texts = [ph.text_frame.text for ph in Presentation(out).slides[0].placeholders]
    assert "Target picture\nWhat changes" in texts  # an agenda row holds one detail line


# --- the parts a kit drawing points at come along per kit ---

PICTURES = "basics#11"  # two pictures, image1 and image2 in its kit
EXTRA = "extras#1"  # one other picture, image1 in its own kit
CHART = "basics#12"  # a chart with its embedded workbook


def kit_slide_spec(ref):
    return {"type": "title-only", "library": ref, "claim": "A composition from the kit.",
            "elements": [f["text"] for f in deck.kit_fields(ref)][:7]}


def picture_blobs(shapes):
    return {sh.name: sh.image.blob for sh in all_shapes(shapes) if sh.shape_type == 13}


def test_two_kits_with_the_same_picture_part_name_keep_their_own_pictures(tmp_path):
    out = tmp_path / "two.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[kit_slide_spec(PICTURES), kit_slide_spec(EXTRA)])), out)
    prs = Presentation(out)
    for slide, ref in zip(prs.slides, (PICTURES, EXTRA)):
        built, kit = picture_blobs(slide.shapes), picture_blobs(deck._kit_slide(ref).shapes)
        assert built and all(blob == kit[name] for name, blob in built.items()), ref


def test_a_kit_chart_comes_with_its_workbook_once_per_slide(tmp_path):
    out = tmp_path / "chart.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[kit_slide_spec(CHART), kit_slide_spec(CHART)])), out)
    kit = next(sh for sh in deck._kit_slide(CHART).shapes if sh.has_chart).chart.part
    charts = [next(sh for sh in all_shapes(s.shapes) if getattr(sh, "has_chart", False)).chart.part
              for s in Presentation(out).slides]
    assert len({str(c.partname) for c in charts}) == 2  # each slide its own chart, so editing one leaves the other
    for c in charts:
        assert c.blob == kit.blob
        assert c.chart_workbook.xlsx_part.blob == kit.chart_workbook.xlsx_part.blob
    with zipfile.ZipFile(out) as z:
        assert len([n for n in z.namelist() if n.startswith("ppt/embeddings/")]) == 2
    assert deck.check_pptx(out) == []


def test_a_kit_mark_counts_only_with_a_ref_the_library_knows(tmp_path):
    out = kit_deck(tmp_path, CARDS, THREE)
    kit, n = CARDS.split("#")
    shutil.copy(deck.kit_source(kit), tmp_path / "copy.pptx")  # the same slides, outside the library
    ref = os.path.relpath(tmp_path / "copy", deck.kit_source(kit).parent)
    tamper(out, 1, f'ref="{CARDS}"', f'ref="{ref}#{n}"')
    assert any("not in the kit" in p for p in deck.check_pptx(out))


def test_xml_from_a_package_resolves_no_entity():
    root = deck._xml(b'<!DOCTYPE x [<!ENTITY e "boom">]><x>&e;</x>')
    assert "boom" not in "".join(root.itertext())


@pytest.fixture
def variant(tmp_path, plain):
    """A copy of the plain package, its manifest changed by edit(data, root), built with until the test ends."""
    def make(edit):
        root = tmp_path / "variant"
        shutil.copytree(plain.root, root)
        data = yaml.safe_load((root / "design.yaml").read_text(encoding="utf-8"))
        edit(data, root)
        (root / "design.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        deck.use(root)
        return deck.package()
    yield make
    deck.use(plain)


def test_without_chapter_and_agenda_lists_the_types_own_layouts_count(tmp_path, variant):
    def edit(data, root):
        del data["layouts"]["chapter"], data["layouts"]["agenda"]
    pkg = variant(edit)
    assert pkg.get("layouts.chapter", None) is None and pkg.get("layouts.agenda", None) is None
    assert deck._layouts_of("chapter") == {"Chapter"} and deck._layouts_of("agenda") == {"Agenda"}
    out = tmp_path / "o.pptx"
    deck.build_pptx(write_deck(tmp_path, dict(BASE, slides=[
        AGENDA, {"type": "chapter", "claim": "Target picture", "elements": ["What changes"]}])), out)
    strip = sorted(sh.name for sh in Presentation(out).slides[1].shapes if sh.name.startswith("!!agenda-"))
    assert strip == ["!!agenda-1", "!!agenda-2", "!!agenda-3"]  # the chapter still carries its strip
    assert deck.check_pptx(out) == []


def test_a_pictogram_name_with_a_dot_names_its_shape_whole(tmp_path, variant):
    def edit(data, root):
        index = root / "library" / "pictograms" / "index.json"
        entries = json.loads(index.read_text(encoding="utf-8"))
        entries["pictograms"] += [{"name": "rack.v2", "variant": v, "file": f"server-{v}.svg"}
                                  for v in ("light", "dark")]
        index.write_text(json.dumps(entries), encoding="utf-8")
    variant(edit)
    out = kit_deck(tmp_path, CHEVRONS, [{"text": "Change", "detail": "Adjust in the branch", "icon": "rack.v2"}])
    names = [sh.name for sh in all_shapes(Presentation(out).slides[0].shapes) if sh.shape_type == 13]
    assert any(re.fullmatch(r"Pictogram rack\.v2 \d+", n) for n in names), names


@pytest.mark.parametrize("name", ['R&D', 'rack "east"'])
def test_a_library_pictogram_name_with_markup_characters_names_its_shape(tmp_path, variant, name):
    def edit(data, root):
        index = root / "library" / "pictograms" / "index.json"
        entries = json.loads(index.read_text(encoding="utf-8"))
        entries["pictograms"] += [{"name": name, "variant": v, "file": f"server-{v}.svg"} for v in ("light", "dark")]
        index.write_text(json.dumps(entries), encoding="utf-8")
    variant(edit)
    out = kit_deck(tmp_path, CHEVRONS, [{"text": "Change", "detail": "Adjust in the branch", "icon": name}])
    names = [sh.name for sh in all_shapes(Presentation(out).slides[0].shapes) if sh.shape_type == 13]
    assert any(re.fullmatch(rf"Pictogram {re.escape(name)} \d+", n) for n in names), names


def test_an_own_svg_with_markup_characters_in_its_file_name_names_its_shape(tmp_path, variant, plain):
    def edit(data, root):
        data["rules"]["icon_source"] = "any"
    variant(edit)
    svg = tmp_path / 'a&b "c".svg'
    shutil.copy(deck.pictograms()["server"]["light"], svg)
    out = kit_deck(tmp_path, CHEVRONS, [{"text": "Change", "detail": "Adjust in the branch", "icon": str(svg)}])
    names = [sh.name for sh in all_shapes(Presentation(out).slides[0].shapes) if sh.shape_type == 13]
    assert any(re.fullmatch(r'Pictogram a&b "c"\.svg \d+', n) for n in names), names


@pytest.mark.parametrize("content", [b"no svg at all", b"<svg xmlns='http://www.w3.org/2000/svg'><g>"])
def test_a_pictogram_that_does_not_render_is_refused_by_name(tmp_path, variant, content):
    def edit(data, root):
        folder = root / "library" / "pictograms"
        (folder / "broken.svg").write_bytes(content)
        index = folder / "index.json"
        entries = json.loads(index.read_text(encoding="utf-8"))
        entries["pictograms"] += [{"name": "broken", "variant": v, "file": "broken.svg"} for v in ("light", "dark")]
        index.write_text(json.dumps(entries), encoding="utf-8")
    variant(edit)
    with pytest.raises(deck.DeckError, match="pictogram 'broken'.*broken.svg"):
        kit_deck(tmp_path, CHEVRONS, [{"text": "Change", "detail": "Adjust in the branch", "icon": "broken"}])
