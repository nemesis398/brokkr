"""The command line and the package values deck.py reads instead of its own."""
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
