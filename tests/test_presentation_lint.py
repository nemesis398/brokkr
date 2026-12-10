"""The content rules the presentation skill checks before a deck is built (skills/presentation/lint.py)."""
import copy
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from brokkr import deck as deckpy

ROOT = Path(__file__).resolve().parent.parent
LINT = ROOT / "skills" / "presentation" / "lint.py"
spec = importlib.util.spec_from_file_location("lint", LINT)
lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint)


@pytest.fixture(autouse=True)
def _plain(plain, monkeypatch):
    """The plain package in use, with two picture layouts of one geometry added to its tokens."""
    deckpy.use(plain)
    content = next(l for l in plain.tokens["layouts"] if l["name"] == "Content")
    pic = {"type": "pic", "idx": "16", "x": 6800000, "y": 1400000, "cx": 4800000, "cy": 4300000}
    extra = [{"name": name, "placeholders": copy.deepcopy(content["placeholders"]) + [dict(pic)]}
             for name in ("Picture Right A", "Picture Right B")]
    monkeypatch.setitem(plain.tokens, "layouts", plain.tokens["layouts"] + extra)


def deck(*slides, language="de"):
    return {"title": "Test", "mode": "show", "language": language, "slides": list(slides)}


def run(data, tmp_path):
    p = tmp_path / "deck.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return lint.lint(p)


def errors(findings):
    return [m for level, m in findings if level == "error"]


def warnings(findings):
    return [m for level, m in findings if level == "warning"]


def test_a_content_claim_without_a_full_stop_is_an_error(tmp_path):
    found = run(deck({"type": "content", "claim": "AWX startet jeden Lauf", "elements": ["a"]}), tmp_path)
    assert any("slide 1" in m and "full stop" in m for m in errors(found))


def test_a_content_claim_with_a_full_stop_passes(tmp_path):
    found = run(deck({"type": "content", "claim": "AWX startet jeden Lauf.", "elements": ["a"]}), tmp_path)
    assert errors(found) == []


@pytest.mark.parametrize("kind", ["title", "chapter", "agenda", "quote"])
def test_title_chapter_agenda_and_quote_need_no_full_stop(kind, tmp_path):
    found = run(deck({"type": kind, "claim": "Ohne Punkt", "elements": ["a"]}), tmp_path)
    assert not any("full stop" in m for m in errors(found))


def test_a_library_slide_on_a_chapter_layout_needs_no_full_stop(tmp_path):
    found = run(deck({"type": "x", "layout": "Chapter", "claim": "Teil"}), tmp_path)
    assert not any("full stop" in m for m in errors(found))


def test_a_chapter_must_repeat_an_agenda_item_verbatim(tmp_path):
    found = run(deck(
        {"type": "agenda", "claim": "Agenda", "elements": [{"text": "Aufbau"}, "Betrieb"]},
        {"type": "chapter", "claim": "Der Aufbau"},
        {"type": "chapter", "claim": "Betrieb"},
    ), tmp_path)
    errs = errors(found)
    assert any("slide 2" in m and "agenda" in m for m in errs)
    assert not any("slide 3" in m for m in errs)


def test_two_claims_in_one_title_are_a_warning(tmp_path):
    found = run(deck({"type": "content", "claim": "AWX läuft. Vault auch.", "elements": ["a"]}), tmp_path)
    assert any("one message" in m for m in warnings(found))


def test_the_same_layout_twice_in_a_row_is_a_warning(tmp_path):
    s = {"type": "content", "claim": "Eins.", "elements": ["a"]}
    found = run(deck(s, dict(s, claim="Zwei.")), tmp_path)
    assert any("slide 2" in m and "in a row" in m for m in warnings(found))
    assert errors(found) == []


def test_a_layout_used_more_than_three_times_is_a_warning(tmp_path):
    a = {"type": "content", "claim": "A.", "elements": ["a"]}
    b = {"type": "two-content", "claim": "B.", "elements": ["b"]}
    found = run(deck(a, b, a, b, a, b, a), tmp_path)
    assert any("'Content'" in m and "4 times" in m for m in warnings(found))


