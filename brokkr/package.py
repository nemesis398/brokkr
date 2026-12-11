"""A design package: the manifest `design.yaml` at its root and the files it names.

The generators keep no design value of their own. Every path, layout name, color role,
size, style name and house rule comes from the package; this module loads the manifest,
refuses one that leaves out a key, and resolves the paths it names.

A path is relative to the package root, or starts at an environment variable the
package names (`$NAME/...` or `${NAME}/...`); the manifest's `env` mapping gives each
variable its default when it is not set.
"""
import json
import os
import re
from functools import cached_property
from pathlib import Path

import yaml

MANIFEST = "design.yaml"

# The keys every package gives; a missing one is refused when the package loads.
REQUIRED = (
    "name",
    "paths.master", "paths.tokens", "paths.library_index", "paths.pictograms_index", "paths.kits_dir",
    "layouts.types", "layouts.source_idx",
    "roles.ink", "roles.accent", "roles.accent_soft", "roles.ground", "roles.on_ground",
    "roles.number_on_light", "roles.number_on_dark",
    "sizes.strip_pt", "sizes.strip_muted_pct", "sizes.display_number_pt", "sizes.bullet_scale",
    "sizes.cap_height", "sizes.top_margin",
    "code.font", "code.ground", "code.text", "code.key",
    "styles.footer",
    "rules.max_elements", "rules.modes", "rules.icon_source",
    "kits.furniture",
)
# Keys that must hold a number above 0, and keys that must hold a whole number.
NUMBERS = ("sizes.strip_pt", "sizes.strip_muted_pct", "sizes.display_number_pt", "sizes.bullet_scale",
           "sizes.cap_height", "sizes.top_margin")
COUNTS = ("layouts.source_idx", "rules.max_elements")
POSITIVE = ("rules.max_elements",)
ICON_SOURCES = ("library", "any")
# The colors of a master's theme a run may name (a:schemeClr): the display number's colors.
SCHEME_COLORS = ("bg1", "tx1", "bg2", "tx2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
                 "hlink", "folHlink")
NUMBER_COLORS = ("roles.number_on_light", "roles.number_on_dark")
# Keys that, when given, hold a list of names (layout names, shape name prefixes).
NAME_LISTS = ("layouts.chapter", "layouts.agenda", "layouts.quote", "rules.named_layouts", "kits.furniture")
# The language codes the builders know, with the tag each writes into the file it builds and the Windows locale id
# a sheet shows its figures in, side by side: a language cannot come without either.
LOCALES = {"de": ("de-DE", 0x0407), "en": ("en-US", 0x0409)}
LANGUAGES = {code: tag for code, (tag, _) in LOCALES.items()}
LCIDS = {code: lcid for code, (_, lcid) in LOCALES.items()}
# styles.doc and styles.sheet are optional, but whole when given: doc.py and sheet.py read them.
DOC_STYLES = ("title", "subtitle", "heading", "bullet", "number", "quote", "caption", "table")
SHEET_STYLES = ("title", "subtitle", "info", "head", "total", "total_label")
SHEET_COLUMNS = ("text", "int", "number", "euro", "percent", "date")  # the column types of sheet.yaml
LANGUAGE_KEYS = ("pronouns", "pronouns_any_case", "abbreviations", "ordinals")
VARIABLE = re.compile(r"^\$(?:\{(\w+)\}|(\w+))(?=/|$)")
HEX = re.compile(r"#[0-9a-fA-F]{6}")  # a color as the tokens give it; anything else could leave a style or an XML attribute


class PackageError(ValueError):
    """The package's manifest or a file it names is missing or malformed."""


def yaml_problem(e):
    """A YAML error in one line: where it is and what is wrong."""
    mark = getattr(e, "problem_mark", None)
    where = f"line {mark.line + 1}, column {mark.column + 1}: " if mark else ""
    return where + " ".join(str(getattr(e, "problem", None) or e).split())


_MISSING = object()


