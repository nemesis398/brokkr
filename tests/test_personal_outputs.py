"""The personal package's outputs, both flavors: doc, sheet, palette, signature and icons from its
own files, and the three PDFs with JetBrains Mono embedded (those skip without the builder)."""
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from brokkr import deck
from brokkr.__main__ import main

pytest.importorskip("pptx")
pytest.importorskip("docx")
pytest.importorskip("openpyxl")

ROOT = Path(__file__).resolve().parent.parent / "packages" / "personal"
FLAVORS = ("mocha", "latte")

SOURCES = {
    "deck": {"title": "A sample deck", "mode": "show", "language": "en",
             "slides": [{"type": "title", "claim": "A sample deck", "elements": ["Built on the personal master"]},
                        {"type": "content", "claim": "One accent carries the design.", "elements": ["Mauve"]}]},
    "doc": {"title": "A note", "language": "en",
            "blocks": [{"type": "paragraph", "text": "One line of text."}]},
    "sheet": {"title": "A book", "language": "en",
              "sheets": [{"name": "One", "columns": [{"name": "Item"}], "rows": [["a"], ["b"]]}]}}
MOCHA_BASE = "1E1E2E"  # Catppuccin Mocha Base, the dark ground
EXT = {"deck": "pptx", "doc": "docx", "sheet": "xlsx"}
PERSON = {"name": "Ada Example", "role": "Head of Examples", "company": "Example Works",
          "mail": "ada@example.org", "web": "www.example.org"}

needs_builder = pytest.mark.skipif(
    not (shutil.which("podman") and shutil.which("pdfinfo") and shutil.which("pdffonts")
         and deck.morph_test.BUILDER_DIR.exists()),
    reason="needs podman, poppler and the Document Builder (BROKKR_BUILDER_DIR)")


def package(flavor):
    return str(ROOT / flavor)


def source(tmp_path, tool):
    src = tmp_path / f"{tool}.yaml"
    src.write_text(yaml.safe_dump(SOURCES[tool]), encoding="utf-8")
    return src


def make(tmp_path, flavor, tool):
    out = tmp_path / f"out.{EXT[tool]}"
    assert main([tool, "build", "--package", package(flavor), str(source(tmp_path, tool)), str(out)]) == 0
    return out


@pytest.mark.parametrize("flavor", FLAVORS)
@pytest.mark.parametrize("tool", ("doc", "sheet"))
def test_doc_and_sheet_build_and_check(tmp_path, flavor, tool):
    out = make(tmp_path, flavor, tool)
    assert out.stat().st_size > 0
    assert main([tool, "check", "--package", package(flavor), str(out)]) == 0


@pytest.mark.parametrize("flavor,grounded", (("mocha", True), ("latte", False)))
def test_the_mocha_sheet_reads_in_mocha_from_the_first_to_the_last_column_and_latte_is_left_as_it_was(
        tmp_path, flavor, grounded):
    import openpyxl
    wb = openpyxl.load_workbook(make(tmp_path, flavor, "sheet"))
    ranges = {(d.min, d.max): d.fill.fgColor.rgb[-6:] for d in wb["One"].column_dimensions.values() if d.has_style}
    assert ranges == ({(1, 1): MOCHA_BASE, (2, 16384): MOCHA_BASE} if grounded else {})
    template = openpyxl.load_workbook(ROOT / flavor / "sheet-template.xltx")
    assert any(d.min == 1 and d.max == 16384 and d.fill.fgColor.rgb[-6:] == MOCHA_BASE
               for d in template.worksheets[0].column_dimensions.values()) is grounded


@pytest.mark.parametrize("flavor", FLAVORS)
def test_palette_is_written(tmp_path, flavor):
    out = tmp_path / "profile.yaml"
    assert main(["palette", "--package", package(flavor), "--out", str(out)]) == 0
    assert f"personal-{flavor}" in out.read_text(encoding="utf-8")


@pytest.mark.parametrize("flavor", FLAVORS)
def test_signature_for_an_invented_person(tmp_path, flavor):
    person = tmp_path / "person.yaml"
    person.write_text(yaml.safe_dump(PERSON), encoding="utf-8")
    out = tmp_path / "sig"
    assert main(["signature", "--package", package(flavor), str(person), str(out)]) == 0
    html = "".join(p.read_text(encoding="utf-8") for p in out.glob("*.html"))
    assert "Ada Example" in html and "ada@example.org" in html and "${" not in html


@pytest.mark.parametrize("flavor", FLAVORS)
def test_icons_from_the_marks_svg(tmp_path, flavor):
    out = tmp_path / "icons"
    assert main(["icons", "--package", package(flavor), str(ROOT / flavor / "art" / "mark.svg"), str(out)]) == 0
    assert any(out.rglob("*.png")) and any(out.rglob("*.ico"))


@needs_builder
@pytest.mark.parametrize("flavor", FLAVORS)
@pytest.mark.parametrize("tool", ("deck", "doc", "sheet"))
def test_the_pdf_embeds_jetbrains_mono(tmp_path, flavor, tool):
    pdf = tmp_path / "x.pdf"
    assert main([tool, "pdf", "--package", package(flavor), str(make(tmp_path, flavor, tool)), str(pdf)]) == 0
    table = subprocess.run(["pdffonts", str(pdf)], capture_output=True, text=True).stdout
    assert "JetBrainsMono" in table.replace(" ", "")


def test_no_bytecode_in_the_packages():
    assert not list((ROOT.parent).rglob("__pycache__"))
