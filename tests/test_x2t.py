"""The PDF through the release's x2t: one container run builds a font cache with docbuilder, then x2t
converts. docbuilder's own SaveFile stamps "Unregistered Version" on every page; x2t does not."""
import os
import shlex
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml
from PIL import Image

from brokkr import deck, morph_test
from brokkr.__main__ import main

pytest.importorskip("pptx")
pytest.importorskip("docx")
pytest.importorskip("openpyxl")

DOCBUILDER = "/opt/onlyoffice/documentbuilder/docbuilder"
X2T = "/opt/onlyoffice/documentbuilder/x2t"
SOURCES = {
    "deck": {"title": "Test deck", "mode": "show", "language": "en",
             "slides": [{"type": "content", "claim": "One point stands.", "elements": ["a"]},
                        {"type": "content", "claim": "Another one stands.", "elements": ["b"]}]},
    "doc": {"title": "A note", "language": "en", "blocks": [{"type": "paragraph", "text": "One line."}]},
    "sheet": {"title": "A book", "language": "en",
              "sheets": [{"name": "One", "columns": [{"name": "Item"}], "rows": [["a"]]}]}}
EXT = {"deck": "pptx", "doc": "docx", "sheet": "xlsx"}


def lines_of(script):
    """The script's commands, one per line, each split as the shell would."""
    return [shlex.split(line) for line in script.splitlines() if line.strip()]


def step(script, exe):
    return next(words for words in lines_of(script) if words[0] == exe)


# --- the command -------------------------------------------------------------------

def test_x2t_command_runs_docbuilder_for_the_cache_then_x2t_in_one_container(tmp_path):
    work = tmp_path / "work"
    cmd = morph_test.x2t_command("podman", work, [Path("/f/a"), Path("/f/b")], "example.org/img:1", "/srv/builder")
    assert cmd[:4] == ["podman", "run", "--rm", "--network=none"]
    for mount in ["/srv/builder/opt:/opt:ro", f"{work}:/work:Z", "/f/a:/fonts/0:ro,z", "/f/b:/fonts/1:ro,z"]:
        assert cmd[cmd.index(mount) - 1] == "-v"
    assert cmd[-4:-1] == ["example.org/img:1", "sh", "-c"]
    script = cmd[-1]
    words = lines_of(script)
    order = [w[0] for w in words]
    # The cache folder and an empty AllFonts.js come first: a missing file gives error code="open".
    assert order.index("mkdir") < order.index(":") < order.index(DOCBUILDER) < order.index(X2T)
    assert ["mkdir", "-p", "/work/cache"] in words
    assert [":", ">", "/work/cache/AllFonts.js"] in words or ": > /work/cache/AllFonts.js" in script
    assert step(script, DOCBUILDER)[1:] == ["--all-fonts-path=/work/cache/AllFonts.js", "--fonts-dir=/fonts/0",
                                            "--fonts-dir=/fonts/1", "/work/fonts.docbuilder"]
    assert step(script, X2T)[1:] == ["/work/params.xml"]
    assert words[0] == ["set", "-e"]


def test_x2t_command_without_fonts_mounts_none_and_takes_the_defaults(tmp_path):
    cmd = morph_test.x2t_command("podman", tmp_path)
    assert not any("/fonts" in a for a in cmd[:-1])
    assert f"{morph_test.BUILDER_DIR / 'opt'}:/opt:ro" in cmd and morph_test.IMAGE in cmd
    assert step(cmd[-1], DOCBUILDER)[1:] == ["--all-fonts-path=/work/cache/AllFonts.js", "/work/fonts.docbuilder"]


# --- builder_pdf with a fake podman that runs the script against a fake release ------

def script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """A `podman` that runs the container's script on the host, with /work as the mounted folder and
    a fake docbuilder and x2t. docbuilder refuses a missing or non-empty AllFonts.js (error code="open")
    and writes the cache; x2t keeps a copy of params.xml and the files beside it, then copies FAKE_PDF
    to out.pdf. FAKE_DOCBUILDER_EXIT, FAKE_X2T_EXIT and FAKE_NO_PDF make a step fail."""
    bin_dir, opt, seen = tmp_path / "bin", tmp_path / "opt", tmp_path / "seen"
    for d in (bin_dir, opt, seen):
        d.mkdir()
    script(bin_dir / "podman",
           'printf "%s\\0" "$@" > "$FAKE_SEEN/args.txt"\n'
           '[ -n "$FAKE_PODMAN_EXIT" ] && { echo "Error: the image is not there" >&2; exit "$FAKE_PODMAN_EXIT"; }\n'
           'for a in "$@"; do case "$a" in *:/work:Z) d="${a%%:/work:Z}";; esac; last="$a"; done\n'
           f's=$(printf "%s" "$last" | sed -e "s#/opt/onlyoffice/documentbuilder/#{opt}/#g" -e "s#/work#$d#g")\n'
           'exec sh -c "$s"\n')
    script(opt / "docbuilder",
           'for a in "$@"; do case "$a" in --all-fonts-path=*) f="${a#--all-fonts-path=}";; esac; last="$a"; done\n'
           '{ [ -f "$f" ] && [ ! -s "$f" ]; } || { echo "error code=\\"open\\""; exit 1; }\n'
           '[ -f "$last" ] || { echo "no script $last"; exit 1; }\n'
           'cp "$last" "$FAKE_SEEN/fonts.docbuilder"\n'
           '[ -n "$FAKE_DOCBUILDER_EXIT" ] && { echo "font cache broke"; exit "$FAKE_DOCBUILDER_EXIT"; }\n'
           'echo "window.__fonts_files = [];" > "$f"\n')
    script(opt / "x2t",
           'd=$(dirname "$1")\ncp "$1" "$FAKE_SEEN/params.xml"\nls "$d" > "$FAKE_SEEN/work.txt"\n'
           'ls "$d/cache" > "$FAKE_SEEN/cache.txt"\n'
           '[ -n "$FAKE_X2T_EXIT" ] && { echo "x2t could not read the file" >&2; exit "$FAKE_X2T_EXIT"; }\n'
           '[ -n "$FAKE_NO_PDF" ] && { echo "nothing written"; exit 0; }\n'
           'cp "$FAKE_PDF" "$d/out.pdf"\n')
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_SEEN", str(seen))
    for var in ("FAKE_PODMAN_EXIT", "FAKE_DOCBUILDER_EXIT", "FAKE_X2T_EXIT", "FAKE_NO_PDF"):
        monkeypatch.delenv(var, raising=False)
    Image.new("RGB", (100, 100), "white").save(tmp_path / "fake.pdf")
    monkeypatch.setenv("FAKE_PDF", str(tmp_path / "fake.pdf"))
    return seen