def under(base, value):
    """`value` below `base`: "~" is the home folder, and an absolute value stands alone, as in `paths:`."""
    try:
        return Path(base) / Path(str(value)).expanduser()
    except RuntimeError:  # "~user" of a user that does not exist, or no home folder: left as it is
        return Path(base) / str(value)


class Package:
    def __init__(self, root, data):
        self.root = Path(root).resolve()
        self.data = data

    def __repr__(self):
        return f"Package({self.name!r}, {self.root})"

    @property
    def name(self):
        return self.get("name")

    def get(self, key, default=_MISSING):
        """The value at a dotted key ("sizes.strip_pt"); a missing key is refused by name."""
        node = self.data
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                if default is not _MISSING:
                    return default
                raise PackageError(f"{MANIFEST}: {key} is missing (in {self.root})")
            node = node[part]
        return node

    def _resolve(self, key, value):
        if not isinstance(value, str) or not value:
            raise PackageError(f"{MANIFEST}: {key} is a path, not {value!r}")
        m = VARIABLE.match(value)
        if m:
            var = m.group(1) or m.group(2)
            base = os.environ.get(var) or (self.data.get("env") or {}).get(var)
            if not base:
                raise PackageError(f"{MANIFEST}: {key} starts at ${var}, which is not set and has no default "
                                   f"under env")
            return Path(base).expanduser() / value[m.end():].lstrip("/")
        return self.root / Path(value).expanduser()

    def path(self, key):
        """The path at paths.<key>."""
        value = self.get(f"paths.{key}")
        if isinstance(value, list):
            raise PackageError(f"{MANIFEST}: paths.{key} is a list; ask for paths()")
        return self._resolve(f"paths.{key}", value)

    def paths(self, key):
        """The paths at paths.<key>, a path or a list of them."""
        value = self.get(f"paths.{key}")
        values = value if isinstance(value, list) else [value]
        return [self._resolve(f"paths.{key}", v) for v in values]

    def fonts(self):
        """The font folders at paths.fonts (one or a list), absolute; none when the key is absent.

        The builder calls mount each one; a folder that is not there is refused by name here,
        at the call, so build and check still run on a machine without the fonts.
        """
        if self.get("paths.fonts", None) is None:
            return []
        found = []
        for p in self.paths("fonts"):
            if not p.is_dir():
                raise PackageError(f"{MANIFEST}: paths.fonts: no font folder at {p}")
            found.append(p.resolve())
        return found

    def file(self, key):
        """The path at paths.<key>, refused by name when the file is not there."""
        p = self.path(key)
        if not p.exists():
            raise PackageError(f"{MANIFEST}: paths.{key} not found at {p}")
        return p

    def _json(self, key):
        path = self.file(key)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except UnicodeDecodeError as e:
            raise PackageError(f"{MANIFEST}: paths.{key}: {path} is not UTF-8 text (byte {e.start})") from None
        except json.JSONDecodeError as e:
            raise PackageError(f"{MANIFEST}: paths.{key}: {path} is not valid JSON ({e})") from None

    def _malformed(self, key, what):
        return PackageError(f"{MANIFEST}: paths.{key}: {self.path(key)} {what}")

    @cached_property
    def tokens(self):
        """The design tokens: theme.colors (the master's theme), layouts (its layout names), brand."""
        data = self._json("tokens")
        if not isinstance(data, dict):
            raise self._malformed("tokens", "is no mapping; the tokens are a mapping")
        theme = data.get("theme")
        if not (isinstance(theme, dict) and isinstance(theme.get("colors"), dict)):
            raise self._malformed("tokens", "has no theme.colors mapping (the master's theme colors)")
        layouts = data.get("layouts")
        if not (isinstance(layouts, list) and all(isinstance(l, dict) and _is_name(l.get("name")) for l in layouts)):
            raise self._malformed("tokens", "has no layouts list of {name} (the master's layouts)")
        brand = data.get("brand", {})
        if not (isinstance(brand, dict) and isinstance(brand.get("colors", {}), dict)):
            raise self._malformed("tokens", "has a brand that is no mapping with a colors mapping")
        return data

    def _entries(self, key, list_key, fields):
        data = self._json(key)
        entries = data.get(list_key) if isinstance(data, dict) else None
        if not (isinstance(entries, list) and all(
                isinstance(e, dict) and all(isinstance(e.get(f), (str, int)) and not isinstance(e.get(f), bool)
                                            for f in fields) for e in entries)):
            raise self._malformed(key, f"has no {list_key} list whose entries each give {', '.join(fields)}")
        return entries

    @cached_property
    def library(self):
        """{"kit#slide": entry} from the library index."""
        return {f"{e['kit']}#{e['slide']}": e for e in self._entries("library_index", "slides", ("kit", "slide"))}

    @cached_property
    def pictograms(self):
        """{name: {variant: svg path}} from the pictogram index, paths relative to the index."""
        index = self.file("pictograms_index")
        out = {}
        for e in self._entries("pictograms_index", "pictograms", ("name", "variant", "file")):
            out.setdefault(e["name"], {})[e["variant"]] = under(index.parent, e["file"])
        return out

    def color(self, name):
        """The hex (upper case, no '#') of a role or a token color name."""
        roles = self.data.get("roles") or {}
        token = roles.get(name, name)
        colors = (self.tokens.get("brand") or {}).get("colors") or {}
        entry = colors.get(token)
        if not isinstance(entry, dict) or "hex" not in entry:
            raise PackageError(f"{MANIFEST}: color {name!r} names the token color {token!r}, which the "
                               f"package's tokens (brand.colors) do not hold")
        return hex_color(entry["hex"], f"brand.colors.{token}.hex")[1:]


