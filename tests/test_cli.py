"""The command line and the package values deck.py reads instead of its own."""
import shutil

import pytest
import yaml

from brokkr import deck
from brokkr import package as package_module
from brokkr.__main__ import main

DECK = {"title": "Test deck", "mode": "show", "language": "en",
        "slides": [{"type": "content", "claim": "One point stands.", "elements": ["a"]}]}


def test_deck_build_and_check_take_the_package(plain, tmp_path, capsys):
    src, out = tmp_path / "deck.yaml", tmp_path / "out.pptx"
    src.write_text(yaml.safe_dump(DECK), encoding="utf-8")
    assert main(["deck", "build", "--package", str(plain.root), str(src), str(out)]) == 0
    assert main(["deck", "check", "--package", str(plain.root), str(out)]) == 0
    assert capsys.readouterr().out.strip() == "ok"


def test_without_a_package_the_command_says_how_to_give_one(tmp_path, monkeypatch):
    monkeypatch.delenv("BROKKR_PACKAGE", raising=False)
    # Vendored into a package, brokkr finds that package's design.yaml above itself, so
    # the search starts from a copy of brokkr with no package around it; and whatever
    # main() sets as the package in use, the next test gets the fixture's back.
    monkeypatch.setattr(package_module, "__file__", str(tmp_path / "brokkr" / "package.py"))
    monkeypatch.setattr(deck, "_PACKAGE", deck._PACKAGE)
    with pytest.raises(SystemExit, match="no design package"):
        main(["deck", "check", str(tmp_path / "x.pptx")])


def test_the_footer_comes_from_the_packages_template(plain):
    assert deck.validate(DECK)["footer"] == "Plain | Test deck"


def test_an_icon_file_needs_icon_source_any(monkeypatch):
    svg = str(deck.pictograms()["server"]["light"])
    slide = {"type": "content", "claim": "X.", "elements": [{"text": "a", "icon": svg}]}
    with pytest.raises(deck.DeckError, match="no other icon set"):
        deck.validate(dict(DECK, slides=[slide]))
    monkeypatch.setitem(deck.package().data["rules"], "icon_source", "any")
    deck.validate(dict(DECK, slides=[slide]))
    with pytest.raises(deck.DeckError, match="pictogram"):
        deck.validate(dict(DECK, slides=[dict(slide, elements=[{"text": "a", "icon": "/nowhere/x.svg"}])]))


def test_the_max_elements_rule_comes_from_the_package(monkeypatch):
    monkeypatch.setitem(deck.package().data["rules"], "max_elements", 2)
    with pytest.raises(deck.DeckError, match="more than 2"):
        deck.validate(dict(DECK, slides=[dict(DECK["slides"][0], elements=["a", "b", "c"])]))


@pytest.mark.parametrize("tool, src, out", [
    ("doc", {"title": "A note", "language": "en", "blocks": [{"type": "paragraph", "text": "One line."}]}, "out.docx"),
    ("sheet", {"title": "A book", "language": "en",
               "sheets": [{"name": "One", "columns": [{"name": "Item"}], "rows": [["a"]]}]}, "out.xlsx")])
def test_doc_and_sheet_build_and_check_take_the_package(plain, tmp_path, capsys, tool, src, out):
    path = tmp_path / f"{tool}.yaml"
    path.write_text(yaml.safe_dump(src), encoding="utf-8")
    assert main([tool, "build", "--package", str(plain.root), str(path), str(tmp_path / out)]) == 0
    assert main([tool, "check", "--package", str(plain.root), str(tmp_path / out)]) == 0
    assert capsys.readouterr().out.strip() == "ok"


