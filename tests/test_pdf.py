"""The PDF output: the builder's PDF kept, its page count and its fonts checked."""
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml
from PIL import Image

from brokkr import deck, doc, sheet
from brokkr.__main__ import main
from brokkr.officefonts import office_fonts

pytest.importorskip("pptx")
pytest.importorskip("docx")
pytest.importorskip("openpyxl")

needs_poppler = pytest.mark.skipif(shutil.which("pdfinfo") is None, reason="pdfinfo (poppler-utils) is not on PATH")

DECK = {"title": "Test deck", "mode": "show", "language": "en",
        "slides": [{"type": "content", "claim": "One point stands.", "elements": ["a"]},
                   {"type": "content", "claim": "Another one stands.", "elements": ["b"]}]}
SOURCES = {
    "deck": DECK,
    "doc": {"title": "A note", "language": "en", "blocks": [{"type": "paragraph", "text": "One line."}]},
    "sheet": {"title": "A book", "language": "en",
              "sheets": [{"name": "One", "columns": [{"name": "Item"}], "rows": [["a"]]}]}}
EXT = {"deck": "pptx", "doc": "docx", "sheet": "xlsx"}
MODULE = {"deck": deck, "doc": doc, "sheet": sheet}

FONT_TABLE = """name                                 type              encoding         emb sub uni object ID
------------------------------------ ----------------- ---------------- --- --- --- ---------
{rows}
"""


def font_row(name, emb="yes"):
    return f"{name:<36} TrueType          WinAnsi          {emb}  yes yes     12  0"


def make_pdf(path, pages):
    imgs = [Image.new("RGB", (100, 100), "white") for _ in range(pages)]
    imgs[0].save(path, save_all=True, append_images=imgs[1:])
    return path


def write_script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """A `podman` that hands back a prepared PDF and a `pdffonts` that prints a prepared table."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_script(bin_dir / "podman", 'for a in "$@"; do case "$a" in *:/work:Z) d="${a%%:/work:Z}";; esac; done\n'
                 'cp "$FAKE_PDF" "$d/out.pdf"\n')
    write_script(bin_dir / "pdffonts", 'cat "$FAKE_FONTS"\n')
    monkeypatch.setenv("PATH", f"{bin_dir}:{__import__('os').environ['PATH']}")

    def setup(pages, fonts=()):
        monkeypatch.setenv("FAKE_PDF", str(make_pdf(tmp_path / "fake.pdf", pages)))
        (tmp_path / "fonts.txt").write_text(FONT_TABLE.format(rows="\n".join(fonts)))
        monkeypatch.setenv("FAKE_FONTS", str(tmp_path / "fonts.txt"))
    return setup


def with_fonts(plain, tmp_path, monkeypatch, fonts=None, theme_fonts=None):
    """A copy of the fixture package whose tokens name fonts; returns its directory and restores the package in use."""
    import json
    root = tmp_path / "pkg"
    root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(plain.root, root)
    tokens = json.loads((root / "tokens.json").read_text(encoding="utf-8"))
    if fonts:
        tokens["fonts"] = fonts
    if theme_fonts:
        tokens["theme"]["fonts"] = theme_fonts
    (root / "tokens.json").write_text(json.dumps(tokens), encoding="utf-8")
    monkeypatch.setattr(deck, "_PACKAGE", deck._PACKAGE)
    return root


def serif_package(tmp_path, fonts=None):
    """The serif fixture's paper flavor, with a display font a document never sets; returns its directory."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("serif_build", Path(__file__).parent / "fixtures" / "serif" / "build.py")
    serif = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serif)
    return serif.build(tmp_path / "serif", fonts) / "paper"