def built(plain, tmp_path, tool):
    src = tmp_path / f"{tool}.yaml"
    src.write_text(yaml.safe_dump(SOURCES[tool]), encoding="utf-8")
    out = tmp_path / f"in.{EXT[tool]}"
    assert main([tool, "build", "--package", str(plain.root), str(src), str(out)]) == 0
    return out


@pytest.mark.parametrize("tool", SOURCES)
def test_builder_pdf_converts_through_x2t(plain, tmp_path, fake, tool):
    fmt = EXT[tool]
    out = deck.builder_pdf(built(plain, tmp_path, tool), fmt, tmp_path / "out" / "x.pdf")
    assert out.read_bytes() == (tmp_path / "fake.pdf").read_bytes()
    assert (fake / "fonts.docbuilder").read_text() == ""
    assert {f"in.{fmt}", "params.xml", "fonts.docbuilder", "cache"} <= set((fake / "work.txt").read_text().split())
    assert "AllFonts.js" in (fake / "cache.txt").read_text().split()
    from lxml import etree
    root = etree.fromstring((fake / "params.xml").read_bytes())
    assert root.tag == "TaskQueueDataConvert"
    assert {c.tag: c.text for c in root} == {
        "m_sFileFrom": f"/work/in.{fmt}", "m_sFileTo": "/work/out.pdf", "m_nFormatTo": "513",
        "m_sFontDir": "/work/cache", "m_sAllFontsPath": "/work/cache/AllFonts.js"}
    args = (fake / "args.txt").read_text().split("\0")[:-1]
    assert "--network=none" in args and args[-3:-1] == ["sh", "-c"]


def refused(plain, tmp_path, tool="deck"):
    with pytest.raises(deck.DeckError) as e:
        deck.builder_pdf(built(plain, tmp_path, tool), EXT[tool], tmp_path / "x.pdf")
    msg = str(e.value)
    assert "\n" not in msg and not (tmp_path / "x.pdf").exists()
    return msg


def test_a_failing_font_cache_step_is_named(plain, tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAKE_DOCBUILDER_EXIT", "3")
    msg = refused(plain, tmp_path)
    assert "font cache" in msg and "docbuilder" in msg and "exit 3" in msg and "font cache broke" in msg
    assert not (fake / "params.xml").exists(), "x2t ran after the cache step failed"


def test_a_failing_x2t_is_named(plain, tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAKE_X2T_EXIT", "139")
    msg = refused(plain, tmp_path)
    assert "x2t" in msg and "exit 139" in msg and "could not read the file" in msg and "font cache" not in msg


def test_x2t_that_writes_no_pdf_is_named(plain, tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAKE_NO_PDF", "1")
    msg = refused(plain, tmp_path, "doc")
    assert "x2t" in msg and "no PDF" in msg and "nothing written" in msg


def test_a_container_that_does_not_start_is_named(plain, tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAKE_PODMAN_EXIT", "125")
    msg = refused(plain, tmp_path, "sheet")
    assert "podman" in msg and "exit 125" in msg and "image is not there" in msg


def test_the_morph_probe_keeps_docbuilder(tmp_path, monkeypatch):
    """The round trip saves a pptx, which only docbuilder can, so it stays on builder_command."""
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(cmd, 1, "", ""))
    morph_test.roundtrip(tmp_path / "work")
    assert calls[0][-2:] == [DOCBUILDER, "/work/run.docbuilder"]
    assert "Unregistered" in morph_test.roundtrip.__doc__


# --- the real builder ----------------------------------------------------------------

@pytest.mark.skipif(not (shutil.which("podman") and shutil.which("pdftotext") and shutil.which("pdftoppm")
                         and morph_test.BUILDER_DIR.exists()),
                    reason="needs podman, pdftotext, pdftoppm and the Document Builder (BROKKR_BUILDER_DIR)")
@pytest.mark.parametrize("tool", SOURCES)
def test_the_real_pdf_carries_no_stamp(plain, tmp_path, tool):
    out = deck.builder_pdf(built(plain, tmp_path, tool), EXT[tool], tmp_path / "x.pdf")
    text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True, text=True, check=True).stdout
    assert "Unregistered" not in text
    assert {"deck": "One point stands.", "doc": "One line.", "sheet": "Item"}[tool] in text
    # A docx's stamp is drawn as outlines, which pdftotext cannot read: on these near-empty pages the stamp
    # inks 2 to 3 percent of page 1 at 80 dpi, the page without it well under 1 percent.
    subprocess.run(["pdftoppm", "-png", "-r", "80", "-f", "1", "-l", "1", str(out), str(tmp_path / "page")], check=True)
    gray = Image.open(next(tmp_path.glob("page*.png"))).convert("L").histogram()
    assert sum(gray[:230]) / sum(gray) < 0.01
