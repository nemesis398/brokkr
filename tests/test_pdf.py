"""The PDF output: the builder's PDF kept, its page count and its fonts checked."""
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml
from PIL import Image

from brokkr import deck, doc, sheet
from brokkr.__main__ import main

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


def serif_package(tmp_path):
    """The serif fixture's paper flavor, with a display font a document never sets; returns its directory."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("serif_build", Path(__file__).parent / "fixtures" / "serif" / "build.py")
    serif = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serif)
    return serif.build(tmp_path / "serif", None) / "paper"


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
    fake(2 if tool == "deck" else 1)
    out = tmp_path / "out" / "x.pdf"
    assert main([tool, "pdf", "--package", str(plain.root), str(built(plain, tmp_path, tool)), str(out)]) == 0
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


@needs_poppler
def test_a_doc_pdf_demands_its_heading_and_body_font(plain, tmp_path, fake, monkeypatch):
    src = built(plain, tmp_path, "doc")
    root = with_fonts(plain, tmp_path, monkeypatch, theme_fonts={"major": "Plain Sans", "minor": "Plain Serif"})
    out = tmp_path / "x.pdf"
    fake(1, [font_row("ABCDEF+PlainSans-Bold"), font_row("GHIJKL+PlainSerif")])
    assert main(["doc", "pdf", "--package", str(root), str(src), str(out)]) == 0
    fake(1, [font_row("ABCDEF+PlainSans-Bold"), font_row("GHIJKL+Other")])
    out.unlink()
    msg = refused(["doc", "pdf", "--package", str(root), str(src), str(out)])
    assert "Plain Serif" in msg and "Plain Sans" not in msg
    assert not out.exists()


@needs_poppler
@pytest.mark.parametrize("missing, embedded", [("Plain Sans", "PlainSerif"), ("Plain Serif", "PlainSans")])
def test_a_doc_demands_each_of_major_and_minor_on_its_own(plain, tmp_path, fake, monkeypatch, missing, embedded):
    src = built(plain, tmp_path, "doc")
    root = with_fonts(plain, tmp_path, monkeypatch, theme_fonts={"major": "Plain Sans", "minor": "Plain Serif"})
    fake(1, [font_row("ABCDEF+" + embedded)])
    msg = refused(["doc", "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")])
    assert repr(missing) in msg


@needs_poppler
def test_a_sheet_demands_only_its_body_font(plain, tmp_path, fake, monkeypatch):
    """Every cell style of the sheet template is in the body font; the heading font is never set."""
    src = built(plain, tmp_path, "sheet")
    root = with_fonts(plain, tmp_path, monkeypatch, theme_fonts={"major": "Plain Sans", "minor": "Plain Serif"})
    out = tmp_path / "x.pdf"
    fake(1, [font_row("GHIJKL+PlainSerif")])
    assert main(["sheet", "pdf", "--package", str(root), str(src), str(out)]) == 0
    fake(1, [font_row("ABCDEF+PlainSans")])
    out.unlink()
    assert "Plain Serif" in refused(["sheet", "pdf", "--package", str(root), str(src), str(out)])


@needs_poppler
@pytest.mark.parametrize("tool", ["doc", "sheet"])
@pytest.mark.parametrize("fonts, theme_fonts", [
    (None, "Plain Sans"),
    (None, ["Plain Sans", "Plain Serif"]),
    ({"body": "Plain Sans", "mono": ["Plain Serif"]}, None),
    ({"body": "Plain Sans"}, {"display": "Plain Serif"})])
def test_a_document_still_demands_fonts_named_outside_the_slots(plain, tmp_path, fake, monkeypatch, tool, fonts, theme_fonts):
    """A name, a list, fonts only in the top-level `fonts` or no major or minor slot: the full v0.4.0 walk."""
    src = built(plain, tmp_path, tool)
    root = with_fonts(plain, tmp_path, monkeypatch, fonts, theme_fonts)
    deck.use(root)
    wanted = deck.token_fonts(deck.OFFICE_FONT_SLOTS if tool == "doc" else deck.SHEET_FONT_SLOTS)
    assert wanted and wanted == deck.token_fonts()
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
    src = built(plain, tmp_path, "doc")
    root = with_fonts(plain, tmp_path, monkeypatch, theme_fonts={"major": "Plain Sans"})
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
    src = built(plain, tmp_path, "doc")
    root = with_fonts(plain, tmp_path, monkeypatch, theme_fonts={"major": "Plain Sans"})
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
    assert main([tool, "pdf", "--package", str(plain.root), str(built(plain, tmp_path, tool)), str(out)]) == 0
    pages = subprocess.run(["pdfinfo", str(out)], capture_output=True, text=True).stdout
    assert any(l.startswith("Pages:") and int(l.split()[1]) >= 1 for l in pages.splitlines())
