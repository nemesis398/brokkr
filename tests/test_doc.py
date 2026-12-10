"""doc.yaml to docx on the package's document template (the plain fixture's, from python-docx's default)."""
import shutil
import zipfile

import pytest
import yaml

from brokkr import deck, doc
from brokkr.package import PackageError

docx = pytest.importorskip("docx")


@pytest.fixture(autouse=True)
def _plain(plain):
    """The plain package in use (a command-line test may have loaded another copy)."""
    deck.use(plain)

BASE = {
    "title": "Testdokument",
    "subtitle": "Ein Untertitel",
    "language": "de",
    "blocks": [
        {"type": "heading", "level": 1, "text": "Ausgangslage"},
        {"type": "paragraph", "text": "Ein Absatz in Fließtext."},
        {"type": "heading", "level": 2, "text": "Details"},
        {"type": "list", "items": ["Erster Punkt", "Zweiter Punkt"]},
        {"type": "list", "ordered": True, "items": ["Schritt eins", "Schritt zwei"]},
        {"type": "quote", "text": "Ein Zitat."},
        {"type": "table", "columns": [{"name": "Position"}, {"name": "Betrag (EUR)", "align": "right"}],
         "rows": [["Alpha", "1.000,00"], ["Beta", "250,00"], ["Summe", "1.250,00"]], "total": True},
        {"type": "caption", "text": "Tabelle 1: Beispiel"},
    ],
}


def write(tmp_path, data):
    p = tmp_path / "doc.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return p


@pytest.fixture
def built(tmp_path):
    out = tmp_path / "out.docx"
    doc.build_docx(write(tmp_path, BASE), out)
    return out


def tamper(path, old, new):
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                text = data.decode()
                assert old in text, old
                data = text.replace(old, new, 1).encode()
            zout.writestr(item, data)
    tmp.replace(path)


def test_only_the_templates_styles_and_content_are_read_back(built):
    d = docx.Document(str(built))
    body = [(p.style.name, p.text) for p in d.paragraphs]
    assert body[:3] == [("Title", "Testdokument"), ("Subtitle", "Ein Untertitel"), ("Heading 1", "Ausgangslage")]
    assert ("Heading 2", "Details") in body and ("List Bullet", "Zweiter Punkt") in body
    assert ("List Number", "Schritt eins") in body and ("Quote", "Ein Zitat.") in body
    assert body[-1] == ("Caption", "Tabelle 1: Beispiel")
    assert not any("(11pt)" in t or "(22pt)" in t for _, t in body), "template example text left over"
    assert {s for s, _ in body} <= {s.name for s in d.styles}
    t = d.tables[0]
    assert t.style.name == "Plain Table" and len(t.rows) == 4
    assert [c.text for c in t.rows[0].cells] == ["Position", "Betrag (EUR)"]
    assert t.rows[1].cells[1].paragraphs[0].alignment is not None
    assert d.core_properties.title == "Testdokument" and d.core_properties.language == "de-DE"
    assert doc.check_docx(built) == []


def test_the_build_sets_no_size_color_or_font(built):
    with zipfile.ZipFile(built) as z:
        xml = z.read("word/document.xml").decode()
    for bad in ("<w:sz ", "<w:color ", "<w:rFonts", "<w:shd "):
        assert bad not in xml, bad


@pytest.mark.parametrize("mutate,match", [
    (lambda d: d.update(size=9), "unknown key"),
    (lambda d: d["blocks"][1].update(color="FF0000"), "unknown key"),
    (lambda d: d["blocks"][1].update(font="Comic Sans"), "unknown key"),
    (lambda d: d["blocks"][6]["columns"][0].update(size=8), "unknown key"),
    (lambda d: d["blocks"][0].update(level=4), "level"),
    (lambda d: d["blocks"][1].update(type="banner"), "type"),
    (lambda d: d["blocks"][1].update(text="zwei\nZeilen"), "control character"),
    (lambda d: d["blocks"][6]["rows"].append(["nur eine Zelle"]), "row"),
    (lambda d: d.update(language="fr"), "language"),
    (lambda d: d.update(blocks=[]), "blocks"),
])
def test_the_source_is_refused(tmp_path, mutate, match):
    import copy
    data = copy.deepcopy(BASE)
    mutate(data)
    with pytest.raises(doc.DocError, match=match):
        doc.build_docx(write(tmp_path, data), tmp_path / "x.docx")
    assert not (tmp_path / "x.docx").exists()


def test_a_size_below_the_templates_is_found(built):
    tamper(built, "<w:r><w:t>Ein Absatz", "<w:r><w:rPr><w:sz w:val=\"16\"/></w:rPr><w:t>Ein Absatz")
    assert any("below" in p for p in doc.check_docx(built))


def test_a_size_at_or_above_the_templates_passes(built):
    tamper(built, "<w:r><w:t>Ein Absatz", "<w:r><w:rPr><w:sz w:val=\"24\"/></w:rPr><w:t>Ein Absatz")
    assert doc.check_docx(built) == []


