"""sizes.char_em: one width for every character, for a package whose type is fixed-width."""
import shutil
from pathlib import Path

import pytest
import yaml

from brokkr import deck
from brokkr.package import PackageError, load

FIXED = 0.6
# What the proportional estimate gives today (the table in deck._em, a 0.28 em word gap), so a
# package without the key is shown to estimate exactly as before: (text, summed em, lines at 20 pt
# in 120 pt, lines at 36 pt in 300 pt).
TODAY = [
    ("Hello world", 5.21, 1, 1),
    ("Illuminati mill (wm)", 8.84, 2, 2),
    ("ABC 123 xyz.", 6.24, 2, 1),
    ("", 0, 1, 1),
    ("The quick brown fox jumps over the lazy dog again and again", 27.86, 6, 4),
]
# Fits a title placeholder with proportional type, not with 0.6 em per character.
TITLE = "Quarterly revenue growth stays ahead of forecast"


def package_with(plain, tmp_path, monkeypatch, char_em):
    """A copy of the fixture package that gives sizes.char_em (none: leaves it out); in use for the test."""
    root = tmp_path / "pkg"
    shutil.copytree(plain.root, root)
    data = yaml.safe_load((root / "design.yaml").read_text(encoding="utf-8"))
    if char_em is not None:
        data["sizes"]["char_em"] = char_em
    (root / "design.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(deck, "_PACKAGE", deck._PACKAGE)
    pkg = load(root)
    deck.use(pkg)
    return pkg


def title_deck(tmp_path, claim):
    data = {"title": "T", "mode": "show", "language": "en",
            "slides": [{"type": "content", "claim": claim, "elements": ["A point"]}]}
    path = tmp_path / "deck.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_the_fixture_gives_no_key_so_the_table_holds(plain):
    assert plain.get("sizes.char_em", None) is None


@pytest.mark.parametrize("text, em, small, large", TODAY)
def test_without_the_key_every_estimate_is_today_s(plain, text, em, small, large):
    assert round(sum(deck._em(c) for c in text), 4) == em
    assert deck._lines(text, 20, 120) == small
    assert deck._lines(text, 36, 300) == large


def test_with_the_key_every_character_is_that_wide(plain, tmp_path, monkeypatch):
    package_with(plain, tmp_path, monkeypatch, FIXED)
    # ten characters of any class: 10 * 0.6 em * 10 pt = 60 pt
    for word in ("iiiiiiiiii", "mmmmmmmmmm", "WWWWWWWWWW", "0123456789", "a.b,c:d;e!", "(l)[I]|'.,"):
        assert deck._lines(word, 10, 60.5) == 1
        assert deck._lines(word, 10, 59.5) == 2


def test_with_the_key_the_gap_between_words_is_that_wide_too(plain, tmp_path, monkeypatch):
    package_with(plain, tmp_path, monkeypatch, FIXED)
    # two words of 12 pt and a gap of 6 pt (0.6 em at 10 pt) take 30 pt; a 0.28 em gap would take 26.8
    assert deck._lines("ab cd", 10, 30.5) == 1
    assert deck._lines("ab cd", 10, 29.5) == 2


def test_a_title_that_fits_proportionally_fails_the_check_at_0_6_em(plain, tmp_path, monkeypatch):
    built = tmp_path / "plain.pptx"
    deck.build_pptx(title_deck(tmp_path, TITLE), built)
    assert deck.check_pptx(built) == []
    package_with(plain, tmp_path, monkeypatch, FIXED)
    problems = deck.check_pptx(built)
    assert problems and any("Title" in p for p in problems)
    with pytest.raises(deck.DeckError, match="shorten"):
        deck.build_pptx(title_deck(tmp_path, TITLE), tmp_path / "fixed.pptx")
    assert not (tmp_path / "fixed.pptx").exists()


@pytest.mark.parametrize("value", [0.6, 1, 1.0, 0.01])
def test_the_key_takes_a_number_above_0_and_at_most_1(plain, tmp_path, monkeypatch, value):
    assert package_with(plain, tmp_path, monkeypatch, value).get("sizes.char_em") == value


@pytest.mark.parametrize("value", [0, -0.6, 1.01, 6, "0.6", True, [0.6], {}])
def test_any_other_value_is_refused_by_name(plain, tmp_path, monkeypatch, value):
    with pytest.raises(PackageError, match="design.yaml: sizes.char_em is a number above 0 and at most 1"):
        package_with(plain, tmp_path, monkeypatch, value)