def test_a_pronoun_on_a_slide_is_named_in_a_german_deck(tmp_path):
    found = run(deck({"type": "content", "claim": "Wer verantwortet sie?", "elements": ["Deren Rollen"]}), tmp_path)
    w = warnings(found)
    assert any("'sie'" in m for m in w) and any("'deren'" in m for m in w)


def test_an_invalid_deck_is_reported_as_an_error(tmp_path):
    found = run({"title": "T", "mode": "loud", "language": "de", "slides": [{"type": "content"}]}, tmp_path)
    assert any("mode" in m for m in errors(found))


def test_main_exits_1_on_an_error_and_0_on_warnings_only(tmp_path):
    p = tmp_path / "deck.yaml"
    s = {"type": "content", "claim": "Eins.", "elements": ["a"]}
    p.write_text(yaml.safe_dump(deck(s, s), allow_unicode=True), encoding="utf-8")
    assert lint.main(["lint", str(p)]) == 0
    p.write_text(yaml.safe_dump(deck(dict(s, claim="Eins")), allow_unicode=True), encoding="utf-8")
    assert lint.main(["lint", str(p)]) == 1


@pytest.mark.parametrize("claim", ["Wer verantwortet den Lauf?", "AWX startet jeden Lauf!"])
def test_a_question_or_exclamation_mark_ends_a_claim(claim, tmp_path):
    found = run(deck({"type": "content", "claim": claim, "elements": ["a"]}), tmp_path)
    assert not any("full stop" in m for m in errors(found))


def test_formal_sie_and_ihre_are_not_named(tmp_path):
    found = run(deck({"type": "content", "claim": "Sie starten Ihre Läufe im Browser.", "elements": ["Ihr Team"]}), tmp_path)
    assert not any("antecedent" in m for m in warnings(found))


def test_lowercase_ihr_and_dessen_in_any_case_are_named(tmp_path):
    found = run(deck({"type": "content", "claim": "AWX zeigt ihren Stand.", "elements": ["Dessen Rolle"]}), tmp_path)
    w = warnings(found)
    assert any("'ihren'" in m for m in w) and any("'dessen'" in m for m in w)


@pytest.mark.parametrize("claim", [
    "Ein Modul prüft z. B. den Zustand zuerst.",
    "Jedes Template braucht ein Limit, d. h. eine Hostgruppe.",
    "AWX startet u. a. die Updates.",
    "Ein Lauf ändert bzw. prüft den Server.",
    "Rund ca. 100 Server laufen über AWX.",
    "Das Template Nr. 5 braucht ein Limit.",
])
def test_an_abbreviation_is_not_a_second_sentence(claim, tmp_path):
    found = run(deck({"type": "content", "claim": claim, "elements": ["a"]}), tmp_path)
    assert not any("one message" in m for m in warnings(found))


def test_the_same_placeholder_shape_under_another_layout_name_is_one_composition(tmp_path):
    a = {"type": "x", "layout": "Picture Right A", "claim": "Eins.", "elements": ["a"]}
    b = dict(a, layout="Picture Right B", claim="Zwei.")
    found = run(deck(a, b), tmp_path)
    assert any("slide 2" in m and "in a row" in m for m in warnings(found))


def test_the_repeat_warning_names_the_devices(tmp_path):
    s = {"type": "content", "claim": "Eins.", "elements": ["a"]}
    msg = next(m for m in warnings(run(deck(s, dict(s, claim="Zwei.")), tmp_path)) if "in a row" in m)
    assert "one sentence" in msg and "numbered badges" in msg and "figure" in msg


def test_two_kit_compositions_in_a_row_are_two_compositions(tmp_path):
    a = {"type": "x", "library": "basics#1", "layout": "Title Only", "claim": "Eins."}
    b = dict(a, library="basics#3", claim="Zwei.")
    found = run(deck(a, b), tmp_path)
    assert not any("in a row" in m for m in warnings(found))


def test_two_bare_title_only_slides_in_a_row_are_one_composition(tmp_path):
    a = {"type": "title-only", "claim": "Eins."}
    found = run(deck(a, dict(a, claim="Zwei.")), tmp_path)
    assert any("slide 2" in m and "in a row" in m for m in warnings(found))


