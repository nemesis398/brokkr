"""The package manifest: design.yaml at a package's root."""
import pytest
import yaml

from brokkr import package as pk

MINIMAL = {
    "name": "mini",
    "paths": {"master": "m.pptx", "tokens": "t.json", "library_index": "l.json",
              "pictograms_index": "p.json", "kits_dir": "kits"},
    "layouts": {"types": {"content": {"name": "Content", "slots": [1]}}, "source_idx": 13},
    "roles": {"ink": "a", "accent": "b", "accent_soft": "c", "ground": "a", "on_ground": "d",
              "number_on_light": "tx2", "number_on_dark": "bg1"},
    "sizes": {"strip_pt": 14, "strip_muted_pct": 65, "display_number_pt": 60, "bullet_scale": 1.6,
              "cap_height": 0.7, "top_margin": 400000},
    "code": {"font": "Mono", "em": 0.6, "ground": "ground", "text": "on_ground", "key": "accent_soft"},
    "styles": {"footer": "Mini | {title}"},
    "rules": {"max_elements": 7, "modes": ["show"], "icon_source": "library"},
    "kits": {"furniture": ["Note"]},
}


def write(tmp_path, data):
    (tmp_path / "design.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    return tmp_path


def test_a_package_loads_and_resolves_its_paths(tmp_path):
    pkg = pk.load(write(tmp_path, MINIMAL))
    assert pkg.name == "mini" and pkg.root == tmp_path.resolve()
    assert pkg.path("master") == tmp_path.resolve() / "m.pptx"
    assert pkg.paths("kits_dir") == [tmp_path.resolve() / "kits"]
    assert pkg.get("sizes.strip_pt") == 14


def test_a_missing_manifest_names_the_file(tmp_path):
    with pytest.raises(pk.PackageError, match="design.yaml.*not found"):
        pk.load(tmp_path)


@pytest.mark.parametrize("key", ["name", "paths.master", "layouts.types", "roles.accent", "sizes.strip_pt",
                                 "code.font", "styles.footer", "rules.max_elements", "kits.furniture"])
def test_a_missing_key_is_named_with_its_path(tmp_path, key):
    data = yaml.safe_load(yaml.safe_dump(MINIMAL))
    *parents, last = key.split(".")
    node = data
    for k in parents:
        node = node[k]
    del node[last]
    with pytest.raises(pk.PackageError, match=f"design.yaml: {key} is missing"):
        pk.load(write(tmp_path, data))


def test_an_optional_key_asked_for_is_named_when_missing(tmp_path):
    pkg = pk.load(write(tmp_path, MINIMAL))
    with pytest.raises(pk.PackageError, match="paths.doc_template is missing"):
        pkg.path("doc_template")


def test_a_missing_file_is_named_with_its_key(tmp_path):
    pkg = pk.load(write(tmp_path, MINIMAL))
    with pytest.raises(pk.PackageError, match="paths.tokens.*not found"):
        pkg.tokens


def test_a_path_may_start_at_an_environment_variable(tmp_path, monkeypatch):
    data = dict(MINIMAL, env={"REF_ROOT": str(tmp_path / "default")},
                paths=dict(MINIMAL["paths"], master="$REF_ROOT/decks/m.pptx", kits_dir=["kits", "${REF_ROOT}/k"]))
    pkg = pk.load(write(tmp_path, data))
    assert pkg.path("master") == tmp_path / "default" / "decks" / "m.pptx"
    monkeypatch.setenv("REF_ROOT", str(tmp_path / "set"))
    assert pkg.path("master") == tmp_path / "set" / "decks" / "m.pptx"
    assert pkg.paths("kits_dir")[1] == tmp_path / "set" / "k"


def test_an_unset_variable_without_default_is_named(tmp_path, monkeypatch):
    monkeypatch.delenv("NOWHERE_ROOT", raising=False)
    data = dict(MINIMAL, paths=dict(MINIMAL["paths"], master="$NOWHERE_ROOT/m.pptx"))
    with pytest.raises(pk.PackageError, match="NOWHERE_ROOT"):
        pk.load(write(tmp_path, data)).path("master")


def test_a_color_resolves_through_the_roles_to_the_tokens(tmp_path):
    (tmp_path / "t.json").write_text('{"theme": {"colors": {}}, "layouts": [], '
                                     '"brand": {"colors": {"a": {"hex": "#112233"}, "d": {"hex": "#ffffff"}}}}')
    pkg = pk.load(write(tmp_path, MINIMAL))
    assert pkg.color("ink") == "112233" and pkg.color("on_ground") == "FFFFFF" and pkg.color("a") == "112233"
    with pytest.raises(pk.PackageError, match="color 'accent'.*'b'"):
        pkg.color("accent")


def test_discover_takes_the_argument_then_the_environment(tmp_path, monkeypatch):
    write(tmp_path, MINIMAL)
    monkeypatch.setenv("BROKKR_PACKAGE", str(tmp_path))
    assert pk.discover(None).root == tmp_path.resolve()
    other = tmp_path / "other"
    other.mkdir()
    write(other, dict(MINIMAL, name="other"))
    assert pk.discover(other).name == "other"


@pytest.mark.parametrize("key, value", [
    ("sizes.strip_pt", "14"), ("sizes.cap_height", None), ("code.em", "wide"), ("sizes.bullet_scale", True),
    ("rules.max_elements", 0), ("rules.max_elements", 7.5), ("layouts.source_idx", "13")])
def test_a_size_that_is_not_a_number_is_refused_by_name(tmp_path, key, value):
    data = yaml.safe_load(yaml.safe_dump(MINIMAL))
    section, last = key.split(".")
    data[section][last] = value
    with pytest.raises(pk.PackageError, match=f"design.yaml: {key} is"):
        pk.load(write(tmp_path, data))


@pytest.mark.parametrize("footer", ["Mini | {title} {page}", "Mini | {0}", "Mini | {title", 7])
def test_a_footer_with_a_field_other_than_the_title_is_refused(tmp_path, footer):
    data = dict(MINIMAL, styles={"footer": footer})
    with pytest.raises(pk.PackageError, match="design.yaml: styles.footer"):
        pk.load(write(tmp_path, data))


def changed(**sections):
    """MINIMAL with the given keys changed: changed(layouts={"chapter": ...})."""
    data = yaml.safe_load(yaml.safe_dump(MINIMAL))
    for section, values in sections.items():
        data[section].update(values)
    return data


@pytest.mark.parametrize("key, value", [
    ("layouts.chapter", "Chapter"), ("layouts.agenda", "Agenda"), ("kits.furniture", "Note"),
    ("layouts.chapter", ["Chapter", 3]), ("layouts.agenda", {"name": "Agenda"}), ("kits.furniture", None)])
def test_a_name_list_that_is_not_a_list_of_names_is_refused_by_name(tmp_path, key, value):
    section, last = key.split(".")
    with pytest.raises(pk.PackageError, match=f"design.yaml: {key} is a list of names"):
        pk.load(write(tmp_path, changed(**{section: {last: value}})))


def test_name_lists_load(tmp_path):
    pkg = pk.load(write(tmp_path, changed(layouts={"chapter": ["Chapter"], "agenda": []})))
    assert pkg.get("layouts.chapter") == ["Chapter"] and pkg.get("layouts.agenda") == []


@pytest.mark.parametrize("types", [
    ["content"], {}, {"content": "Content"}, {"content": {"slots": [1]}}, {"content": {"name": 7, "slots": [1]}},
    {"content": {"name": "Content"}}])
def test_malformed_layout_types_are_refused(tmp_path, types):
    with pytest.raises(pk.PackageError, match="design.yaml: layouts.types"):
        pk.load(write(tmp_path, changed(layouts={"types": types})))


@pytest.mark.parametrize("slots", ["slots", [1, "2"], 1, None])
def test_slots_that_are_neither_a_list_of_idx_nor_agenda_are_refused(tmp_path, slots):
    types = {"content": {"name": "Content", "slots": slots}}
    with pytest.raises(pk.PackageError, match="design.yaml: layouts.types.content.slots"):
        pk.load(write(tmp_path, changed(layouts={"types": types})))


@pytest.mark.parametrize("source", ["web", "", None, ["library"]])
def test_an_icon_source_outside_library_and_any_is_refused(tmp_path, source):
    with pytest.raises(pk.PackageError, match="design.yaml: rules.icon_source is one of"):
        pk.load(write(tmp_path, changed(rules={"icon_source": source})))


@pytest.mark.parametrize("modes", ["show", [], {"show": 1}, None])
def test_modes_that_are_not_a_list_are_refused(tmp_path, modes):
    with pytest.raises(pk.PackageError, match="design.yaml: rules.modes is a list"):
        pk.load(write(tmp_path, changed(rules={"modes": modes})))


@pytest.mark.parametrize("text", ["- name: mini\n", "just a line\n", "7\n"])
def test_a_manifest_that_is_not_a_mapping_is_refused(tmp_path, text):
    (tmp_path / "design.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(pk.PackageError, match="a manifest is a mapping"):
        pk.load(tmp_path)


def test_a_manifest_that_is_no_yaml_is_refused(tmp_path):
    (tmp_path / "design.yaml").write_text("name: [mini\npaths: {", encoding="utf-8")
    with pytest.raises(pk.PackageError, match="design.yaml: not valid YAML"):
        pk.load(tmp_path)


DOC = {"title": "Title", "subtitle": "Subtitle", "heading": "Heading {level}", "bullet": "List Bullet",
       "number": "List Number", "quote": "Quote", "caption": "Caption", "table": "Grid",
       "table_text_floor_pt": 9}
SHEET = {"title": "T", "subtitle": "S", "info": "I", "head": "H", "total": "Sum", "total_label": "Total",
         "columns": {"text": {"style": "Normal"}, "int": {"style": "Normal", "format": "0"},
                     "number": {"style": "Normal"}, "euro": {"style": "Money"}, "percent": {"style": "Share"},
                     "date": {"style": "Day"}}}


def test_doc_and_sheet_styles_load(tmp_path):
    pkg = pk.load(write(tmp_path, changed(styles={"doc": DOC, "sheet": SHEET})))
    assert pkg.get("styles.doc.table") == "Grid" and pkg.get("styles.sheet.columns.int.format") == "0"


@pytest.mark.parametrize("key", ["styles.doc.table", "styles.doc.heading", "styles.doc.table_text_floor_pt",
                                 "styles.sheet.head", "styles.sheet.total_label", "styles.sheet.columns.euro",
                                 "styles.sheet.columns.date.style"])
def test_a_doc_or_sheet_style_left_out_is_named(tmp_path, key):
    data = changed(styles={"doc": DOC, "sheet": SHEET})
    *parents, last = key.split(".")
    node = data
    for k in parents:
        node[k] = dict(node[k])
        node = node[k]
    del node[last]
    with pytest.raises(pk.PackageError, match=f"design.yaml: {key} is missing"):
        pk.load(write(tmp_path, data))


@pytest.mark.parametrize("key, value, match", [
    ("doc.table", 7, "styles.doc.table is a style name"),
    ("doc.table_text_floor_pt", 0, "styles.doc.table_text_floor_pt is a positive number"),
    ("doc.heading", "Heading", r"styles.doc.heading is a style name with \{level\}"),
    ("sheet.columns", ["text"], "styles.sheet.columns maps a column type"),
    ("sheet.columns.int.format", 0, "styles.sheet.columns.int.format is a number format"),
    ("sheet.columns.text", "Normal", "styles.sheet.columns.text is"),
])
def test_a_malformed_doc_or_sheet_style_is_refused_by_name(tmp_path, key, value, match):
    data = changed(styles={"doc": dict(DOC), "sheet": yaml.safe_load(yaml.safe_dump(SHEET))})
    *parents, last = key.split(".")
    node = data["styles"]
    for k in parents:
        node = node[k]
    node[last] = value
    with pytest.raises(pk.PackageError, match=f"design.yaml: {match}"):
        pk.load(write(tmp_path, data))


@pytest.mark.parametrize("key, value", [("layouts.quote", "Quote"), ("rules.named_layouts", ["Title", None])])
def test_quote_and_named_layouts_are_name_lists(tmp_path, key, value):
    section, last = key.split(".")
    with pytest.raises(pk.PackageError, match=f"design.yaml: {key} is a list of names"):
        pk.load(write(tmp_path, changed(**{section: {last: value}})))


@pytest.mark.parametrize("rules, match", [
    ({"claim_end": ""}, "rules.claim_end is the characters"),
    ({"claim_end": ["."]}, "rules.claim_end is the characters"),
    ({"chapter_is_agenda_item": "yes"}, "rules.chapter_is_agenda_item is true or false"),
    ({"default_language": 1}, "rules.default_language is a language code"),
    ({"language": ["de"]}, "rules.language maps a language code"),
    ({"language": {"de": {"pronouns": "sie"}}}, "rules.language.de.pronouns is a list of words"),
    ({"language": {"de": {"pronouns_any_case": [""]}}}, "rules.language.de.pronouns_any_case is a list of words"),
    ({"language": {"de": {"abbreviations": ["bzw"]}}}, "rules.language.de.abbreviations is a list of"),
    ({"language": {"de": {"ordinals": 1}}}, "rules.language.de.ordinals is true or false"),
    ({"language": {"de": {"plural": []}}}, r"rules.language.de: unknown key \['plural'\]"),
    ({"default_language": "fr"}, r"rules.default_language is a language code the builders know \(\['de', 'en'\]\), not 'fr'"),
    ({"language": {"de": {}, "fr": {}, "xx": {}}}, r"rules.language: \['fr', 'xx'\] are not language codes the builders know"),
])
def test_malformed_lint_rules_are_refused_by_name(tmp_path, rules, match):
    with pytest.raises(pk.PackageError, match=f"design.yaml: {match}"):
        pk.load(write(tmp_path, changed(rules=rules)))


def test_lint_rules_load(tmp_path):
    rules = {"claim_end": ".", "named_layouts": ["Title"], "chapter_is_agenda_item": False,
             "default_language": "en", "language": {"en": {"pronouns": ["it"], "abbreviations": ["e. g."]}}}
    pkg = pk.load(write(tmp_path, changed(rules=rules)))
    assert pkg.get("rules.language.en.pronouns") == ["it"]


@pytest.mark.parametrize("key", ["number_on_light", "number_on_dark"])
@pytest.mark.parametrize("value", ["night", "FF0000", "accent7", "tx3", "", 1, None, ["tx1"], 'tx1"/><a:b x="'])
def test_a_number_color_that_is_no_scheme_color_is_refused_by_key(tmp_path, key, value):
    with pytest.raises(pk.PackageError, match=f"design.yaml: roles.{key} is a scheme color"):
        pk.load(write(tmp_path, changed(roles={key: value})))


@pytest.mark.parametrize("value", ["bg1", "tx1", "bg2", "tx2", "accent1", "accent6", "hlink", "folHlink"])
def test_every_scheme_color_is_a_number_color(tmp_path, value):
    pkg = pk.load(write(tmp_path, changed(roles={"number_on_light": value, "number_on_dark": value})))
    assert pkg.get("roles.number_on_light") == value


@pytest.mark.parametrize("env", [["DATA"], "DATA", {"DATA": 3}, {"DATA": ""}, {"DATA": None}])
def test_an_env_that_is_not_a_mapping_of_defaults_is_refused(tmp_path, env):
    with pytest.raises(pk.PackageError, match="design.yaml: env maps a variable"):
        pk.load(write(tmp_path, dict(MINIMAL, env=env)))


@pytest.mark.parametrize("font", [7, None, "", ["Mono"], True])
def test_a_code_font_that_is_not_a_name_is_refused(tmp_path, font):
    with pytest.raises(pk.PackageError, match="design.yaml: code.font is a font name"):
        pk.load(write(tmp_path, changed(code={"font": font})))


@pytest.mark.parametrize("slots", [[True], [1, False]])
def test_a_bool_in_slots_is_refused(tmp_path, slots):
    types = {"content": {"name": "Content", "slots": slots}}
    with pytest.raises(pk.PackageError, match="design.yaml: layouts.types.content.slots"):
        pk.load(write(tmp_path, changed(layouts={"types": types})))


@pytest.mark.parametrize("attr, file, text, match", [
    ("tokens", "t.json", "{not json", "paths.tokens: .* not valid JSON"),
    ("tokens", "t.json", b"\xff\xfe{}", "paths.tokens: .* not UTF-8"),
    ("tokens", "t.json", "[]", "paths.tokens: .* tokens are a mapping"),
    ("tokens", "t.json", '{"theme": {"colors": []}, "layouts": []}', "paths.tokens: .* theme.colors"),
    ("tokens", "t.json", '{"theme": {"colors": {}}}', "paths.tokens: .* layouts"),
    ("tokens", "t.json", '{"theme": {"colors": {}}, "layouts": ["Title"]}', "paths.tokens: .* layouts"),
    ("tokens", "t.json", '{"theme": {"colors": {}}, "layouts": [], "brand": []}', "paths.tokens: .* brand"),
    ("library", "l.json", "{not json", "paths.library_index: .* not valid JSON"),
    ("library", "l.json", '{"slides": [{"kit": "k"}]}', "paths.library_index: .* slides"),
    ("pictograms", "p.json", '{"pictograms": 3}', "paths.pictograms_index: .* pictograms")])
def test_a_malformed_json_file_is_refused_by_key(tmp_path, attr, file, text, match):
    pkg = pk.load(write(tmp_path, MINIMAL))
    (tmp_path / file).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    with pytest.raises(pk.PackageError, match=match):
        getattr(pkg, attr)


def test_a_manifest_with_bad_yaml_is_refused_in_one_line(tmp_path):
    (tmp_path / "design.yaml").write_text("name: [unclosed\n", encoding="utf-8")
    with pytest.raises(pk.PackageError, match="not valid YAML: line") as e:
        pk.load(tmp_path)
    assert "\n" not in str(e.value)


def test_every_language_has_its_locale_id():
    """A sheet shows its figures in its language's Windows locale id: a language without one cannot be added."""
    assert set(pk.LCIDS) == set(pk.LANGUAGES)
    assert all(isinstance(v, int) and 0 < v <= 0xFFFF for v in pk.LCIDS.values())
    assert (pk.LCIDS["de"], pk.LCIDS["en"]) == (0x0407, 0x0409)