def rewrite(path, edit):
    """Rewrite one office file: `edit(name, data)` gives the new bytes of each part."""
    import zipfile
    with zipfile.ZipFile(path) as z:
        parts = [(i, edit(i.filename, z.read(i.filename))) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in parts:
            z.writestr(info.filename, data)
    return path


def name_font(path, font):
    """Make every style of a docx or every font of an xlsx name `font`, or none when `font` is None."""
    from lxml import etree
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def edit(name, data):
        if name == "word/styles.xml":
            root = etree.fromstring(data)
            for r in list(root.iter(W + "rFonts")):
                if font is None:
                    r.getparent().remove(r)
                else:
                    r.attrib.clear()
                    r.set(W + "ascii", font)
                    r.set(W + "hAnsi", font)
            return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        if name == "xl/styles.xml":
            new = b'<name val="%s"/>' % font.encode() if font else b""
            return re.sub(rb'<name val="[^"]*"\s*/>', new, data)
        return data
    return rewrite(path, edit)


def handmade_package(plain, tmp_path, font, theme_fonts=None):
    """A package whose templates were made by hand: they name `font`, the tokens another one (a brand font the
    templates never use) or none."""
    import json
    root = tmp_path / "hand"
    shutil.copytree(plain.root, root)
    for template in ("doc-template.docx", "sheet-template.xltx"):
        name_font(next(root.rglob(template)), font)
    if theme_fonts:
        tokens = json.loads((root / "tokens.json").read_text(encoding="utf-8"))
        tokens["theme"]["fonts"] = theme_fonts
        (root / "tokens.json").write_text(json.dumps(tokens), encoding="utf-8")
    return root


def built(plain, tmp_path, tool):
    src = tmp_path / f"{tool}-src.yaml"
    src.write_text(yaml.safe_dump(SOURCES[tool]), encoding="utf-8")
    out = tmp_path / f"good.{EXT[tool]}"
    assert main([tool, "build", "--package", str(plain.root), str(src), str(out)]) == 0
    return out


def refused(argv):
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert isinstance(e.value.code, str) and "\n" not in e.value.code and "Traceback" not in e.value.code
    return e.value.code


@needs_poppler
@pytest.mark.parametrize("tool", SOURCES)
def test_pdf_keeps_the_builders_pdf(plain, tmp_path, fake, tool):
    src = built(plain, tmp_path, tool)
    fake(2 if tool == "deck" else 1, [font_row("ABCDEF+" + f.replace(" ", "")) for f in office_fonts(src, EXT[tool])])
    out = tmp_path / "out" / "x.pdf"
    assert main([tool, "pdf", "--package", str(plain.root), str(src), str(out)]) == 0
    assert out.read_bytes().startswith(b"%PDF")


@needs_poppler
def test_the_deck_pdf_needs_a_page_per_slide(plain, tmp_path, fake):
    fake(3)
    out = tmp_path / "x.pdf"
    msg = refused(["deck", "pdf", "--package", str(plain.root), str(built(plain, tmp_path, "deck")), str(out)])
    assert "3 pages" in msg and "2 slides" in msg
    assert not out.exists()


@needs_poppler
@pytest.mark.parametrize("tool", ["doc", "sheet"])
def test_a_document_pdf_has_at_least_one_page(plain, tmp_path, fake, tool, monkeypatch):
    fake(1)
    monkeypatch.setattr(deck, "pdf_pages", lambda path, error=None: 0)
    msg = refused([tool, "pdf", "--package", str(plain.root), str(built(plain, tmp_path, tool)), str(tmp_path / "x.pdf")])
    assert "no page" in msg


def mixed_package(tmp_path):
    """The serif fixture's paper flavor with a sans heading font and a serif body font."""
    import importlib.util
    from dataclasses import replace

    from brokkr import builder
    spec = importlib.util.spec_from_file_location("serif_build", Path(__file__).parent / "fixtures" / "serif" / "build.py")
    serif = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serif)
    s = serif.spec()
    s = replace(s, fonts=replace(s.fonts, heading="DejaVu Sans"))
    return builder.build(s, tmp_path / "mixed") / "paper"


def built_in(root, tmp_path, tool):
    src = tmp_path / f"{tool}-src.yaml"
    src.write_text(yaml.safe_dump(SOURCES[tool]), encoding="utf-8")
    out = tmp_path / f"good.{EXT[tool]}"
    assert main([tool, "build", "--package", str(root), str(src), str(out)]) == 0
    return out