def hex_color(value, where):
    """'#RRGGBB' (upper case) from the tokens' `where`, refused by key when it is anything else."""
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise PackageError(f"{MANIFEST}: paths.tokens: {where} is a color like #RRGGBB, not {value!r}")
    return value.upper()


def _check(pkg):
    for key in REQUIRED:
        pkg.get(key)
    types = pkg.get("layouts.types")
    if not isinstance(types, dict) or not types:
        raise PackageError(f"{MANIFEST}: layouts.types maps a slide type to {{name, slots}}")
    for t, spec in types.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("name"), str) or "slots" not in spec:
            raise PackageError(f"{MANIFEST}: layouts.types.{t} needs a name and slots")
        slots = spec["slots"]
        if slots != "agenda" and not (isinstance(slots, list) and all(
                isinstance(i, int) and not isinstance(i, bool) for i in slots)):
            raise PackageError(f"{MANIFEST}: layouts.types.{t}.slots is a list of placeholder idx or 'agenda'")
    env = pkg.get("env", None)
    if env is not None and not (isinstance(env, dict) and all(
            isinstance(k, str) and _is_name(v) for k, v in env.items())):
        raise PackageError(f"{MANIFEST}: env maps a variable name to its default path, not {env!r}")
    fonts = pkg.get("paths.fonts", None)
    if fonts is not None and not (_is_name(fonts) or isinstance(fonts, list) and all(_is_name(f) for f in fonts)):
        raise PackageError(f"{MANIFEST}: paths.fonts is a font folder or a list of them, not {fonts!r}")
    art = pkg.get("artifact", None)
    if art is not None and not (isinstance(art, dict) and not set(art) - {"embed_fonts"}
                                and isinstance(art.get("embed_fonts", False), bool)):
        raise PackageError(f"{MANIFEST}: artifact is a mapping whose one key, embed_fonts, is true or false "
                           f"(true only when the fonts' licence lets them be passed on), not {art!r}")
    if not _is_name(pkg.get("code.font")):
        raise PackageError(f"{MANIFEST}: code.font is a font name, not {pkg.get('code.font')!r}")
    for key in NUMBERS:
        value = pkg.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise PackageError(f"{MANIFEST}: {key} is a positive number, not {value!r}")
    code_em = pkg.get("code.em", None)  # given for fixed-width code type only; without it a code box is measured
    if code_em is not None and (isinstance(code_em, bool) or not isinstance(code_em, (int, float)) or code_em <= 0):
        raise PackageError(f"{MANIFEST}: code.em is a positive number (the em width of every glyph of fixed-width "
                           f"code type), not {code_em!r}")
    char_em = pkg.get("sizes.char_em", None)
    if char_em is not None and (isinstance(char_em, bool) or not isinstance(char_em, (int, float))
                                or not 0 < char_em <= 1):
        raise PackageError(f"{MANIFEST}: sizes.char_em is a number above 0 and at most 1 (the em width of "
                           f"every character, 0.6 for fixed-width type), not {char_em!r}")
    for key in COUNTS:
        value = pkg.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0 or (key in POSITIVE and not value):
            raise PackageError(f"{MANIFEST}: {key} is a whole number{' above 0' if key in POSITIVE else ''}, "
                               f"not {value!r}")
    for key in NAME_LISTS:
        value = pkg.get(key, None)
        if (value is not None or key in REQUIRED) and not (
                isinstance(value, list) and all(isinstance(v, str) and v for v in value)):
            raise PackageError(f"{MANIFEST}: {key} is a list of names, not {value!r}")
    for key in NUMBER_COLORS:
        value = pkg.get(key)
        if not isinstance(value, str) or value not in SCHEME_COLORS:
            raise PackageError(f"{MANIFEST}: {key} is a scheme color of the master ({', '.join(SCHEME_COLORS)}), "
                               f"not {value!r}")
    footer = pkg.get("styles.footer")
    try:
        if not isinstance(footer, str):
            raise TypeError
        footer.format(title="")
    except (KeyError, IndexError, ValueError, TypeError):
        raise PackageError(f"{MANIFEST}: styles.footer is a text whose only field is {{title}}, "
                           f"not {footer!r}") from None
    if pkg.get("rules.icon_source") not in ICON_SOURCES:
        raise PackageError(f"{MANIFEST}: rules.icon_source is one of {list(ICON_SOURCES)}")
    if not isinstance(pkg.get("rules.modes"), list) or not pkg.get("rules.modes"):
        raise PackageError(f"{MANIFEST}: rules.modes is a list of mode names")
    _check_office(pkg)
    _check_lint_rules(pkg)