def test_a_color_outside_the_tokens_is_found(built):
    tamper(built, "<w:r><w:t>Ein Absatz", "<w:r><w:rPr><w:color w:val=\"FF0000\"/></w:rPr><w:t>Ein Absatz")
    assert any("FF0000" in p for p in doc.check_docx(built))


def test_a_token_color_passes_and_a_foreign_style_is_found(built):
    tamper(built, "<w:r><w:t>Ein Absatz", "<w:r><w:rPr><w:color w:val=\"2B6CB0\"/></w:rPr><w:t>Ein Absatz")
    assert doc.check_docx(built) == []
    tamper(built, '<w:pStyle w:val="Heading1"/>', '<w:pStyle w:val="Fremd"/>')
    assert any("style" in p for p in doc.check_docx(built))


@pytest.mark.skipif(not (shutil.which("podman") and shutil.which("pdftoppm") and doc.BUILDER_DIR.exists()),
                    reason="render needs podman, pdftoppm and Document Builder (BROKKR_BUILDER_DIR)")
def test_render_gives_a_png_per_page(built, tmp_path):
    pngs = doc.render(built, tmp_path / "png")
    assert pngs and all(p.stat().st_size > 2000 for p in pngs)


def test_an_empty_table_cell_stays_empty():
    data = yaml.safe_load(yaml.safe_dump(BASE, allow_unicode=True))
    table = next(b for b in data["blocks"] if b["type"] == "table")
    table["rows"][0][1] = None
    rows = next(b for b in doc.validate(data)["blocks"] if b["type"] == "table")["rows"]
    assert rows[0] == ["Alpha", ""]


@pytest.mark.parametrize("render", ["doc", "deck"])
def test_the_render_container_gets_no_network(tmp_path, monkeypatch, render):
    mod = {"doc": doc, "deck": deck}[render]
    calls = []
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/bin/true")
    monkeypatch.setattr(mod.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or type("R", (), {"returncode": 1, "stderr": ""})())
    src = tmp_path / "in.bin"
    if render == "doc":
        docx.Document().save(str(src))
    else:
        from pptx import Presentation
        Presentation().save(str(src))
    error, call = (doc.DocError, lambda: doc.render(src, tmp_path / "png")) if render == "doc" else (
        deck.DeckError, lambda: deck.render(src, tmp_path / "png"))
    with pytest.raises(error, match="no PDF"):
        call()
    assert calls and calls[0][1:3] == ["run", "--rm"] and "--network=none" in calls[0]


# --- what the package decides --------------------------------------------------

def test_the_style_names_come_from_the_package(plain, tmp_path, monkeypatch):
    styles = dict(plain.get("styles.doc"), table="Table Grid", heading="Heading {level}", bullet="List Bullet 2")
    monkeypatch.setitem(plain.data["styles"], "doc", styles)
    out = tmp_path / "out.docx"
    doc.build_docx(write(tmp_path, BASE), out)
    d = docx.Document(str(out))
    assert d.tables[0].style.name == "Table Grid"
    assert ("List Bullet 2", "Zweiter Punkt") in [(p.style.name, p.text) for p in d.paragraphs]


@pytest.mark.parametrize("key, name", [("quote", "Missing Quote"), ("heading", "Missing {level}")])
def test_a_style_the_template_lacks_is_named_before_the_build(plain, tmp_path, monkeypatch, key, name):
    monkeypatch.setitem(plain.data["styles"], "doc", dict(plain.get("styles.doc"), **{key: name}))
    out = tmp_path / "out.docx"
    with pytest.raises(doc.DocError, match=f"styles.doc names .*{name.format(level=1)}.*not hold"):
        doc.build_docx(write(tmp_path, BASE), out)
    assert not out.exists()


def test_the_table_text_floor_comes_from_the_package(plain, built, monkeypatch):
    tamper(built, "<w:r><w:t>Alpha", "<w:r><w:rPr><w:sz w:val=\"16\"/></w:rPr><w:t>Alpha")
    assert any("below" in p for p in doc.check_docx(built))  # 8 pt, under the floor of 9 pt
    monkeypatch.setitem(plain.data["styles"]["doc"], "table_text_floor_pt", 8)
    assert doc.check_docx(built) == []


def test_the_table_spans_the_templates_text_width(built):
    d = docx.Document(str(built))
    s = d.sections[-1]
    width = (s.page_width - s.left_margin - s.right_margin) // 635  # twips
    assert sum(c.width for c in d.tables[0].rows[0].cells) // 635 == width // 2 * 2


def test_a_source_without_language_takes_the_packages_default(plain, tmp_path, monkeypatch):
    data = {k: v for k, v in BASE.items() if k != "language"}
    assert doc.validate(data)["language"] == "de"
    monkeypatch.delitem(plain.data["rules"], "default_language")
    with pytest.raises(doc.DocError, match="language is one of"):
        doc.validate(data)


def test_a_package_without_a_doc_template_is_named(plain, tmp_path, monkeypatch):
    monkeypatch.setitem(plain.data["paths"], "doc_template", "nowhere.docx")
    with pytest.raises(PackageError, match="paths.doc_template not found"):
        doc.build_docx(write(tmp_path, BASE), tmp_path / "x.docx")