@needs_poppler
def test_a_doc_pdf_demands_its_heading_and_body_font(plain, tmp_path, fake):
    """The shared builder's template sets the heading font on the title and headings, the body font on the rest."""
    root = mixed_package(tmp_path)
    src = built_in(root, tmp_path, "doc")
    out = tmp_path / "x.pdf"
    fake(1, [font_row("ABCDEF+DejaVuSans-Bold"), font_row("GHIJKL+DejaVuSerif")])
    assert main(["doc", "pdf", "--package", str(root), str(src), str(out)]) == 0
    fake(1, [font_row("ABCDEF+DejaVuSans-Bold"), font_row("GHIJKL+Other")])
    out.unlink()
    msg = refused(["doc", "pdf", "--package", str(root), str(src), str(out)])
    assert "DejaVu Serif" in msg and "DejaVu Sans" not in msg
    assert not out.exists()


@needs_poppler
@pytest.mark.parametrize("missing, embedded", [("DejaVu Sans", "DejaVuSerif"), ("DejaVu Serif", "DejaVuSans")])
def test_a_doc_demands_each_of_its_fonts_on_its_own(plain, tmp_path, fake, missing, embedded):
    root = mixed_package(tmp_path)
    src = built_in(root, tmp_path, "doc")
    fake(1, [font_row("ABCDEF+" + embedded)])
    msg = refused(["doc", "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")])
    assert repr(missing) in msg


@needs_poppler
def test_a_sheet_demands_only_its_body_font(plain, tmp_path, fake):
    """Every cell style of the sheet template is in the body font; the heading font is never set."""
    root = mixed_package(tmp_path)
    src = built_in(root, tmp_path, "sheet")
    out = tmp_path / "x.pdf"
    fake(1, [font_row("GHIJKL+DejaVuSerif")])
    assert main(["sheet", "pdf", "--package", str(root), str(src), str(out)]) == 0
    fake(1, [font_row("ABCDEF+DejaVuSans")])
    out.unlink()
    assert "DejaVu Serif" in refused(["sheet", "pdf", "--package", str(root), str(src), str(out)])


@needs_poppler
@pytest.mark.parametrize("tool", ["doc", "sheet"])
def test_a_hand_made_template_is_checked_by_the_fonts_it_names(plain, tmp_path, fake, tool):
    """The tokens name a brand font the hand-made template never uses: the PDF needs the template's font only."""
    root = handmade_package(plain, tmp_path, "Hand Sans", {"major": "Brand Sans", "minor": "Brand Sans"})
    src = built_in(root, tmp_path, tool)
    out = tmp_path / "x.pdf"
    fake(1, [font_row("ABCDEF+HandSans")])
    assert main([tool, "pdf", "--package", str(root), str(src), str(out)]) == 0
    fake(1, [font_row("ABCDEF+BrandSans")])
    out.unlink()
    msg = refused([tool, "pdf", "--package", str(root), str(src), str(out)])
    assert "Hand Sans" in msg and "Brand Sans" not in msg
    assert not out.exists()


@needs_poppler
def test_a_style_nothing_uses_is_not_demanded(plain, tmp_path, fake):
    """A template style that names its own font counts only where the document uses it."""
    from lxml import etree
    root = handmade_package(plain, tmp_path, "Hand Sans")
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

    def add_style(name, data):
        if name != "word/styles.xml":
            return data
        tree = etree.fromstring(data)
        tree.append(etree.fromstring(
            f'<w:style xmlns:w="{ns}" w:type="paragraph" w:customStyle="1" w:styleId="Unused">'
            '<w:name w:val="Unused"/><w:basedOn w:val="Normal"/><w:rPr><w:rFonts w:ascii="Unused Mono" '
            'w:hAnsi="Unused Mono"/></w:rPr></w:style>'))
        return etree.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True)
    rewrite(next(root.rglob("doc-template.docx")), add_style)
    src = built_in(root, tmp_path, "doc")
    fake(1, [font_row("ABCDEF+HandSans")])
    assert main(["doc", "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")]) == 0


@needs_poppler
@pytest.mark.parametrize("tool", ["doc", "sheet"])
@pytest.mark.parametrize("fonts, theme_fonts", [
    (None, "Plain Sans"),
    (None, ["Plain Sans", "Plain Serif"]),
    ({"body": "Plain Sans", "mono": ["Plain Serif"]}, None),
    ({"body": "Plain Sans"}, {"display": "Plain Serif"}),
    (None, {"major": "Plain Sans", "minor": "Plain Serif"})])
