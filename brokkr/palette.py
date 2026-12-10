"""The diagram palette: design.yaml's `diagram:` section as the flat JSON profile
galdr's diagram skill reads (`diagram-profiles/<name>.json`).

    diagram:
      background, text, muted, line   token color names
      accents                         six or more token color names, in order
      roles                           primary, secondary, before, after: indexes into accents
      tint                            0 to 1
      font_family                     Excalidraw font id (integer)
      roughness, name, description    optional (0 to 2; name defaults to the package's)
"""
import json
import re
from pathlib import Path

from .package import MANIFEST, PackageError

COLORS = ("background", "text", "muted", "line")
ROLES = ("primary", "secondary", "before", "after")
MIN_ACCENTS = 6  # the diagram skill refuses fewer
NAME = re.compile(r"[a-z0-9-]+")  # the skill finds a profile by a name of this shape


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _color(pkg, key, name):
    if not isinstance(name, str) or not name:
        raise PackageError(f"{MANIFEST}: {key} is a token color name, not {name!r}")
    pkg.tokens  # a missing or malformed tokens file is its own error, not a color the tokens lack
    try:
        return "#" + pkg.color(name)
    except PackageError:
        raise PackageError(f"{MANIFEST}: {key} names {name!r}, which the package's tokens "
                           f"(brand.colors) do not hold") from None


def profile(pkg):
    """The profile dict for the package's `diagram:` section, refused by key when it is wrong."""
    section = pkg.get("diagram")
    if not isinstance(section, dict):
        raise PackageError(f"{MANIFEST}: diagram is a mapping (background, text, muted, line, accents, roles, "
                           f"tint, font_family)")
    out = {}
    for key in COLORS:
        out[key] = _color(pkg, f"diagram.{key}", pkg.get(f"diagram.{key}"))
    names = pkg.get("diagram.accents")
    if not isinstance(names, list) or len(names) < MIN_ACCENTS:
        raise PackageError(f"{MANIFEST}: diagram.accents is a list of {MIN_ACCENTS} or more token color names")
    out["accents"] = [_color(pkg, f"diagram.accents[{i}]", n) for i, n in enumerate(names)]
    roles = pkg.get("diagram.roles")
    if not isinstance(roles, dict):
        raise PackageError(f"{MANIFEST}: diagram.roles maps {', '.join(ROLES)} to an index into accents")
    for key in ROLES:
        v = roles.get(key)
        if not _int(v) or not 0 <= v < len(names):
            raise PackageError(f"{MANIFEST}: diagram.roles.{key} is an index into accents "
                               f"(0 to {len(names) - 1}), not {v!r}")
    out["roles"] = {k: roles[k] for k in ROLES}
    tint = pkg.get("diagram.tint")
    if isinstance(tint, bool) or not isinstance(tint, (int, float)) or not 0 <= tint <= 1:
        raise PackageError(f"{MANIFEST}: diagram.tint is a number from 0 to 1, not {tint!r}")
    out["tint"] = tint
    font = pkg.get("diagram.font_family")
    if not _int(font) or font < 1:
        raise PackageError(f"{MANIFEST}: diagram.font_family is an Excalidraw font id (a whole number from 1), "
                           f"not {font!r}")
    out["font_family"] = font
    if "roughness" in section:
        rough = section["roughness"]
        if not _int(rough) or not 0 <= rough <= 2:
            raise PackageError(f"{MANIFEST}: diagram.roughness is 0, 1 or 2, not {rough!r}")
        out["roughness"] = rough
    name = section.get("name", pkg.name)
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise PackageError(f"{MANIFEST}: diagram.name is a profile name (lower-case letters, digits, hyphens), "
                           f"not {name!r}")
    out["name"] = name
    desc = section.get("description", f"The {pkg.name} design package's diagram palette.")
    if not isinstance(desc, str):
        raise PackageError(f"{MANIFEST}: diagram.description is text, not {desc!r}")
    out["description"] = desc
    return out


def render(prof):
    """The profile as bytes: sorted keys, two-space indent, trailing newline."""
    return (json.dumps(prof, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def write(pkg, out=None):
    """Write the profile to `out`, by default diagram-profiles/<name>.json in the package; return the path."""
    prof = profile(pkg)
    path = Path(out) if out else pkg.root / "diagram-profiles" / f"{prof['name']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(render(prof))
    return path
