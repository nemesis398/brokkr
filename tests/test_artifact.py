"""brokkr deck artifact and design-system: one self-contained HTML page from the deck source or the package."""
import base64
import io
import json
import os
import re
import shutil
from pathlib import Path

import pytest
import yaml
from PIL import Image

from brokkr import artifact, deck
from brokkr.__main__ import main
from brokkr.package import PackageError, load

REF = "basics#1"
DECK = {
    "title": "Artifact deck", "mode": "show", "language": "en", "footer": "Artifact footer",
    "slides": [
        {"type": "title", "claim": "Tom & <b>Jerry</b> meet.", "elements": ["A <i>quiet</i> start"]},
        {"type": "content", "claim": "Levels read in order.", "source": "Source: invented survey",
         "notes": "Say this slowly, then pause.",
         "elements": ["First point", {"text": "Second point", "level": 2, "detail": ["More about it", "And more"]},
                      {"text": "340+", "emphasis": "number", "detail": "users"},
                      {"text": "name: \"demo\"\nkind: [a, b]\ncount: 3", "code": True, "lang": "yaml"},
                      {"text": "key: value\nplain line", "code": True},
                      {"text": "Cloud", "icon": "cloud"}]},
        {"type": "two-content", "claim": "Two slots sit side by side.",
         "elements": [{"text": "Left text", "slot": 1}, {"text": "Right text", "slot": 2}]},
        {"type": "title-only", "claim": "A kit composition shows its render.", "library": REF,
         "elements": ["Card one", "Card two", "Card three"]},
        {"type": "title-only", "claim": "This one has no render in the index.", "library": "basics#2",
         "elements": ["Chevron one", "Chevron two", "Chevron three"]},
    ],
}
EXTERNAL = re.compile(r"""(?:\b(?:src|href|action|poster|data|srcset)\s*=\s*["']?([^"'\s>]+))"""
                      r"""|url\(\s*["']?([^"')\s]+)|@import\s+["']?([^"';\s]+)""", re.I)


def external(html):
    """Every URL the page would load or follow that is not a data URL or an in-page anchor."""
    found = []
    for m in EXTERNAL.finditer(html):
        url = next(g for g in m.groups() if g)
        if not url.startswith(("data:", "#")):
            found.append(url)
    return found


