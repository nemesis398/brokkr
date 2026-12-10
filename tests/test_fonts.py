"""The package's font folders (paths.fonts), mounted into every Document Builder call."""
import os
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageFont

from brokkr import deck, morph_test
from brokkr.__main__ import main
from brokkr.package import PackageError, load

pytest.importorskip("pptx")

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "deck": {"title": "Test deck", "mode": "show", "language": "en",
             "slides": [{"type": "content", "claim": "One point stands.", "elements": ["a"]},
                        {"type": "content", "claim": "Another one stands.", "elements": ["b"]}]},
    "doc": {"title": "A note", "language": "en", "blocks": [{"type": "paragraph", "text": "One line."}]},
    "sheet": {"title": "A book", "language": "en",
              "sheets": [{"name": "One", "columns": [{"name": "Item"}], "rows": [["a"]]}]}}
EXT = {"deck": "pptx", "doc": "docx", "sheet": "xlsx"}
PAGES = {"deck": 2, "doc": 1, "sheet": 1}


def with_font_paths(plain, tmp_path, monkeypatch, value):
    """A copy of the fixture package whose manifest gives paths.fonts `value`; restores the package in use."""
    root = tmp_path / "pkg"
    shutil.copytree(plain.root, root)
    data = yaml.safe_load((root / "design.yaml").read_text(encoding="utf-8"))
    data["paths"]["fonts"] = value
    (root / "design.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(deck, "_PACKAGE", deck._PACKAGE)
    return root


def folders(root, *names):
    for n in names:
        (root / n).mkdir(parents=True, exist_ok=True)
    return [(root / n).resolve() for n in names]


@pytest.fixture
def podman(tmp_path, monkeypatch):
    """A `podman` that writes its arguments one per line to a file and hands back a prepared PDF; returns
    a function that reads the arguments of the last call (None when podman did not run)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "podman"
    script.write_text('#!/bin/sh\nprintf "%s\\0" "$@" > "$FAKE_ARGS"\n'
                      'for a in "$@"; do case "$a" in *:/work:Z) d="${a%%:/work:Z}";; esac; done\n'
                      '[ -n "$FAKE_PDF" ] && cp "$FAKE_PDF" "$d/out.pdf"\nexit 0\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_ARGS", str(tmp_path / "args.txt"))
    monkeypatch.delenv("FAKE_PDF", raising=False)

    def args(pages=None):
        if pages is not None:
            imgs = [Image.new("RGB", (100, 100), "white") for _ in range(pages)]
            imgs[0].save(tmp_path / "fake.pdf", save_all=True, append_images=imgs[1:])
            monkeypatch.setenv("FAKE_PDF", str(tmp_path / "fake.pdf"))
            return None
        f = tmp_path / "args.txt"
        return f.read_text().split("\0")[:-1] if f.exists() else None  # NUL-separated: the x2t script has lines
    return args


DOCBUILDER = "/opt/onlyoffice/documentbuilder/docbuilder"
CACHE = "--all-fonts-path=/work/cache/AllFonts.js"


def docbuilder_call(args):
    """The arguments docbuilder gets: straight from podman (the morph probe), or from the docbuilder line of
    the `sh -c` script that builds the font cache before x2t converts (render and pdf)."""
    if DOCBUILDER in args:
        return args[args.index(DOCBUILDER) + 1:]
    assert args[-3:-1] == ["sh", "-c"]
    return next(shlex.split(line) for line in args[-1].splitlines() if line.startswith(DOCBUILDER))[1:]


def assert_fonts_mounted(args, dirs, probe=False):
    """Each folder mounted read-only at /fonts/<n> and handed to docbuilder with --fonts-dir, before the script;
    the x2t path also hands it the cache to write, the morph probe does not."""
    for n, d in enumerate(dirs):
        i = args.index(f"{d}:/fonts/{n}:ro,z")
        assert args[i - 1] == "-v"
    fonts_dirs = [f"--fonts-dir=/fonts/{n}" for n in range(len(dirs))]
    if probe:
        assert docbuilder_call(args) == fonts_dirs + ["/work/run.docbuilder"]
        assert not any("all-fonts-path" in a for a in args)
    else:
        assert docbuilder_call(args) == [CACHE] + fonts_dirs + ["/work/fonts.docbuilder"]
    assert "--network=none" in args


def built(root, tmp_path, tool):
    src = tmp_path / f"{tool}-src.yaml"
    src.write_text(yaml.safe_dump(SOURCES[tool]), encoding="utf-8")
    out = tmp_path / f"good.{EXT[tool]}"
    assert main([tool, "build", "--package", str(root), str(src), str(out)]) == 0
    return out


# --- the key -------------------------------------------------------------------

def test_no_fonts_key_means_no_folder(plain):
    assert plain.fonts() == []


def test_fonts_is_one_folder_or_a_list_and_may_start_at_a_variable(plain, tmp_path, monkeypatch):
    shared = folders(tmp_path, "shared/fonts")[0]
    monkeypatch.setenv("BROKKR_TEST_SHARED", str(tmp_path / "shared"))
    root = with_font_paths(plain, tmp_path, monkeypatch, "fonts")
    own = folders(root, "fonts")[0]
    assert load(root).fonts() == [own]
    root2 = with_font_paths(plain, tmp_path / "two", monkeypatch, ["fonts", "$BROKKR_TEST_SHARED/fonts"])
    folders(root2, "fonts")
    assert load(root2).fonts() == [(root2 / "fonts").resolve(), shared]


def test_a_relative_variable_gives_an_absolute_folder(plain, tmp_path, monkeypatch):
    folders(tmp_path, "rel/fonts")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BROKKR_TEST_SHARED", "rel")
    root = with_font_paths(plain, tmp_path, monkeypatch, "$BROKKR_TEST_SHARED/fonts")
    assert load(root).fonts() == [(tmp_path / "rel" / "fonts").resolve()]


@pytest.mark.parametrize("value", ["nowhere", ["fonts", "nowhere"], "tokens.json"])
def test_a_font_folder_that_is_not_there_is_refused_by_name(plain, tmp_path, monkeypatch, value):
    root = with_font_paths(plain, tmp_path, monkeypatch, value)
    folders(root, "fonts")
    with pytest.raises(PackageError, match=r"paths\.fonts"):
        load(root).fonts()


@pytest.mark.parametrize("value", [3, "", [""], ["fonts", 7], {"a": "fonts"}])
def test_a_malformed_fonts_key_is_refused_when_the_package_loads(plain, tmp_path, monkeypatch, value):
    root = with_font_paths(plain, tmp_path, monkeypatch, value)
    with pytest.raises(PackageError, match=r"paths\.fonts"):
        load(root)


def test_the_package_loads_while_a_font_folder_is_missing(plain, tmp_path, monkeypatch):
    """build and check need no fonts; only a builder call refuses the missing folder."""
    root = with_font_paths(plain, tmp_path, monkeypatch, "nowhere")
    assert load(root).name == "plain"


# --- the builder calls -----------------------------------------------------------

@pytest.mark.parametrize("tool", SOURCES)
def test_pdf_mounts_every_font_folder(plain, tmp_path, monkeypatch, podman, tool):
    monkeypatch.setattr(deck, "office_fonts", lambda *a: [])  # what is mounted is the question, not what the file names
    root = with_font_paths(plain, tmp_path, monkeypatch, ["fonts", "more/fonts"])
    dirs = folders(root, "fonts", "more/fonts")
    src = built(root, tmp_path, tool)
    podman(PAGES[tool])
    assert main([tool, "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")]) == 0
    assert_fonts_mounted(podman(), dirs)


def test_render_mounts_the_font_folder(plain, tmp_path, monkeypatch, podman):
    if shutil.which("pdftoppm") is None:
        pytest.skip("pdftoppm (poppler-utils) is not on PATH")
    root = with_font_paths(plain, tmp_path, monkeypatch, "fonts")
    dirs = folders(root, "fonts")
    src = built(root, tmp_path, "deck")
    podman(2)
    assert main(["deck", "render", "--package", str(root), str(src), str(tmp_path / "png")]) == 0
    assert_fonts_mounted(podman(), dirs)


@pytest.mark.parametrize("tool", SOURCES)
def test_without_fonts_nothing_is_mounted(plain, tmp_path, monkeypatch, podman, tool):
    monkeypatch.setattr(deck, "office_fonts", lambda *a: [])  # the plain templates name Calibri; no PDF font check here
    monkeypatch.setattr(deck, "_PACKAGE", deck._PACKAGE)
    src = built(plain.root, tmp_path, tool)
    podman(PAGES[tool])
    assert main([tool, "pdf", "--package", str(plain.root), str(src), str(tmp_path / "x.pdf")]) == 0
    args = podman()
    assert not any(":/fonts/" in a for a in args)
    assert docbuilder_call(args) == [CACHE, "/work/fonts.docbuilder"]


@pytest.mark.parametrize("tool", SOURCES)
def test_a_missing_font_folder_stops_the_pdf_before_the_builder_runs(plain, tmp_path, monkeypatch, podman, tool):
    root = with_font_paths(plain, tmp_path, monkeypatch, "nowhere")
    src = built(root, tmp_path, tool)
    podman(PAGES[tool])
    with pytest.raises(SystemExit) as e:
        main([tool, "pdf", "--package", str(root), str(src), str(tmp_path / "x.pdf")])
    msg = e.value.code
    assert isinstance(msg, str) and "\n" not in msg and "paths.fonts" in msg
    assert podman() is None and not (tmp_path / "x.pdf").exists()


def test_the_morph_round_trip_mounts_the_font_folders(tmp_path, podman):
    dirs = folders(tmp_path, "a", "b")
    morph_test.roundtrip(tmp_path / "work", fonts=dirs)
    assert_fonts_mounted(podman(), dirs, probe=True)


def test_the_morph_round_trip_takes_the_fonts_of_a_package(plain, tmp_path, monkeypatch, podman):
    root = with_font_paths(plain, tmp_path, monkeypatch, "fonts")
    dirs = folders(root, "fonts")
    r = subprocess.run([sys.executable, "-m", "brokkr.morph_test", "roundtrip", str(tmp_path / "work"),
                        "--package", str(root)], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert_fonts_mounted(podman(), dirs, probe=True)


PDFFONTS = """name                                 type              encoding         emb sub uni object ID
------------------------------------ ----------------- ---------------- --- --- --- ---------
BAAAAA+Plain Mono                    CID TrueType      Identity-H       yes yes yes     13  0
CAAAAA+Plain Mono-Bold               CID TrueType (OT) Identity-H       yes yes yes     22  0
DAAAAA+Example Display Serif Extra Condensed Type 1C (OT)      Custom           yes yes no      31  0
Plain Sans                           Type 1            WinAnsi          no  no  no      40  0
"""


def test_a_font_name_with_spaces_is_read_whole(tmp_path, monkeypatch):
    """pdffonts pads the name to 36 columns, and a family name holds spaces ('Plain Mono')."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "table.txt").write_text(PDFFONTS)
    script = bin_dir / "pdffonts"
    script.write_text(f'#!/bin/sh\ncat "{tmp_path / "table.txt"}"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    assert deck.pdf_fonts(tmp_path / "x.pdf") == {"plainmono", "plainmonobold", "exampledisplayserifextracondensed"}


# --- the real builder --------------------------------------------------------------

FONT_DIR = os.environ.get("BROKKR_TEST_FONT_DIR")


def a_regular_face(folder):
    """The family name of a regular face in `folder` (an OFL font for the test), else of any face."""
    faces = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in (".ttf", ".otf"))
    names = [ImageFont.truetype(str(p)).getname() for p in faces]
    for family, style in names:
        if style == "Regular":
            return family
    return names[0][0]


@pytest.mark.skipif(not (shutil.which("podman") and shutil.which("pdffonts") and shutil.which("pdftotext")
                         and morph_test.BUILDER_DIR.exists()
                         and FONT_DIR and Path(FONT_DIR).is_dir()),
                    reason="needs podman, pdffonts, pdftotext, the Document Builder (BROKKR_BUILDER_DIR) and an OFL font "
                           "folder (BROKKR_TEST_FONT_DIR)")
def test_the_real_builder_embeds_a_font_from_the_package(plain, tmp_path, monkeypatch):
    from pptx import Presentation
    family = a_regular_face(FONT_DIR)
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    run = slide.shapes.add_textbox(0, 0, 6000000, 1000000).text_frame.paragraphs[0].add_run()
    run.text = "The quick brown fox jumps over the lazy dog"
    run.font.name = family
    pptx = tmp_path / "in.pptx"
    p.save(pptx)
    key = deck._font_key(family)

    monkeypatch.setattr(deck, "_PACKAGE", plain)
    without = deck.pdf_fonts(deck.builder_pdf(pptx, "pptx", tmp_path / "without.pdf"))
    assert not any(key in e for e in without), "the container already holds the font; the test proves nothing"

    # The given folder second, behind an empty one: every folder is read, not only the first.
    root = with_font_paths(plain, tmp_path, monkeypatch, ["empty", "$BROKKR_TEST_FONT_DIR"])
    folders(root, "empty")
    monkeypatch.setattr(deck, "_PACKAGE", load(root))
    with_fonts = deck.builder_pdf(pptx, "pptx", tmp_path / "with.pdf")
    embedded = deck.pdf_fonts(with_fonts)
    assert any(key in e for e in embedded), embedded
    text = subprocess.run(["pdftotext", str(with_fonts), "-"], capture_output=True, text=True, check=True).stdout
    assert "quick brown fox" in text and "Unregistered" not in text
