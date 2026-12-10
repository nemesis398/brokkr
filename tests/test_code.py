"""Code on slides: colored runs from the package's syntax theme (`lang`), and code as a
freeze image (`image: true`), proven on the plain fixture package."""
import re
import shutil
import zipfile

import pytest
import yaml
from lxml import etree

from brokkr import code, deck

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402

GOLDEN = __import__("pathlib").Path(__file__).parent / "fixtures" / "golden" / "code-boxes.xml"
CODE = 'app_name: demo\napp_nr: "00"\n# Kernel first\n- name: kernel\n  version: 793'
PY = 'def greet(name):\n    # say hello\n    return "hi " + name\n\nprint(greet("Ada"), 42)'
ANSI = "\x1b[32mok\x1b[0m: [web-01]\n\x1b[33mchanged\x1b[0m: [web-02]"
needs_freeze = pytest.mark.skipif(shutil.which("freeze") is None, reason="Charm's freeze is not on PATH")


def build(tmp_path, slides, title="Code deck"):
    src, out = tmp_path / "deck.yaml", tmp_path / "o.pptx"
    src.write_text(yaml.safe_dump({"title": title, "mode": "show", "language": "en", "slides": slides},
                                  allow_unicode=True), encoding="utf-8")
    deck.build_pptx(src, out)
    return out


def one(tmp_path, element, kind="content"):
    return build(tmp_path, [{"type": kind, "claim": "The role sets two variables.", "elements": [element]}])


def code_box(out):
    return next(sh for sh in Presentation(out).slides[0].shapes
                if not sh.is_placeholder and sh.has_text_frame and sh.name.startswith("Code"))


def colored(out):
    """[(text, hex)] per paragraph of the slide's code box."""
    return [[(r.text, str(r.font.color.rgb)) for r in p.runs] for p in code_box(out).text_frame.paragraphs]


