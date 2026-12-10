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
    "code.font", "code.em", "code.ground", "code.text", "code.key",
    "styles.footer",
    "rules.max_elements", "rules.modes", "rules.icon_source",
    "kits.furniture",
)
# Keys that must hold a number above 0, and keys that must hold a whole number.
NUMBERS = ("sizes.strip_pt", "sizes.strip_muted_pct", "sizes.display_number_pt", "sizes.bullet_scale",
           "sizes.cap_height", "sizes.top_margin", "code.em")
COUNTS = ("layouts.source_idx", "rules.max_elements")
POSITIVE = ("rules.max_elements",)
ICON_SOURCES = ("library", "any")
# Keys that, when given, hold a list of names (layout names, shape name prefixes).
NAME_LISTS = ("layouts.chapter", "layouts.agenda", "kits.furniture")
VARIABLE = re.compile(r"^\$(?:\{(\w+)\}|(\w+))(?=/|$)")


class PackageError(ValueError):
    """The package's manifest or a file it names is missing or malformed."""


_MISSING = object()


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

    def file(self, key):
        """The path at paths.<key>, refused by name when the file is not there."""
        p = self.path(key)
        if not p.exists():
            raise PackageError(f"{MANIFEST}: paths.{key} not found at {p}")
        return p

    def _json(self, key):
        return json.loads(self.file(key).read_text(encoding="utf-8"))

    @cached_property
    def tokens(self):
        return self._json("tokens")

    @cached_property
    def library(self):
        """{"kit#slide": entry} from the library index."""
        return {f"{e['kit']}#{e['slide']}": e for e in self._json("library_index")["slides"]}

    @cached_property
    def pictograms(self):
        """{name: {variant: svg path}} from the pictogram index, paths relative to the index."""
        index = self.file("pictograms_index")
        out = {}
        for e in self._json("pictograms_index")["pictograms"]:
            out.setdefault(e["name"], {})[e["variant"]] = index.parent / e["file"]
        return out

    def color(self, name):
        """The hex (upper case, no '#') of a role or a token color name."""
        roles = self.data.get("roles") or {}
        token = roles.get(name, name)
        colors = (self.tokens.get("brand") or {}).get("colors") or {}
        entry = colors.get(token)
        if not isinstance(entry, dict) or not str(entry.get("hex", "")).startswith("#"):
            raise PackageError(f"{MANIFEST}: color {name!r} names the token color {token!r}, which the "
                               f"package's tokens (brand.colors) do not hold")
        return entry["hex"][1:].upper()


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
        if slots != "agenda" and not (isinstance(slots, list) and all(isinstance(i, int) for i in slots)):
            raise PackageError(f"{MANIFEST}: layouts.types.{t}.slots is a list of placeholder idx or 'agenda'")
    for key in NUMBERS:
        value = pkg.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise PackageError(f"{MANIFEST}: {key} is a positive number, not {value!r}")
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


def load(root):
    """Load and check the package at `root` (a directory holding design.yaml)."""
    root = Path(root).expanduser()
    manifest = root / MANIFEST
    if not manifest.is_file():
        raise PackageError(f"{MANIFEST} not found in {root}; a design package holds one at its root")
    try:
        data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise PackageError(f"{manifest}: not valid YAML: {e}") from None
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