def test_mostly_one_text_object_per_slide_is_a_warning(tmp_path):
    c = {"type": "content", "claim": "A.", "elements": ["a"]}
    t = {"type": "two-content", "claim": "B.", "elements": ["b", {"text": "c", "slot": 2}]}
    found = run(deck(c, t, c), tmp_path)
    assert any("one text object" in m and "2 of 3" in m for m in warnings(found))
    found = run(deck(t, c, t), tmp_path)
    assert not any("one text object" in m for m in warnings(found))


def test_the_counts_are_reported(tmp_path):
    c = {"type": "content", "claim": "A.", "elements": ["a"]}
    t = {"type": "two-content", "claim": "B.", "elements": ["b", {"text": "c", "slot": 2}]}
    info = [m for level, m in run(deck(c, t, c), tmp_path) if level == "info"]
    assert any("3 content slides" in m and "2 compositions" in m and "longest run 1" in m for m in info)


KIT = "basics#2"


def test_a_kit_slide_without_elements_is_an_error_even_with_a_note(tmp_path):
    for notes in (None, "Handarbeit: Kit 10."):
        s = {"type": "title-only", "library": KIT, "claim": "Drei Schritte führen zum Ziel."}
        if notes:
            s["notes"] = notes
        found = run(deck(s), tmp_path)
        assert any("slide 1" in m and "blank" in m for m in errors(found)), found


def test_a_kit_slide_with_elements_passes(tmp_path):
    found = run(deck({"type": "title-only", "library": KIT, "claim": "Drei Schritte führen zum Ziel.",
                      "elements": ["a"]}), tmp_path)
    assert not any("blank" in m for m in errors(found))


def test_a_title_only_slide_without_kit_or_elements_is_an_empty_body(tmp_path):
    found = run(deck({"type": "title-only", "claim": "Drei Schritte führen zum Ziel."}), tmp_path)
    assert any("slide 1" in m and "empty body" in m for m in errors(found))


def test_a_quote_holds_one_sentence_in_its_first_placeholder(tmp_path):
    two = {"type": "quote", "claim": "Idempotenz", "elements": ["Ein Satz.", "Noch einer"]}
    assert any("slide 1" in m and "slot 2" in m for m in errors(run(deck(two), tmp_path)))
    ok = dict(two, elements=["Ein Satz.", {"text": "Noch einer", "slot": 2}])
    assert not any("slot 2" in m for m in errors(run(deck(ok), tmp_path)))


def test_a_picture_area_without_a_picture_is_warned_and_one_with_it_is_not(tmp_path):
    s = {"type": "image-right", "layout": "Picture Right A", "claim": "Ein Bild zeigt es.",
         "elements": ["a"]}
    assert any("slide 1" in m and "picture:" in m for m in warnings(run(deck(s), tmp_path)))
    filled = dict(s, picture="halle.png")
    assert not any("picture" in m for m in warnings(run(deck(filled), tmp_path)))


def test_the_lively_keys_pass_and_code_is_not_read_for_pronouns(tmp_path):
    found = run(deck(
        {"type": "content", "claim": "Die Rolle setzt eine Variable.",
         "elements": [{"text": "Rolle", "icon": "server"}, {"text": "sie: ja\nihr: nein", "code": True}]},
        {"type": "two-content", "claim": "Über 40 Teams arbeiten auf der Plattform.",
         "elements": [{"text": "40+", "emphasis": "number"}, {"text": "Teams", "slot": 2}]},
    ), tmp_path)
    assert errors(found) == []
    assert not any("'sie'" in m or "'ihr'" in m for m in warnings(found))


def test_click_passes_the_lint(tmp_path):
    found = run(deck({"type": "content", "claim": "Zwei Schritte folgen aufeinander.",
                      "elements": ["Erster", {"text": "Zweiter", "click": True}]}), tmp_path)
    assert errors(found) == []


def test_click_with_passes_the_lint(tmp_path):
    found = run(deck({"type": "content", "claim": "Zwei Dinge kommen zusammen.",
                      "elements": ["Erster", {"text": "Zweiter", "click": True}, {"text": "Dritter", "click": "with"}]}),
                tmp_path)
    assert errors(found) == []