def test_a_refused_doc_source_exits_with_its_message(plain, tmp_path):
    path = tmp_path / "doc.yaml"
    path.write_text("title: A note\nblocks: []\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="blocks are missing"):
        main(["doc", "build", "--package", str(plain.root), str(path), str(tmp_path / "out.docx")])


def refused(argv):
    """The message main() exits with: one line, no traceback."""
    with pytest.raises(SystemExit) as e:
        main(argv)
    message = e.value.code
    assert isinstance(message, str) and message and "\n" not in message, message
    return message


SOURCES = {"deck": ("deck.yaml", "out.pptx"), "doc": ("doc.yaml", "out.docx"), "sheet": ("sheet.yaml", "out.xlsx")}


@pytest.mark.parametrize("tool", SOURCES)
@pytest.mark.parametrize("text", ["title: [unclosed\n", "title: a\n  b: c\n", "\tslides: []\n"])
def test_a_source_that_is_no_yaml_is_refused_in_one_line(plain, tmp_path, tool, text):
    src = tmp_path / SOURCES[tool][0]
    src.write_text(text, encoding="utf-8")
    message = refused([tool, "build", "--package", str(plain.root), str(src), str(tmp_path / SOURCES[tool][1])])
    assert message.startswith(f"{src}: not valid YAML")


@pytest.mark.parametrize("tool", SOURCES)
def test_a_source_that_is_no_utf8_text_is_refused_in_one_line(plain, tmp_path, tool):
    src = tmp_path / SOURCES[tool][0]
    src.write_bytes("title: Grüße\n".encode("latin-1"))
    message = refused([tool, "build", "--package", str(plain.root), str(src), str(tmp_path / SOURCES[tool][1])])
    assert message.startswith(f"{src}: not UTF-8 text")


@pytest.mark.parametrize("ref, match", [
    ("basics", "KIT#SLIDE"), ("basics#", "KIT#SLIDE"), ("basics#two", "KIT#SLIDE"), ("basics#0", "KIT#SLIDE"),
    ("#2", "KIT#SLIDE"), ("basics#99", "has 12 slides"), ("nowhere#1", "kit 'nowhere' not found")])
def test_deck_fields_with_a_bad_reference_is_refused_in_one_line(plain, ref, match):
    assert match in refused(["deck", "fields", "--package", str(plain.root), ref])


@pytest.mark.parametrize("content", [b"no deck at all\n", b"PK\x05\x06" + b"\0" * 18, "docx"])
def test_deck_check_on_a_file_that_is_no_pptx_is_refused_in_one_line(plain, tmp_path, content):
    path = tmp_path / "file.pptx"
    if content == "docx":
        import docx
        docx.Document().save(str(path))
    else:
        path.write_bytes(content)
    assert refused(["deck", "check", "--package", str(plain.root), str(path)]).startswith(f"{path}: not a pptx")


@pytest.mark.parametrize("tokens, match", [
    ("{not json", "not valid JSON"), ("[]", "tokens"), ('{"layouts": [{"name": "Title"}]}', "theme.colors"),
    ('{"theme": {"colors": {"dk1": "#000000"}}}', "layouts")])
def test_a_package_whose_tokens_are_malformed_is_refused_in_one_line(plain, tmp_path, monkeypatch, tokens, match):
    monkeypatch.setattr(deck, "_PACKAGE", deck._PACKAGE)
    root = tmp_path / "pkg"
    shutil.copytree(plain.root, root)
    (root / "tokens.json").write_text(tokens, encoding="utf-8")
    src = tmp_path / "deck.yaml"
    src.write_text(yaml.safe_dump(DECK), encoding="utf-8")
    message = refused(["deck", "build", "--package", str(root), str(src), str(tmp_path / "out.pptx")])
    assert "paths.tokens" in message and match in message


OFFICE_SOURCES = {
    "doc": {"title": "A note", "language": "en", "blocks": [{"type": "paragraph", "text": "One line."}]},
    "sheet": {"title": "A book", "language": "en",
              "sheets": [{"name": "One", "columns": [{"name": "Item"}], "rows": [["a"]]}]}}
EXT = {"deck": "pptx", "doc": "docx", "sheet": "xlsx"}


def built(plain, tmp_path, tool):
    """A real file of the tool's type, built through the CLI."""
    src = tmp_path / f"{tool}-src.yaml"
    src.write_text(yaml.safe_dump(DECK if tool == "deck" else OFFICE_SOURCES[tool]), encoding="utf-8")
    out = tmp_path / f"good.{EXT[tool]}"
    assert main([tool, "build", "--package", str(plain.root), str(src), str(out)]) == 0
    return out


def wrong_file(plain, tmp_path, tool, kind):
    """A file named for `tool` that is not of its type, or no file at all."""
    path = tmp_path / f"bad.{EXT[tool]}"
    if kind == "missing":
        return path
    if kind == "text":
        path.write_bytes(b"no office file at all\n")
    elif kind == "empty zip":
        path.write_bytes(b"PK\x05\x06" + b"\0" * 18)
    else:  # a real file of another office type
        other = next(t for t in ("deck", "doc", "sheet") if t != tool)
        shutil.copy(built(plain, tmp_path, other), path)
    return path


KINDS = ["missing", "text", "empty zip", "other type"]


def assert_one_line(message, path):
    assert str(path) in message and "Traceback" not in message and "\n" not in message, message


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("tool, cmd", [("doc", "check"), ("sheet", "check"), ("doc", "render"), ("sheet", "render"),
                                       ("deck", "render")])
def test_a_wrong_type_or_missing_file_is_refused_in_one_line(plain, tmp_path, tool, cmd, kind):
    path = wrong_file(plain, tmp_path, tool, kind)
    argv = [tool, cmd, "--package", str(plain.root), str(path)] + ([str(tmp_path / "png")] if cmd == "render" else [])
    assert_one_line(refused(argv), path)


@pytest.mark.parametrize("tool", SOURCES)
@pytest.mark.parametrize("missing", ["pdftoppm", "podman"])
def test_render_without_pdftoppm_or_the_builder_is_refused_in_one_line(plain, tmp_path, monkeypatch, tool, missing):
    path = built(plain, tmp_path, tool)
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name == missing else real(name, *a, **k))
    message = refused([tool, "render", "--package", str(plain.root), str(path), str(tmp_path / "png")])
    assert missing in message and "Traceback" not in message