def _is_name(value):
    return isinstance(value, str) and bool(value.strip())


def _check_office(pkg):
    if pkg.get("styles.doc", None) is not None:
        for key in DOC_STYLES:
            if not _is_name(pkg.get(f"styles.doc.{key}")):
                raise PackageError(f"{MANIFEST}: styles.doc.{key} is a style name of the doc template")
        heading = pkg.get("styles.doc.heading")
        if "{level}" not in heading:
            raise PackageError(f"{MANIFEST}: styles.doc.heading is a style name with {{level}} (1 to 3)")
        floor = pkg.get("styles.doc.table_text_floor_pt")
        if isinstance(floor, bool) or not isinstance(floor, (int, float)) or floor <= 0:
            raise PackageError(f"{MANIFEST}: styles.doc.table_text_floor_pt is a positive number, not {floor!r}")
    if pkg.get("styles.sheet", None) is not None:
        for key in SHEET_STYLES:
            if not _is_name(pkg.get(f"styles.sheet.{key}")):
                raise PackageError(f"{MANIFEST}: styles.sheet.{key} is a style name of the sheet template"
                                   if key != "total_label" else f"{MANIFEST}: styles.sheet.total_label is a text")
        columns = pkg.get("styles.sheet.columns")
        if not isinstance(columns, dict):
            raise PackageError(f"{MANIFEST}: styles.sheet.columns maps a column type to {{style, format}}")
        for kind in SHEET_COLUMNS:
            spec = pkg.get(f"styles.sheet.columns.{kind}")
            if not isinstance(spec, dict) or set(spec) - {"style", "format"}:
                raise PackageError(f"{MANIFEST}: styles.sheet.columns.{kind} is {{style, format}}, not {spec!r}")
            if not _is_name(pkg.get(f"styles.sheet.columns.{kind}.style")):
                raise PackageError(f"{MANIFEST}: styles.sheet.columns.{kind}.style is a style name")
            if "format" in spec and not _is_name(spec["format"]):
                raise PackageError(f"{MANIFEST}: styles.sheet.columns.{kind}.format is a number format")