def png_bytes(color):
    buf = io.BytesIO()
    Image.new("RGB", (160, 90), color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def pkg_dir(plain, tmp_path):
    """A copy of the plain package whose library index has tags and a render for basics#1 only."""
    root = tmp_path / "pkg"
    shutil.copytree(plain.root, root)
    index = root / "library" / "index.json"
    data = json.loads(index.read_text(encoding="utf-8"))
    data["renders_dir"] = "renders"
    for e in data["slides"]:
        if e["name"] in ("cards", "stations"):
            e["tags"] = ["numbered-3", "process"]
        if e["name"] == "cards":
            e["title"] = "Three numbered cards"
            e["render"] = "basics/slide-001.png"
    (root / "library" / "renders" / "basics").mkdir(parents=True)
    (root / "library" / "renders" / "basics" / "slide-001.png").write_bytes(png_bytes("#ff0000"))
    index.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return root


def edit_manifest(root, **sections):
    manifest = root / "design.yaml"
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    for key, value in sections.items():
        node = data
        *parents, last = key.split("__")
        for p in parents:
            node = node[p]
        node[last] = value
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return load(root)


def deck_file(tmp_path, data=DECK):
    p = tmp_path / "deck.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return p


@pytest.fixture
def page(pkg_dir, tmp_path):
    return artifact.deck_page(load(pkg_dir), deck_file(tmp_path))


# --- deck artifact --------------------------------------------------------------

def test_first_line_says_it_is_generated_and_never_edited(page):
    first = page.splitlines()[0]
    assert first.startswith("<!--") and "generated" in first.lower() and "deck.yaml" in first
    assert "never edit" in first.lower() or "do not edit" in first.lower()


def test_one_self_contained_file_with_no_external_url(page):
    assert external(page) == []
    assert "<script src" not in page and "<link" not in page


def test_one_section_per_slide_with_the_claim_as_title(page):
    assert page.count('<section class="slide') == len(DECK["slides"])
    for s in DECK["slides"]:
        assert f"<h1>" in page
    assert "<h1>Levels read in order.</h1>" in page
    assert re.search(r'<section class="slide[^"]*" id="s4"', page)


def test_the_page_scales_a_16_by_9_stage(page):
    assert "aspect-ratio: 16 / 9" in page or "aspect-ratio:16/9" in page.replace(" ", "")


def test_text_is_escaped(page):
    assert "Tom &amp; &lt;b&gt;Jerry&lt;/b&gt; meet." in page
    assert "<b>Jerry" not in page and "A &lt;i&gt;quiet&lt;/i&gt; start" in page


def test_elements_keep_their_level_detail_and_number(page):
    assert 'data-level="2"' in page and "Second point" in page
    assert "More about it" in page and "And more" in page
    assert re.search(r'class="el display"[^>]*>340\+<', page)
    assert "users" in page


def test_the_source_line_and_the_footer_show(page):
    assert "Source: invented survey" in page and "Artifact footer" in page


def test_code_takes_the_syntax_colors_of_the_package(pkg_dir, page):
    pkg = load(pkg_dir)
    keyword = "#" + pkg.color("accent_soft")  # Name.Tag and Keyword in the fixture's code.syntax
    number = "#" + pkg.color("signal")  # Literal.String
    code = re.search(r'<pre class="code"[^>]*data-lang="yaml".*?</pre>', page, re.S).group(0)
    assert f"color:{keyword}" in code and f"color:{number}" in code
    assert "demo" in code and "&gt;" not in code
    plain_code = re.search(r'<pre class="code"(?![^>]*data-lang)[^>]*>.*?</pre>', page, re.S).group(0)
    assert f"color:{keyword}" in plain_code  # the key of "key: value"
    assert f"background:var(--code-ground)" in page.replace(" ", "") or "--code-ground" in page


def test_tokens_become_css_custom_properties(pkg_dir, page):
    pkg = load(pkg_dir)
    root = re.search(r":root\s*\{(.*?)\}", page, re.S).group(1)
    for name in ("night", "signal", "mist", "paper"):
        assert f"--c-{name}: #{pkg.color(name)}" in root
    for role in ("ink", "accent", "accent-soft", "ground", "on-ground"):
        assert f"--{role}:" in root
    assert "--theme-accent1: #2B6CB0" in root
    assert "--bg:" in root and "--fg:" in root


def test_speaker_notes_sit_hidden_behind_a_key(page):
    assert re.search(r'<aside class="notes"[^>]*>\s*Say this slowly, then pause\.', page)
    assert re.search(r"\.notes\s*\{[^}]*display:\s*none", page)
    assert "'n'" in page or '"n"' in page


def test_arrow_keys_and_a_slide_counter(page):
    assert "keydown" in page and "ArrowRight" in page and "ArrowLeft" in page
    assert 'id="count"' in page and "1 / 5" in page


def test_a_kit_slide_embeds_its_render_and_lists_the_filled_texts(pkg_dir, page):
    uri = "data:image/png;base64," + base64.b64encode(png_bytes("#ff0000")).decode()
    assert uri in page
    kit = re.search(r'<section class="slide[^"]*" id="s4".*?</section>', page, re.S).group(0)
    assert "<ol" in kit and all(t in kit for t in ("Card one", "Card two", "Card three"))
    assert 'class="render"' in kit


def test_a_kit_slide_without_a_render_lists_its_texts_and_says_so(page):
    kit = re.search(r'<section class="slide[^"]*" id="s5".*?</section>', page, re.S).group(0)
    assert "Chevron one" in kit and "no render" in kit.lower() and "<img" not in kit


def test_a_render_the_index_names_but_the_folder_lacks_is_refused_by_name(pkg_dir, tmp_path):
    (pkg_dir / "library" / "renders" / "basics" / "slide-001.png").unlink()
    with pytest.raises(PackageError, match="slide-001.png"):
        artifact.deck_page(load(pkg_dir), deck_file(tmp_path))


def test_slots_make_columns(page):
    two = re.search(r'<section class="slide[^"]*" id="s3".*?</section>', page, re.S).group(0)
    assert two.count('class="slot"') == 2 and "Left text" in two and "Right text" in two


def test_a_pictogram_is_embedded_as_a_data_url(page):
    assert re.search(r'<img class="icon" src="data:image/svg\+xml;base64,', page)


def test_a_package_css_file_follows_the_generated_variables(pkg_dir, tmp_path):
    (pkg_dir / "extra.css").write_text(".slide { letter-spacing: 0.02em; }\n:root { --accent: #123456; }\n",
                                       encoding="utf-8")
    pkg = edit_manifest(pkg_dir, paths__css="extra.css")
    html = artifact.deck_page(pkg, deck_file(tmp_path))
    assert "letter-spacing: 0.02em" in html
    assert html.index("--c-night") < html.index("letter-spacing")
    assert external(html) == []


@pytest.mark.parametrize("css", ["@import url(https://example.org/a.css);", "body { background: url(https://example.org/a.png); }",
                                 "a { b: url(//example.org/x) }", "</style><script>x()</script>"])
def test_a_package_css_that_loads_something_or_breaks_out_is_refused(pkg_dir, tmp_path, css):
    (pkg_dir / "extra.css").write_text(css, encoding="utf-8")
    pkg = edit_manifest(pkg_dir, paths__css="extra.css")
    with pytest.raises(PackageError, match="paths.css"):
        artifact.deck_page(pkg, deck_file(tmp_path))


def test_a_missing_package_css_file_is_refused_by_name(pkg_dir, tmp_path):
    pkg = edit_manifest(pkg_dir, paths__css="nope.css")
    with pytest.raises(PackageError, match="nope.css"):
        artifact.deck_page(pkg, deck_file(tmp_path))


def test_fonts_of_the_package_come_as_data_urls(pkg_dir, tmp_path):
    fonts = pkg_dir / "fonts"
    fonts.mkdir()
    (fonts / "Demo-Bold.ttf").write_bytes(b"\0\1\0\0 not a real font")
    pkg = edit_manifest(pkg_dir, paths__fonts="fonts")
    html = artifact.deck_page(pkg, deck_file(tmp_path))
    face = re.search(r"@font-face\s*\{(.*?)\}", html, re.S).group(1)
    assert "data:font/ttf;base64," + base64.b64encode(b"\0\1\0\0 not a real font").decode() in face
    assert 'font-family: "Demo"' in face and "font-weight: 700" in face
    assert external(html) == []


def test_a_real_font_names_its_family_weight_and_style(pkg_dir, tmp_path):
    folder = os.environ.get("BROKKR_TEST_FONT_DIR")
    files = sorted(Path(folder).glob("*Mono-BoldItalic.ttf")) if folder else []
    if not files:
        pytest.skip("BROKKR_TEST_FONT_DIR holds no JetBrains Mono")
    fonts = pkg_dir / "fonts"
    fonts.mkdir()
    shutil.copy(files[0], fonts / "x.ttf")
    html = artifact.deck_page(edit_manifest(pkg_dir, paths__fonts="fonts"), deck_file(tmp_path))
    face = re.search(r"@font-face\s*\{(.*?)\}", html, re.S).group(1)
    assert 'font-family: "JetBrains Mono"' in face and "font-weight: 700" in face and "font-style: italic" in face


def test_without_fonts_the_css_font_stack_stands(page):
    assert "@font-face" not in page and "sans-serif" in page


def test_a_font_folder_that_is_missing_is_refused_by_name(pkg_dir, tmp_path):
    pkg = edit_manifest(pkg_dir, paths__fonts="gone")
    with pytest.raises(PackageError, match="gone"):
        artifact.deck_page(pkg, deck_file(tmp_path))


def test_a_deck_with_a_mistake_is_refused_like_the_build(pkg_dir, tmp_path):
    bad = dict(DECK, slides=[{"type": "content", "claim": "x.", "elements": [{"text": "a", "colour": "red"}]}])
    with pytest.raises(deck.DeckError, match="unknown key"):
        artifact.deck_page(load(pkg_dir), deck_file(tmp_path, bad))


def test_the_page_is_the_same_every_time(pkg_dir, tmp_path):
    src = deck_file(tmp_path)
    assert artifact.deck_page(load(pkg_dir), src) == artifact.deck_page(load(pkg_dir), src)


def test_cli_writes_the_deck_artifact(pkg_dir, tmp_path, capsys):
    out = tmp_path / "out" / "deck.html"
    assert main(["deck", "artifact", "--package", str(pkg_dir), str(deck_file(tmp_path)), str(out)]) == 0
    assert out.is_file() and out.read_text(encoding="utf-8").startswith("<!--")
    assert str(out) in capsys.readouterr().out


def test_cli_refuses_a_missing_deck_in_one_line(pkg_dir, tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["deck", "artifact", "--package", str(pkg_dir), str(tmp_path / "none.yaml"), str(tmp_path / "o.html")])
    assert "none.yaml" in str(e.value) and "\n" not in str(e.value)