@pytest.fixture
def variant(tmp_path, plain):
    """The plain package with its code.syntax replaced, built with until the test ends."""
    def make(syntax):
        root = tmp_path / "variant"
        shutil.copytree(plain.root, root)
        data = yaml.safe_load((root / "design.yaml").read_text(encoding="utf-8"))
        data["code"]["syntax"] = syntax
        (root / "design.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        deck.use(root)
        return deck.package()
    yield make
    deck.use(plain)


# --- without lang: today's output, byte for byte --------------------------------

def test_without_lang_the_code_boxes_are_byte_identical_to_before(tmp_path):
    out = build(tmp_path, [
        {"type": "content", "claim": "The role sets two variables.",
         "elements": ["The role sets two variables:", {"text": CODE, "code": True}]},
        {"type": "two-content", "claim": "Two runs.",
         "elements": ["Left", {"text": "Run 1: changed=1", "slot": 2, "code": True},
                      {"text": "Run 2: changed=0", "slot": 2, "code": True, "click": True}]}], title="Golden")
    boxes = []
    with zipfile.ZipFile(out) as z:
        for n in (1, 2):
            root = etree.fromstring(z.read(f"ppt/slides/slide{n}.xml"))
            boxes += [etree.tostring(sp) for sp in root.iter("{*}sp")
                      if sp.find(".//{*}cNvPr").get("name").startswith("Code")]
    assert b"\n".join(boxes) + b"\n" == GOLDEN.read_bytes()


# --- lang: colored runs ------------------------------------------------------------

def test_lang_colors_each_token_from_the_packages_syntax_map(tmp_path):
    pkg = deck.package()
    out = one(tmp_path, {"text": CODE, "code": True, "lang": "yaml"})
    lines = colored(out)
    assert ["".join(t for t, _ in line) for line in lines] == CODE.split("\n")
    color = {t.strip(): c for line in lines for t, c in line if t.strip()}
    key, string, text = pkg.color("accent_soft"), pkg.color("signal"), pkg.color("on_ground")
    assert color["app_name"] == color["name"] == color["version"] == key  # Name.Tag
    assert color['"00"'] == string  # Literal.String
    assert color["# Kernel first"] == string  # Comment
    assert color[":"] == text  # punctuation has no entry: the code's text color
    assert {r.font.name for r in code_box(out).text_frame.paragraphs[0].runs} == {pkg.get("code.font")}
    assert deck.check_pptx(out) == []


def test_python_tokens_fall_back_to_their_parent_types_entry(tmp_path):
    pkg = deck.package()
    out = one(tmp_path, {"text": PY, "code": True, "lang": "python"})
    lines = colored(out)
    assert ["".join(t for t, _ in line) for line in lines] == PY.split("\n")
    color = {t.strip(): c for line in lines for t, c in line if t.strip()}
    assert color["def"] == color["return"] == pkg.color("accent_soft")  # Keyword
    assert color["print"] == pkg.color("accent_soft")  # Name.Builtin
    assert color["42"] == pkg.color("signal")  # Literal.Number.Integer -> Literal.Number
    assert color["# say hello"] == pkg.color("signal")  # Comment.Single -> Comment
    greet = next(c for line in lines for t, c in line if "greet" in t)
    assert greet == pkg.color("on_ground")  # Name.Function: no entry up to Token, the text color
    assert deck.check_pptx(out) == []


def test_runs_keep_every_character_and_merge_neighbors_of_one_color():
    pkg = deck.package()
    text = "  - name: web\n\n    port: 8080   "
    lines = code.runs(text, "yaml", pkg)
    assert ["".join(t for t, _ in line) for line in lines] == text.split("\n")
    for line in lines:
        assert all(a[1] != b[1] for a, b in zip(line, line[1:]))


def test_a_pygments_style_name_colors_from_that_style(tmp_path, variant):
    from pygments.styles import get_style_by_name
    from pygments.token import Keyword
    variant("monokai")
    out = one(tmp_path, {"text": PY, "code": True, "lang": "python"})
    color = {t.strip(): c for line in colored(out) for t, c in line if t.strip()}
    assert color["def"] == get_style_by_name("monokai").style_for_token(Keyword)["color"].upper()
    assert deck.check_pptx(out) == []  # the style's colors are allowed inside a code box
    with zipfile.ZipFile(out) as z:
        xml = z.read("ppt/slides/slide1.xml").decode()
    assert color["def"] in xml


def test_a_style_color_on_a_code_boxs_fill_is_refused(tmp_path, variant):
    variant("monokai")
    out = one(tmp_path, {"text": PY, "code": True, "lang": "python"})
    keyword = {t.strip(): c for line in colored(out) for t, c in line if t.strip()}["def"]
    with zipfile.ZipFile(out) as zin:
        items = {i.filename: zin.read(i.filename) for i in zin.infolist()}
    root = etree.fromstring(items["ppt/slides/slide1.xml"])
    sp = next(sp for sp in root.iter("{*}sp") if sp.find(".//{*}cNvPr").get("name").startswith("Code"))
    sp.find("{*}spPr/{*}solidFill/{*}srgbClr").set("val", keyword)  # the box fill, not a run
    items["ppt/slides/slide1.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8",
                                                    standalone=True)
    with zipfile.ZipFile(out, "w") as zout:
        for name, data in items.items():
            zout.writestr(name, data)
    assert [p for p in deck.check_pptx(out) if keyword in p] == [
        f"slide 1: color #{keyword} is not in the package's tokens"]


def test_a_style_color_outside_a_code_box_is_still_refused(tmp_path, variant):
    variant("monokai")
    out = one(tmp_path, {"text": PY, "code": True, "lang": "python"})
    keyword = {t.strip(): c for line in colored(out) for t, c in line if t.strip()}["def"]
    out2 = build(tmp_path, [{"type": "content", "claim": "Plain text.", "elements": ["Plain"]}])
    with zipfile.ZipFile(out2) as zin:
        items = {i.filename: zin.read(i.filename) for i in zin.infolist()}
    xml = items["ppt/slides/slide1.xml"].decode()
    xml = xml.replace("<a:t>Plain</a:t>", f'<a:rPr><a:solidFill><a:srgbClr val="{keyword}"/></a:solidFill>'
                                         f'</a:rPr><a:t>Plain</a:t>', 1)
    items["ppt/slides/slide1.xml"] = xml.encode()
    with zipfile.ZipFile(out2, "w") as zout:
        for name, data in items.items():
            zout.writestr(name, data)
    assert any(keyword in p for p in deck.check_pptx(out2))


def test_an_unknown_lexer_is_refused_by_name(tmp_path):
    with pytest.raises(deck.DeckError, match="lang 'no-such-language'.*Pygments"):
        one(tmp_path, {"text": CODE, "code": True, "lang": "no-such-language"})


def test_lang_and_image_belong_to_code_only(tmp_path):
    with pytest.raises(deck.DeckError, match="lang"):
        one(tmp_path, {"text": "Plain", "lang": "yaml"})
    with pytest.raises(deck.DeckError, match="image"):
        one(tmp_path, {"text": "Plain", "image": True})
    with pytest.raises(deck.DeckError, match="image is true or false"):
        one(tmp_path, {"text": CODE, "code": True, "image": "yes"})
    with pytest.raises(deck.DeckError, match="lang is"):
        one(tmp_path, {"text": CODE, "code": True, "lang": 3})


@pytest.mark.parametrize("syntax, match", [
    ("no-such-style", "no Pygments style 'no-such-style'"),
    ({"Keyword": "no-such-color"}, "no-such-color"),
    ({"Keywrd": "signal"}, "'Keywrd' is no Pygments token type"),
    (["Keyword"], "a Pygments style name or a map"),
    ({"Keyword": ["signal"]}, "Keyword: .* is not a color name"),
    ({"Keyword": {"hex": "#FF0000"}}, "Keyword: .* is not a color name"),
])
def test_a_bad_syntax_theme_is_refused_by_name(tmp_path, variant, syntax, match):
    variant(syntax)
    with pytest.raises(deck.DeckError, match=f"code.syntax.*{match}|{match}"):
        one(tmp_path, {"text": CODE, "code": True, "lang": "yaml"})


def test_a_missing_syntax_theme_is_refused_only_when_lang_asks_for_it(tmp_path, variant):
    variant(None)
    one(tmp_path, {"text": CODE, "code": True})
    with pytest.raises(deck.DeckError, match="code.syntax"):
        one(tmp_path, {"text": CODE, "code": True, "lang": "yaml"})


def test_ansi_needs_image_and_escapes_need_ansi(tmp_path):
    with pytest.raises(deck.DeckError, match="ansi.*image: true"):
        one(tmp_path, {"text": ANSI, "code": True, "lang": "ansi"})
    with pytest.raises(deck.DeckError, match="control character"):
        one(tmp_path, {"text": ANSI, "code": True, "lang": "console", "image": True})


# --- image: true, through freeze -----------------------------------------------------

def picture(out):
    slide = Presentation(out).slides[0]
    pic = next(sh for sh in slide.shapes if sh.shape_type is not None and sh.name.startswith("Code image"))
    blip = pic._element.find(f"{deck.P}blipFill/{deck.A}blip")
    png = slide.part.related_part(blip.get(f"{deck.R}embed"))
    svg_blip = blip.find(f"{deck.A}extLst/{deck.A}ext/{{{deck.ASVG}}}svgBlip")
    svg = slide.part.related_part(svg_blip.get(f"{deck.R}embed"))
    return slide, pic, png, svg


@needs_freeze
def test_image_embeds_freezes_svg_and_a_png_like_a_pictogram(tmp_path):
    pkg = deck.package()
    out = one(tmp_path, {"text": CODE, "code": True, "lang": "yaml", "image": True})
    slide, pic, png, svg = picture(out)
    assert png.content_type == "image/png" and png.blob[:8] == b"\x89PNG\r\n\x1a\n"
    assert svg.content_type == "image/svg+xml"
    text = svg.blob.decode()
    assert f'font-family="{pkg.get("code.font")}, monospace"' in text  # a monospace font where it is missing
    assert not re.search(r"<tspan\b[^>]*/>", text)  # an empty run breaks ONLYOFFICE's lines apart
    fills = {f.upper() for f in re.findall(r'fill="#([0-9A-Fa-f]{6})"', text)}
    assert {pkg.color("ground"), pkg.color("accent_soft"), pkg.color("signal"), pkg.color("on_ground")} <= fills
    body = next(ph for ph in slide.slide_layout.placeholders if ph.placeholder_format.idx == 10)
    assert pic.left == body.left and pic.top == body.top
    assert pic.width <= body.width and pic.top + pic.height <= body.top + body.height
    from PIL import Image
    import io
    w, h = Image.open(io.BytesIO(png.blob)).size
    assert abs(w / h - pic.width / pic.height) < 0.02 and w >= pic.width / 12700 * 2  # sharp at 2x
    assert not any(sh.name.startswith("Code ") and sh.has_text_frame for sh in slide.shapes)
    assert deck.check_pptx(out) == []


@needs_freeze
def test_terminal_output_keeps_its_own_ansi_colors(tmp_path):
    pkg = deck.package()
    out = one(tmp_path, {"text": ANSI, "code": True, "lang": "ansi", "image": True})
    text = picture(out)[3].blob.decode()
    fills = {f.upper() for f in re.findall(r'fill="#([0-9A-Fa-f]{6})"', text)}
    assert pkg.color("on_ground") in fills and len(fills - {pkg.color("ground"), pkg.color("on_ground")}) >= 2
    assert "\x1b" not in text and "ok" in text and not re.search(r"<tspan\b[^>]*/>", text)


@needs_freeze
def test_an_image_below_text_stacks_and_takes_a_click(tmp_path):
    out = build(tmp_path, [{"type": "content", "claim": "Two runs.", "elements": [
        "The role runs twice:", {"text": "Run 1: changed=1", "code": True, "lang": "yaml", "image": True},
        {"text": "Run 2: changed=0", "code": True, "lang": "yaml", "image": True, "click": True}]}])
    slide = Presentation(out).slides[0]
    pics = [sh for sh in slide.shapes if sh.name.startswith("Code image")]
    assert len(pics) == 2 and pics[0].top + pics[0].height < pics[1].top
    assert str(pics[1].shape_id) in {t.get("spid") for t in slide._element.iter(f"{deck.P}spTgt")}
    assert deck.check_pptx(out) == []


@needs_freeze
def test_an_image_that_does_not_fit_its_slot_is_refused(tmp_path):
    with pytest.raises(deck.DeckError, match="shorten"):
        one(tmp_path, {"text": "\n".join(f"k{i}: v" for i in range(30)), "code": True, "lang": "yaml",
                       "image": True})


def test_image_without_freeze_is_refused_by_name(tmp_path, monkeypatch):
    monkeypatch.setattr(code.shutil, "which", lambda name: None)
    with pytest.raises(deck.DeckError, match="freeze.*charm-freeze"):
        one(tmp_path, {"text": CODE, "code": True, "lang": "yaml", "image": True})


@needs_freeze
def test_freeze_does_not_wait_on_an_open_stdin():
    import os
    read, write = os.pipe()  # a stdin that never ends, as under a backgrounded shell
    saved = os.dup(0)
    os.dup2(read, 0)
    try:
        svg, w, h = code.freeze_svg(code.to_ansi([[("a: b", "FFFFFF")]]), deck.package(), 18, 11)
    finally:
        os.dup2(saved, 0)
        for fd in (saved, read, write):
            os.close(fd)
    assert b"a: b" in svg and w > 0 and h > 0


# --- freeze and rsvg-convert failing: refused by name, the element named ----------------

FREEZE_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="40">'
              '<g font-family="x" fill="#000000"><text><tspan>a: b</tspan></text></g></svg>')