def test_a_kit_slide_on_a_layout_with_a_panel_is_its_kit_composition(tmp_path):
    kit = {"type": "title-only", "library": "basics#9",
           "layout": "Content Right Panel", "claim": "Zwei Spalten und ein Panel.",
           "elements": [{"text": "Jetzt"}, {"text": "Danach", "slot": 3}, {"text": "100", "slot": 5}]}
    assert lint.composition(lint.deckpy.validate(deck(kit))["slides"][0]) == (("kit", kit["library"]), None)


def test_a_detail_list_passes_and_its_lines_are_read_for_pronouns(tmp_path):
    found = run(deck({"type": "content", "claim": "Zwei Zeilen Detail.",
                      "elements": [{"text": "Erster", "detail": ["eins", "Deren Rollen"]}, "Zweiter"]}), tmp_path)
    assert errors(found) == []
    assert any("'deren'" in m for m in warnings(found))


# --- the house rules come from the package -------------------------------------

def rules(plain, monkeypatch, **values):
    for key, value in values.items():
        if value is None:
            monkeypatch.delitem(plain.data["rules"], key, raising=False)
        else:
            monkeypatch.setitem(plain.data["rules"], key, value)


def test_the_claim_end_comes_from_the_package(plain, monkeypatch, tmp_path):
    asked = deck({"type": "content", "claim": "Wer verantwortet den Lauf?", "elements": ["a"]})
    rules(plain, monkeypatch, claim_end=".")
    assert any("slide 1" in m and "full stop" in m for m in errors(run(asked, tmp_path)))
    rules(plain, monkeypatch, claim_end=None)
    assert errors(run(deck({"type": "content", "claim": "Ohne Punkt", "elements": ["a"]}), tmp_path)) == []


def test_the_named_layouts_come_from_the_package(plain, monkeypatch, tmp_path):
    quote = deck({"type": "quote", "claim": "Ohne Punkt", "elements": ["a"]})
    assert errors(run(quote, tmp_path)) == []
    rules(plain, monkeypatch, named_layouts=["Title", "Chapter", "Agenda"])
    assert any("full stop" in m for m in errors(run(quote, tmp_path)))


def test_the_chapter_rule_is_the_packages_to_give(plain, monkeypatch, tmp_path):
    talk = deck({"type": "agenda", "claim": "Agenda", "elements": ["Aufbau"]}, {"type": "chapter", "claim": "Anders"})
    assert any("slide 2" in m and "agenda" in m for m in errors(run(talk, tmp_path)))
    rules(plain, monkeypatch, chapter_is_agenda_item=False)
    assert errors(run(talk, tmp_path)) == []


def test_the_quote_layouts_may_be_named_in_the_package(plain, monkeypatch, tmp_path):
    two = {"type": "x", "layout": "Content", "claim": "Ein Satz.", "elements": ["Ein Satz.", "Noch einer"]}
    assert not any("slot 2" in m for m in errors(run(deck(two), tmp_path)))
    monkeypatch.setitem(plain.data["layouts"], "quote", ["Quote", "Content"])
    assert any("slot 2" in m for m in errors(run(deck(two), tmp_path)))


def test_the_pronouns_and_abbreviations_come_from_the_packages_language(plain, monkeypatch, tmp_path):
    en = {"type": "content", "claim": "It runs, e. g. every night.", "elements": ["They own the run"]}
    found = run(deck(en, language="en"), tmp_path)
    assert not any("antecedent" in m or "one message" in m for m in warnings(found))
    languages = copy.deepcopy(plain.get("rules.language"))
    languages["en"].update(pronouns=["it"], pronouns_any_case=["they"], abbreviations=["etc."])
    rules(plain, monkeypatch, language=languages)
    w = warnings(run(deck(en, language="en"), tmp_path))
    assert any("'they'" in m for m in w) and any("one message" in m for m in w)
    assert not any("'it'" in m for m in w)  # "It" as written is not the lower-case pronoun


def test_a_language_the_package_gives_no_rules_for_is_not_read_for_pronouns(plain, monkeypatch, tmp_path):
    rules(plain, monkeypatch, language=None)
    found = run(deck({"type": "content", "claim": "Wer verantwortet sie?", "elements": ["Deren Rollen"]}), tmp_path)
    assert not any("antecedent" in m for m in warnings(found))