def test_a_file_that_names_no_font_is_checked_by_the_tokens(plain, tmp_path, fake, monkeypatch, tool, fonts, theme_fonts):
    """Nothing to read in the file: the fail-closed walk of 0.4.1 over the tokens, the slots when it has them."""
    src = name_font(built(plain, tmp_path, tool), None)
    root = with_fonts(plain, tmp_path, monkeypatch, fonts, theme_fonts)
    deck.use(root)
    slots = deck.OFFICE_FONT_SLOTS if tool == "doc" else deck.SHEET_FONT_SLOTS
    wanted = deck.token_fonts(slots)
    assert wanted
    fake(1, [font_row("ABCDEF+Other")])
    msg = refused([tool, "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")])
    assert all(repr(f) in msg for f in wanted)


@needs_poppler
@pytest.mark.parametrize("tool", ["doc", "sheet"])
def test_a_document_needs_only_the_fonts_its_template_uses(plain, tmp_path, fake, tool):
    """The serif fixture names a display font for the title layouts' script line; a doc or sheet never sets it."""
    root = serif_package(tmp_path)
    src = tmp_path / f"{tool}-src.yaml"
    src.write_text(yaml.safe_dump(SOURCES[tool]), encoding="utf-8")
    out = tmp_path / f"good.{EXT[tool]}"
    assert main([tool, "build", "--package", str(root), str(src), str(out)]) == 0
    fake(1, [font_row("ABCDEF+DejaVuSerif"), font_row("GHIJKL+DejaVuSerif-Bold")])
    pdf_out = tmp_path / "x.pdf"
    assert main([tool, "pdf", "--package", str(root), str(out), str(pdf_out)]) == 0
    assert pdf_out.exists()
    fake(1, [font_row("GHIJKL+Other")])  # the heading and body font still count
    assert "DejaVu Serif" in refused([tool, "pdf", "--package", str(root), str(out), str(tmp_path / "y.pdf")])


@needs_poppler
def test_a_deck_still_needs_the_display_font(plain, tmp_path, fake):
    """The master's title layouts set the display font, so a deck's PDF must embed it."""
    root = serif_package(tmp_path)
    src = tmp_path / "deck-src.yaml"
    src.write_text(yaml.safe_dump(SOURCES["deck"]), encoding="utf-8")
    out = tmp_path / "good.pptx"
    assert main(["deck", "build", "--package", str(root), str(src), str(out)]) == 0
    fake(2, [font_row("ABCDEF+DejaVuSerif")])
    assert "DejaVu Serif Condensed" in refused(["deck", "pdf", "--package", str(root), str(out), str(tmp_path / "x.pdf")])
    fake(2, [font_row("ABCDEF+DejaVuSerif"), font_row("GHIJKL+DejaVuSerifCondensed")])
    assert main(["deck", "pdf", "--package", str(root), str(out), str(tmp_path / "x.pdf")]) == 0


@needs_poppler
def test_a_font_that_is_not_embedded_counts_as_missing(plain, tmp_path, fake, monkeypatch):
    root = handmade_package(plain, tmp_path, "Plain Sans")
    src = built_in(root, tmp_path, "doc")
    fake(1, [font_row("ABCDEF+PlainSans", emb="no")])
    msg = refused(["doc", "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")])
    assert "Plain Sans" in msg


def test_fonts_come_from_the_tokens_only(plain, tmp_path, monkeypatch):
    deck.use(plain)
    assert deck.token_fonts() == []
    deck.use(with_fonts(plain, tmp_path, monkeypatch, {"a": "One Font", "b": ["Two", "One Font"]}, {"minor": "Three"}))
    assert deck.token_fonts() == ["One Font", "Three", "Two"]
    assert deck.token_fonts(deck.OFFICE_FONT_SLOTS) == ["Three"]
    assert deck.token_fonts(deck.SHEET_FONT_SLOTS) == ["Three"]
    deck.use(with_fonts(plain, tmp_path / "two", monkeypatch, {"a": "One"}, {"major": "Two", "minor": "Three", "display": "Four"}))
    assert deck.token_fonts(deck.OFFICE_FONT_SLOTS) == ["Three", "Two"]
    assert deck.token_fonts(deck.SHEET_FONT_SLOTS) == ["Three"]


