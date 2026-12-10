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


# --- design system --------------------------------------------------------------

DIAGRAM = {"name": "plain-night", "background": "paper", "text": "night", "muted": "night", "line": "night",
           "accents": ["signal", "night", "mist", "signal", "night", "mist"],
           "roles": {"primary": 0, "secondary": 1, "before": 5, "after": 4}, "tint": 0.25, "font_family": 2}


@pytest.fixture
def system(pkg_dir):
    pkg = edit_manifest(pkg_dir, diagram=DIAGRAM)
    return artifact.design_page(pkg)


def test_the_design_system_is_one_file_with_no_external_url(system):
    assert system.splitlines()[0].startswith("<!--") and "generated" in system.splitlines()[0].lower()
    assert external(system) == [] and "<link" not in system


def test_every_color_shows_with_its_name_hex_and_role(pkg_dir, system):
    low = system.lower()
    pkg = load(pkg_dir)
    for name, entry in pkg.tokens["brand"]["colors"].items():
        assert f">{name}<" in system and entry["hex"].lower() in low
    row = re.search(r'<tr id="color-signal".*?</tr>', system, re.S).group(0)
    assert "accent" in row  # roles.accent names signal
    row = re.search(r'<tr id="color-night".*?</tr>', system, re.S).group(0)
    assert "ink" in row and "ground" in row


def test_the_theme_colors_show_too(system):
    for slot in ("dk1", "lt1", "accent1", "folHlink"):
        assert f">{slot}<" in system
    assert "#2B6CB0" in system


def test_the_type_scale_is_set_in_the_package_fonts(system):
    for label, pt in (("Title", 32), ("Body 1", 18), ("Body 2", 16), ("Body 3", 14), ("Display number", 60)):
        assert re.search(rf'<td[^>]*>{label}</td>\s*<td[^>]*>{pt} pt</td>', system), label
    assert "var(--font-body)" in system or "var(--font-title)" in system


def test_every_layout_shows_with_the_slide_types_that_use_it(pkg_dir, system):
    tokens = load(pkg_dir).tokens
    for layout in tokens["layouts"]:
        assert f'id="layout-{artifact.slug(layout["name"])}"' in system, layout["name"]
    block = re.search(r'<article class="layout" id="layout-title-only".*?</article>', system, re.S).group(0)
    assert "title-only" in block and "Three numbered cards" in block  # the type and a composition on this layout


def test_every_composition_shows_under_its_tag_with_its_render(pkg_dir, system):
    pkg = load(pkg_dir)
    for ref in pkg.library:
        assert f'id="kit-{artifact.slug(ref)}"' in system, ref
    group = re.search(r'<section class="tag" id="tag-numbered-3".*?</section>', system, re.S).group(0)
    assert 'id="kit-basics-1"' in group and "data:image/png;base64," in group
    assert re.search(r'<section class="tag" id="tag-untagged"', system)
    stations = re.search(r'<figure[^>]*id="kit-basics-6".*?</figure>', system, re.S).group(0)
    assert "no render" in stations.lower() or "<img" not in stations


def test_the_diagram_palette_shows_when_the_package_has_one(system):
    assert 'id="diagram"' in system
    for role in ("primary", "secondary", "before", "after"):
        assert role in system


def test_without_diagram_or_signature_those_sections_are_left_out(plain, pkg_dir):
    html = artifact.design_page(load(pkg_dir))
    assert 'id="diagram"' not in html and 'id="signature"' not in html


def test_the_signature_shows_its_fields_colors_and_text_twin(pkg_dir):
    (pkg_dir / "sig.html").write_text('<p style="color:${color_night}">${name} at ${company}</p>', encoding="utf-8")
    (pkg_dir / "sig.txt").write_text("${name}\n${company}\n", encoding="utf-8")
    pkg = edit_manifest(pkg_dir, signature={"html": "sig.html", "text": "sig.txt"})
    html = artifact.design_page(pkg)
    sig = re.search(r'<section id="signature".*?</section>', html, re.S).group(0)
    assert "name" in sig and "company" in sig and "night" in sig and "${name}" in sig


def test_the_design_system_takes_the_package_css_and_fonts_too(pkg_dir):
    (pkg_dir / "extra.css").write_text(".swatch { outline: 1px solid #000; }\n", encoding="utf-8")
    (pkg_dir / "fonts").mkdir()
    (pkg_dir / "fonts" / "Demo-Regular.ttf").write_bytes(b"\0\1\0\0 x")
    html = artifact.design_page(edit_manifest(pkg_dir, paths__css="extra.css", paths__fonts="fonts"))
    assert "outline: 1px solid #000" in html and "@font-face" in html and external(html) == []


def test_cli_writes_the_design_system(pkg_dir, tmp_path, capsys):
    out = tmp_path / "ds.html"
    assert main(["design-system", "--package", str(pkg_dir), str(out)]) == 0
    assert out.is_file() and 'id="colors"' in out.read_text(encoding="utf-8")
    assert str(out) in capsys.readouterr().out


def test_the_design_system_page_is_the_same_every_time(pkg_dir):
    pkg = load(pkg_dir)
    assert artifact.design_page(pkg) == artifact.design_page(pkg)