FREEZE_SVG_NO_SIZE = FREEZE_SVG.replace(' width="120" height="40"', "")


def fake(tmp_path, monkeypatch, name, body):
    """A Python script named `name` first on PATH; `out` is its --output argument."""
    import os
    import sys
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    exe = bindir / name
    exe.write_text(f"#!{sys.executable}\nimport sys, time\nargs = sys.argv[1:]\n"
                   f"out = args[args.index('--output') + 1] if '--output' in args else None\n{body}\n")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")


@pytest.mark.parametrize("body, match", [
    ("time.sleep(30)", "freeze did not finish within 0.5 s"),
    ("sys.stderr.write('no such font\\n'); sys.exit(3)", r"freeze failed \(3\): no such font"),
    ("sys.exit(0)", "freeze finished but wrote no SVG"),
    (f"open(out, 'w').write({FREEZE_SVG_NO_SIZE!r})",
     "freeze wrote an SVG without its width and height"),
])
def test_a_failing_freeze_is_refused_naming_the_element(tmp_path, monkeypatch, body, match):
    fake(tmp_path, monkeypatch, "freeze", body)
    monkeypatch.setattr(code, "FREEZE_TIMEOUT", 0.5)
    with pytest.raises(deck.DeckError, match=f"^slide 1, element 2: {match}"):
        build(tmp_path, [{"type": "content", "claim": "The role sets two variables.", "elements": [
            "The role sets two variables:", {"text": CODE, "code": True, "lang": "yaml", "image": True}]}])


def test_a_failing_rsvg_convert_is_refused_naming_the_element(tmp_path, monkeypatch):
    import sys
    fake(tmp_path, monkeypatch, "freeze", f"open(out, 'w').write({FREEZE_SVG!r})")
    fake(tmp_path, monkeypatch, "rsvg-convert", "sys.stderr.write('cannot parse\\n'); sys.exit(1)")
    monkeypatch.setitem(sys.modules, "cairosvg", None)  # import cairosvg raises ImportError
    with pytest.raises(deck.DeckError, match=r"^slide 1, element 1: rsvg-convert failed \(1\): cannot parse"):
        one(tmp_path, {"text": CODE, "code": True, "lang": "yaml", "image": True})