@needs_poppler
def test_pdffonts_missing_is_one_line_when_fonts_are_named(plain, tmp_path, fake, monkeypatch):
    root = handmade_package(plain, tmp_path, "Plain Sans")
    src = built_in(root, tmp_path, "doc")
    fake(1)
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda n, *a, **k: None if n == "pdffonts" else real(n, *a, **k))
    msg = refused(["doc", "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")])
    assert "pdffonts" in msg


@pytest.mark.parametrize("tool", SOURCES)
def test_pdf_without_podman_is_one_line(plain, tmp_path, monkeypatch, tool):
    src = built(plain, tmp_path, tool)
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda n, *a, **k: None if n == "podman" else real(n, *a, **k))
    assert "podman" in refused([tool, "pdf", "--package", str(plain.root), str(src), str(tmp_path / "x.pdf")])


@pytest.mark.parametrize("tool", SOURCES)
def test_pdf_of_the_wrong_type_is_one_line(plain, tmp_path, tool):
    bad = tmp_path / f"bad.{EXT[tool]}"
    bad.write_bytes(b"no office file\n")
    assert str(bad) in refused([tool, "pdf", "--package", str(plain.root), str(bad), str(tmp_path / "x.pdf")])


@needs_poppler
@pytest.mark.parametrize("tool", SOURCES)
def test_render_goes_through_the_same_pdf_function(plain, tmp_path, fake, monkeypatch, tool):
    fake(2 if tool == "deck" else 1)
    calls = []
    real = deck.builder_pdf
    monkeypatch.setattr(deck, "builder_pdf", lambda *a, **k: calls.append(a) or real(*a, **k))
    monkeypatch.setattr(doc, "builder_pdf", deck.builder_pdf)
    pngs = MODULE[tool].render(built(plain, tmp_path, tool), tmp_path / "png")
    assert calls and pngs


@pytest.mark.skipif(not (shutil.which("podman") and shutil.which("pdfinfo") and deck.morph_test.BUILDER_DIR.exists()),
                    reason="needs podman, pdfinfo and the Document Builder (BROKKR_BUILDER_DIR)")
@pytest.mark.parametrize("tool", SOURCES)
def test_the_real_builder_writes_a_pdf(plain, tmp_path, tool):
    out = tmp_path / "x.pdf"
    root = plain.root
    if tool != "deck":  # the plain templates name Calibri, which the container lacks: the shared builder's, in DejaVu
        if not os.environ.get("BROKKR_TEST_SERIF_DIR"):
            pytest.skip("BROKKR_TEST_SERIF_DIR (DejaVu's truetype folder) is not set")
        root = serif_package(tmp_path, os.environ["BROKKR_TEST_SERIF_DIR"])
    assert main([tool, "pdf", "--package", str(root), str(built_in(root, tmp_path, tool)), str(out)]) == 0
    pages = subprocess.run(["pdfinfo", str(out)], capture_output=True, text=True).stdout
    assert any(l.startswith("Pages:") and int(l.split()[1]) >= 1 for l in pages.splitlines())


def test_the_fonts_a_file_names_come_from_its_styles_and_theme(plain, tmp_path):
    """python-docx's default template sets its fonts by theme slot: the theme's names are the fonts."""
    assert office_fonts(built(plain, tmp_path, "doc"), "docx") == ["Calibri", "Cambria"]
    assert office_fonts(built(plain, tmp_path, "sheet"), "xlsx") == ["Calibri"]
    assert office_fonts(name_font(built(plain, tmp_path, "doc"), "One Font"), "docx") == ["One Font"]


@pytest.mark.parametrize("fmt", ["docx", "xlsx", "pptx"])
def test_a_file_that_cannot_be_read_names_no_font(tmp_path, fmt):
    bad = tmp_path / f"bad.{fmt}"
    bad.write_bytes(b"no office file\n")
    assert office_fonts(bad, fmt) == [] and office_fonts(tmp_path / "missing", fmt) == []