def test_the_element_limit_comes_from_the_package(plain, monkeypatch, tmp_path):
    rules(plain, monkeypatch, max_elements=2)
    found = run(deck({"type": "content", "claim": "Drei Dinge.", "elements": ["a", "b", "c"]}), tmp_path)
    assert any("more than 2" in m for m in errors(found))


# --- the code element keys the builder gains -------------------------------------

def test_lang_and_image_pass_on_a_code_element(tmp_path):
    found = run(deck({"type": "content", "claim": "Die Rolle setzt eine Variable.", "elements": [
        {"text": "Rolle"}, {"text": "name: web\nport: 8080", "code": True, "lang": "yaml"},
        {"text": "$ ls\nbin", "code": True, "image": True}]}), tmp_path)
    assert errors(found) == []


@pytest.mark.parametrize("element, match", [
    ({"text": "name: web", "lang": "yaml"}, "code element"),
    ({"text": "a", "image": True}, "code element"),
    ({"text": "name: web", "code": True, "lang": "no-such-lexer"}, "Pygments lexer"),
    ({"text": "name: web", "code": True, "image": "yes"}, "image is true or false"),
])
def test_lang_and_image_are_refused_off_a_code_element_or_malformed(tmp_path, element, match):
    pytest.importorskip("pygments")
    found = run(deck({"type": "content", "claim": "Ein Satz.", "elements": [element]}), tmp_path)
    assert any("slide 1, element 1" in m and match in m for m in errors(found)), found


# --- finding brokkr and the package ----------------------------------------------

DECK_TEXT = yaml.safe_dump(deck({"type": "content", "claim": "Ein Satz.", "elements": ["a"]}), allow_unicode=True)


def vendored(dest):
    """A copy of brokkr's code and the lint under dest, outside any repository."""
    shutil.copytree(ROOT / "brokkr", dest / "brokkr", ignore=shutil.ignore_patterns("__pycache__"))
    (dest / "skills" / "presentation").mkdir(parents=True)
    shutil.copy(LINT, dest / "skills" / "presentation" / "lint.py")
    return dest / "skills" / "presentation" / "lint.py"


def run_lint(script, args, cwd, **env):
    environ = {k: v for k, v in os.environ.items() if k not in ("BROKKR_PACKAGE", "PYTHONPATH")}
    return subprocess.run([sys.executable, str(script), "lint", *args], cwd=cwd, capture_output=True, text=True,
                          env={**environ, "PYTHONDONTWRITEBYTECODE": "1", **env})


@pytest.mark.parametrize("how", ["--package", "BROKKR_PACKAGE"])
def test_the_lint_runs_from_a_copy_with_the_package_given(plain, tmp_path, how):
    script = vendored(tmp_path / "copy")
    (tmp_path / "deck.yaml").write_text(DECK_TEXT, encoding="utf-8")
    args, env = (["--package", str(plain.root)], {}) if how == "--package" else ([], {"BROKKR_PACKAGE": str(plain.root)})
    r = run_lint(script, [*args, str(tmp_path / "deck.yaml")], cwd=tmp_path, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "0 errors" in r.stdout


def test_the_lint_finds_the_package_it_is_vendored_into(plain, tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(plain.root, pkg)
    script = vendored(pkg / "vendor" / "brokkr")
    (tmp_path / "deck.yaml").write_text(DECK_TEXT, encoding="utf-8")
    r = run_lint(script, [str(tmp_path / "deck.yaml")], cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_lint_without_a_package_says_how_to_give_one(tmp_path):
    script = vendored(tmp_path / "copy")
    (tmp_path / "deck.yaml").write_text(DECK_TEXT, encoding="utf-8")
    r = run_lint(script, [str(tmp_path / "deck.yaml")], cwd=tmp_path)
    assert r.returncode == 2 and "--package" in r.stderr


def test_a_deck_that_is_no_yaml_is_one_error(tmp_path):
    path = tmp_path / "deck.yaml"
    path.write_text("title: [unclosed\n", encoding="utf-8")
    [(level, message)] = lint.lint(path)
    assert level == "error" and message.startswith(f"{path}: not valid YAML")
