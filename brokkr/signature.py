"""A mail signature: the package's HTML and text templates, filled from a person file, then checked.

The package's `design.yaml` holds a `signature:` section: `html` and `text` (template paths)
and optionally `logo_url_prefix`, the only external address an image may load from. The
templates use `${field}` for a value of the person file and `${color_<name>}` for a color of
the package (a brand color or a role, as `#RRGGBB`). A field the template uses and the person
lacks is an error naming it.
"""
import html as htmllib
import re
import string
from pathlib import Path

import yaml
from lxml import etree, html as lxhtml

from .package import MANIFEST, PackageError, yaml_problem

MAX_WIDTH = 600
MIN_CONTRAST = 4.5
DARK_RULE = re.compile(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{", re.I)
LINK_SCHEMES = ("mailto:", "tel:", "https:")
NAMED = {"white": (255, 255, 255), "black": (0, 0, 0)}


class SignatureError(ValueError):
    """The signature cannot be built: its template, person file or result is wrong."""


def _section(pkg):
    """The signature section, validated: (html path, text path, logo prefix or None)."""
    sec = pkg.get("signature")
    if not isinstance(sec, dict):
        raise PackageError(f"{MANIFEST}: signature is a mapping with html and text")
    paths = []
    for key in ("html", "text"):
        value = sec.get(key)
        if not isinstance(value, str) or not value:
            raise PackageError(f"{MANIFEST}: signature.{key} is missing; it names a template file in the package")
        path = pkg._resolve(f"signature.{key}", value)
        if not path.is_file():
            raise PackageError(f"{MANIFEST}: signature.{key} not found at {path}")
        paths.append(path)
    prefix = sec.get("logo_url_prefix")
    if prefix is not None and not (isinstance(prefix, str) and prefix.startswith("https://")
                                            and prefix.endswith("/")):
        raise PackageError(f"{MANIFEST}: signature.logo_url_prefix is an https:// address ending in /, "
                           f"not {prefix!r}")
    return paths[0], paths[1], prefix


def _colors(pkg):
    """{"color_<name>": "#RRGGBB"} for every brand color and role of the package."""
    names = set((pkg.tokens.get("brand") or {}).get("colors") or {}) | set(pkg.data.get("roles") or {})
    out = {}
    for name in sorted(names):
        try:
            out[f"color_{name}"] = "#" + pkg.color(name)
        except PackageError:
            pass  # a role naming a theme color has no hex; the template cannot use it
    return out


def _person(path):
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except UnicodeDecodeError as e:
        raise SignatureError(f"{path}: not UTF-8 text (byte {e.start})") from None
    except yaml.YAMLError as e:
        raise SignatureError(f"{path}: not valid YAML: {yaml_problem(e)}") from None
    if not isinstance(data, dict):
        raise SignatureError(f"{path}: a person file is a mapping of field to value")
    return {str(k): ("" if v is None else str(v)).strip() for k, v in data.items()}


def _fill(template, values, escape, label):
    class Mapping(dict):
        def __missing__(self, key):
            if key.startswith("color_"):
                raise SignatureError(f"{label} uses ${{{key}}}, which the package's tokens do not name")
            raise SignatureError(f"{label} uses ${{{key}}}, which the person file lacks")
    mapping = Mapping()
    for k, v in values.items():
        if v == "" and not k.startswith("color_"):
            continue  # an empty value counts as missing
        mapping[k] = htmllib.escape(v, quote=True) if escape and not k.startswith("color_") else v
    try:
        return string.Template(template).substitute(mapping)
    except ValueError as e:
        raise SignatureError(f"{label}: {e}") from None


def _rgb(value):
    v = value.strip().lower()
    if v in NAMED:
        return NAMED[v]
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        h = "".join(c * 2 for c in h) if len(h) == 3 else h
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", v)
    if m:
        return tuple(min(255, int(g)) for g in m.groups())
    return None


def _luminance(rgb):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = map(lin, rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _declarations(style):
    """{property: value} of an inline style, last one wins."""
    out = {}
    for part in re.split(r";(?![^(]*\))", style or ""):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = re.sub(r"\s*!important\s*$", "", v.strip(), flags=re.I)
    return out


def _background(el):
    """The background color string declared on an element, or None."""
    d = _declarations(el.get("style"))
    if "background-color" in d:
        return d["background-color"]
    bg = d.get("background")
    if bg:
        for token in re.findall(r"#[0-9a-fA-F]{3,6}\b|rgb\([^)]*\)|\b(?:white|black)\b", bg):
            return token
    return el.get("bgcolor")


def _dark_block(css):
    """(the style block with its dark-mode rules cut out, whether it held one)."""
    rest, found = css, False
    while m := DARK_RULE.search(rest):
        depth, i = 1, m.end()
        while i < len(rest) and depth:
            depth += {"{": 1, "}": -1}.get(rest[i], 0)
            i += 1
        rest = rest[:m.start()] + rest[i:]
        found = True
    return rest.strip(), found


def check_html(html, text, person, ground, prefix=None):
    """Every problem of a filled signature, one line each; [] when it is sound."""
    problems = []
    try:
        root = lxhtml.document_fromstring(html)
    except (etree.ParserError, ValueError) as e:
        return [f"signature.html is no HTML: {e}"]

    styles = root.xpath("//style")
    dark = False
    for s in styles:
        rest, found = _dark_block(s.text or "")
        dark = dark or found
        if rest:
            problems.append("style block holds more than a prefers-color-scheme: dark rule; "
                            "use inline style attributes")
        if "@import" in (s.text or ""):
            problems.append("style block imports a stylesheet")
    if len(styles) > 1:
        problems.append(f"{len(styles)} style blocks; one holding the dark-mode rule is allowed")
    if not dark:
        problems.append("the dark-mode rule @media (prefers-color-scheme: dark) is missing")
    for link in root.xpath("//link|//script"):
        problems.append(f"<{link.tag}> element: no external stylesheet or script, use inline styles")

    def allowed_url(u):
        return bool(prefix) and u.startswith(prefix)
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for attr in ("src", "background"):
            if el.get(attr) is not None and not allowed_url(el.get(attr).strip()):
                problems.append(f"{attr} {el.get(attr)!r} is outside logo_url_prefix")
        if el.get("srcset") is not None:
            for candidate in el.get("srcset").split(","):
                u = candidate.strip().split(None, 1)[0] if candidate.strip() else ""
                if not allowed_url(u):
                    problems.append(f"srcset {u!r} is outside logo_url_prefix")
        href = el.get("href")
        if href is not None and not (href.strip().lower().startswith(LINK_SCHEMES) or allowed_url(href.strip())):
            problems.append(f"href {href!r} is not mailto:, tel:, https: or under logo_url_prefix")
        css = el.get("style") or ""
        if el.tag == "style":
            css = el.text or ""
        for u in re.findall(r"url\(\s*['\"]?([^)'\"]*)", css, flags=re.I):
            if not allowed_url(u.strip()):
                problems.append(f"url({u.strip()}) in a style is outside logo_url_prefix")
        widths = [el.get("width")] if el.get("width") else []
        widths += [m.group(1) for m in re.finditer(r"(?<![\w-])(?:max-)?width\s*:\s*([^;]+)", css, flags=re.I)]
        for w in widths:
            m = re.fullmatch(r"\s*([\d.]+)\s*(px)?\s*", w)
            if m and float(m.group(1)) > MAX_WIDTH:
                problems.append(f"width {w.strip()} is above {MAX_WIDTH} px")

    ground_rgb = _rgb("#" + ground)
    for el in root.xpath("//body//*"):
        if not isinstance(el.tag, str) or el.tag in ("style", "script"):
            continue
        own = (el.text or "").strip() or any((c.tail or "").strip() for c in el)
        # the color the text shows: the nearest declared one, on the element or above it
        color = next((c for c in (_declarations(a.get("style")).get("color") for a in [el, *el.iterancestors()]) if c), None)
        if not (own and color):
            continue
        fg = _rgb(color)
        bg_decl = next((b for b in (_background(a) for a in [el, *el.iterancestors()]) if b), None)
        bg = _rgb(bg_decl) if bg_decl else ground_rgb
        where = f"<{el.tag}> {(el.text or '').strip()[:20]!r}"
        if fg is None or bg is None:
            problems.append(f"{where}: color {color if fg is None else bg_decl!r} cannot be read as a color")
            continue
        ratio = contrast(fg, bg)
        if ratio < MIN_CONTRAST:
            ground_note = "" if bg_decl else " (no background declared, so roles.ground)"
            problems.append(f"{where}: contrast {ratio:.1f}:1 of {color} is below {MIN_CONTRAST}:1{ground_note}")

    if not text.strip():
        problems.append("the text twin is empty")
    else:
        shown = " ".join(root.text_content().split())
        twin = " ".join(text.split())
        for key, value in person.items():
            v = " ".join(value.split())
            if v and v in shown and v not in twin:
                problems.append(f"the text twin lacks {key} ({v!r}), which the HTML shows")
    return problems


def build(pkg, person_path, out_dir):
    """Write signature.html and signature.txt into out_dir; returns their paths."""
    html_path, text_path, prefix = _section(pkg)
    person = _person(person_path)
    values = {**person, **_colors(pkg)}
    try:
        html = _fill(html_path.read_text(encoding="utf-8"), values, True, "the HTML template")
        text = _fill(text_path.read_text(encoding="utf-8"), values, False, "the text template")
    except UnicodeDecodeError as e:
        raise SignatureError(f"a signature template is not UTF-8 text (byte {e.start})") from None
    problems = check_html(html, text, person, pkg.color("ground"), prefix)
    if problems:
        raise SignatureError("\n".join(problems))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / "signature.html", out / "signature.txt"]
    paths[0].write_text(html, encoding="utf-8")
    paths[1].write_text(text, encoding="utf-8")
    return paths