def _check_lint_rules(pkg):
    end = pkg.get("rules.claim_end", None)
    if end is not None and not (isinstance(end, str) and end and not any(c.isspace() for c in end)):
        raise PackageError(f"{MANIFEST}: rules.claim_end is the characters a claim may end with, not {end!r}")
    if not isinstance(pkg.get("rules.chapter_is_agenda_item", False), bool):
        raise PackageError(f"{MANIFEST}: rules.chapter_is_agenda_item is true or false")
    lang = pkg.get("rules.default_language", None)
    if lang is not None and lang not in LANGUAGES:
        raise PackageError(f"{MANIFEST}: rules.default_language is a language code the builders know "
                           f"({sorted(LANGUAGES)}), not {lang!r}")
    languages = pkg.get("rules.language", None)
    if languages is None:
        return
    if not isinstance(languages, dict) or not all(isinstance(v, dict) for v in languages.values()):
        raise PackageError(f"{MANIFEST}: rules.language maps a language code to its pronouns and abbreviations")
    unknown = sorted(set(languages) - set(LANGUAGES), key=str)
    if unknown:
        raise PackageError(f"{MANIFEST}: rules.language: {unknown} are not language codes the builders know "
                           f"({sorted(LANGUAGES)})")
    for code, spec in languages.items():
        extra = set(spec) - set(LANGUAGE_KEYS)
        if extra:
            raise PackageError(f"{MANIFEST}: rules.language.{code}: unknown key {sorted(extra)}")
        for key in ("pronouns", "pronouns_any_case"):
            words = spec.get(key, [])
            if not (isinstance(words, list) and all(isinstance(w, str) and re.fullmatch(r"\w+", w) for w in words)):
                raise PackageError(f"{MANIFEST}: rules.language.{code}.{key} is a list of words, not {words!r}")
        abbreviations = spec.get("abbreviations", [])
        if not (isinstance(abbreviations, list) and all(_is_name(a) and a.endswith(".") for a in abbreviations)):
            raise PackageError(f"{MANIFEST}: rules.language.{code}.abbreviations is a list of abbreviations as "
                               f"written, each ending with its full stop (\"z. B.\", \"etc.\")")
        if not isinstance(spec.get("ordinals", False), bool):
            raise PackageError(f"{MANIFEST}: rules.language.{code}.ordinals is true or false")


def load(root):
    """Load and check the package at `root` (a directory holding design.yaml)."""
    root = Path(root).expanduser()
    manifest = root / MANIFEST
    if not manifest.is_file():
        raise PackageError(f"{MANIFEST} not found in {root}; a design package holds one at its root")
    try:
        data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise PackageError(f"{manifest}: not valid YAML: {yaml_problem(e)}") from None
    except UnicodeDecodeError as e:
        raise PackageError(f"{manifest}: not UTF-8 text (byte {e.start})") from None
    if not isinstance(data, dict):
        raise PackageError(f"{manifest}: a manifest is a mapping")
    pkg = Package(root, data)
    _check(pkg)
    return pkg


def discover(given=None):
    """The package to use: the one given, else BROKKR_PACKAGE, else the package this copy
    of brokkr is vendored into (the nearest directory above it that holds design.yaml)."""
    if given:
        return load(given)
    env = os.environ.get("BROKKR_PACKAGE")
    if env:
        return load(env)
    for parent in Path(__file__).resolve().parents[1:]:
        if (parent / MANIFEST).is_file():
            return load(parent)
    raise PackageError("no design package: give --package DIR or set BROKKR_PACKAGE")
