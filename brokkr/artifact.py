"""The artifact generators: a deck as one self-contained HTML page, and the package's design system as another.

    python3 -m brokkr deck artifact [--package DIR] DECK.yaml OUT.html
    python3 -m brokkr design-system [--package DIR] OUT.html

The deck page is for drafting in a claude.ai artifact: one 16:9 section per slide, arrow keys,
a slide counter, speaker notes behind the `n` key. It is generated from `deck.yaml` and never
edited on its own; its first line says so. The design-system page shows what the package holds:
colors, type scale, layouts, kit compositions, the diagram palette and the signature.

Both pages are one file and load nothing: pictures are data URLs, and so are the fonts of the
package's font folders (paths.fonts, subfolders included, as the builder reads them) when its
manifest opts in with `artifact: {embed_fonts: true}`, which only a font licence that lets the files
be passed on allows; otherwise the page names the families in its CSS font stack and embeds no
font. Colors and fonts come from the package's tokens as CSS custom properties on `:root`; the
package may add a CSS file (`paths.css`), which follows them and so wins. A kit composition is drawn in the pptx, not in
HTML, so the page shows its library render with the filled texts beside it, and a slide's chart
data as a table beside that; a slide's picture shows as a data URL of the file the build checks.
"""
import base64
import html as htmllib
import json
import math
import re
import struct
import zipfile
from pathlib import Path

from . import code as codelib
from . import deck, palette, signature
from .package import MANIFEST, PackageError, hex_color, under

PAGE_PT = 960  # the width of the stage in points: 13.333 in, the width of the slide
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
        ".webp": "image/webp", ".svg": "image/svg+xml"}
FONT_MIME = {".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2"}
FONT_FORMAT = {".ttf": "truetype", ".otf": "opentype", ".woff": "woff", ".woff2": "woff2"}
WEIGHTS = (("extralight", 200), ("ultralight", 200), ("semibold", 600), ("demibold", 600), ("extrabold", 800),
           ("ultrabold", 800), ("thin", 100), ("light", 300), ("medium", 500), ("bold", 700), ("black", 900),
           ("heavy", 900), ("regular", 400), ("normal", 400), ("book", 400))
DEFAULT_CLRMAP = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# What a package's CSS may not hold: a load (@import, a url() but a data URL or an anchor, image-set()
# and src(), which take a plain string), markup, and any backslash, since an escape such as u\72l(
# spells url( past this check.
CSS_LOAD = re.compile(r"@import|url\(\s*(?![\"']?(?:data:|#))|image-set\(|\bsrc\(|</|<!--|\\", re.I)
DEFAULT_BODY = {1: 20.0, 2: 18.0, 3: 16.0}
DEFAULT_TITLE = 36.0


def esc(text):
    return htmllib.escape(str(text), quote=True)


def slug(text):
    """A lower-case id fragment: "Title Only" is "title-only", "basics#1" is "basics-1"."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "x"


def _css_str(text):
    """A CSS string literal, safe inside a style element."""
    out = "".join("\\%x " % ord(c) if c in '"\\<>&' or ord(c) < 32 else c for c in str(text))
    return f'"{out}"'


def _num(value):
    return f"{value:g}"


def _data_url(mime, data):
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def _luminance(hexv):
    return deck._luminance(tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5)))


# --- tokens: colors, scale, fonts ----------------------------------------------

def _hex(value, where):
    return hex_color(value, where)


def theme_colors(pkg):
    """{slot: '#RRGGBB'} of the master's theme, in the tokens' order."""
    return {k: _hex(v, f"theme.colors.{k}") for k, v in pkg.tokens["theme"]["colors"].items()}


def brand_colors(pkg):
    """{name: '#RRGGBB'} of the tokens' brand colors, in the tokens' order."""
    colors = (pkg.tokens.get("brand") or {}).get("colors") or {}
    return {name: _hex(entry.get("hex") if isinstance(entry, dict) else entry, f"brand.colors.{name}.hex")
            for name, entry in colors.items()}


def _master_xml(pkg):
    """The master's slide master XML, or "" when the master cannot be read."""
    try:
        with zipfile.ZipFile(pkg.path("master")) as z:
            return z.read("ppt/slideMasters/slideMaster1.xml").decode("utf-8")
    except (OSError, KeyError, zipfile.BadZipFile, UnicodeDecodeError):
        return ""


def color_map(pkg):
    """The master's clrMap (bg1 to the theme slot it takes), else the usual light one."""
    tag = re.search(r"<p:clrMap\b[^>]*>", _master_xml(pkg))
    return {**DEFAULT_CLRMAP, **(dict(re.findall(r'(\w+)="(\w+)"', tag.group(0))) if tag else {})}


def title_color(pkg):
    """The scheme color name of the master's title style (tx1, tx2 ...), tx1 when it names none."""
    style = re.search(r"<p:titleStyle>.*?</p:titleStyle>", _master_xml(pkg), re.S)
    named = re.search(r'<a:schemeClr val="(\w+)"', style.group(0)) if style else None
    return named.group(1) if named else "tx1"


def scheme_color(pkg, name):
    """The hex of a scheme color name of the master (bg1, tx1, accent1 ...), through its clrMap."""
    theme = theme_colors(pkg)
    slot = color_map(pkg).get(name, name)
    if slot not in theme:
        raise PackageError(f"{MANIFEST}: the master's scheme color {name!r} is no color of the tokens' theme")
    return theme[slot]


def _pt(value, where):
    """A size from the tokens, a number above 0, refused by key when it is anything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise PackageError(f"{MANIFEST}: paths.tokens: {where} is a number above 0, not {value!r}")
    return float(value)


def _body_rows(body, where):
    if not isinstance(body, dict):
        raise PackageError(f"{MANIFEST}: paths.tokens: {where} maps a level (1, 2, 3 ...) to a size in points")
    for k in body:
        if not (isinstance(k, str) and k.isdigit() and int(k) >= 1):
            raise PackageError(f"{MANIFEST}: paths.tokens: {where}.{k} names no level; a level is a whole number from 1")
    return [(f"Body {int(k)}", _pt(v, f"{where}.{k}")) for k, v in sorted(body.items(), key=lambda kv: int(kv[0]))]


def type_scale(pkg):
    """[(label, pt)] from the tokens' type scale, else their styles; the display number from sizes."""
    tokens = pkg.tokens
    scale = (tokens.get("type_scale") or {}).get("slide")
    rows = []
    if isinstance(scale, dict) and isinstance(scale.get("body"), dict):
        rows.append(("Title", _pt(scale.get("title", DEFAULT_TITLE), "type_scale.slide.title")))
        rows += _body_rows(scale["body"], "type_scale.slide.body")
        if "caption" in scale:
            rows.append(("Caption", _pt(scale["caption"], "type_scale.slide.caption")))
    else:
        styles = tokens.get("styles") or {}
        if "title" in styles:
            rows.append(("Title", _pt(styles["title"], "styles.title")))
        rows += _body_rows(styles.get("body") or {}, "styles.body")
    rows.append(("Display number", float(pkg.get("sizes.display_number_pt"))))
    return rows


def slide_size(pkg):
    """(cx, cy) of the slide in EMU from the tokens, else 16:9 at 13.333 in."""
    slide = pkg.tokens.get("slide") or {}
    if not isinstance(slide, dict):
        raise PackageError(f"{MANIFEST}: paths.tokens: slide is a mapping of cx and cy, not {slide!r}")
    return tuple(_pt(slide.get(k, v), f"slide.{k}") for k, v in (("cx", 12192000), ("cy", 6858000)))


def _sizes(pkg):
    """(title pt, {level: body pt}, caption pt) for the slide."""
    rows = dict(type_scale(pkg))
    body = {int(label.split()[1]): pt for label, pt in rows.items() if label.startswith("Body ")}
    body = {**DEFAULT_BODY, **body} if not body else body
    last = body[max(body)]
    return rows.get("Title", DEFAULT_TITLE), {n: body.get(n, last) for n in range(1, 10)}, rows.get("Caption", body[min(body)] - 4)


def _stack(name, mono=False):
    generic = "ui-monospace, monospace" if mono or (name and "mono" in name.lower()) else "system-ui, sans-serif"
    return f"{_css_str(name)}, {generic}" if name else generic


def _font_meta(path, data):
    """(family, weight, italic) of a font file: its name table when it has one, else its file name."""
    family = sub = None
    if path.suffix.lower() in (".ttf", ".otf") and data[:4] != b"ttcf":
        try:
            count = struct.unpack(">H", data[4:6])[0]
            table = next(struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])[2] for i in range(count)
                         if data[12 + 16 * i:16 + 16 * i] == b"name")
            n, string_at = struct.unpack(">HH", data[table + 2:table + 6])
            names = {}
            for j in range(n):
                plat, _, _, nid, length, off = struct.unpack(">HHHHHH", data[table + 6 + 12 * j:table + 18 + 12 * j])
                if nid in (1, 2, 16, 17) and (plat == 3 or nid not in names):
                    raw = data[table + string_at + off:table + string_at + off + length]
                    names[nid] = raw.decode("utf-16-be" if plat in (0, 3) else "latin-1")
            family, sub = names.get(16) or names.get(1), names.get(17) or names.get(2)
        except (StopIteration, struct.error, UnicodeDecodeError):
            family = sub = None
    if not family:
        family, _, sub = path.stem.partition("-")
    key = re.sub(r"[\s_-]", "", (sub or "").lower())
    weight = next((w for word, w in WEIGHTS if word in key), 400)
    return family, weight, "italic" in key or "oblique" in key


def font_faces(pkg):
    """The @font-face rules of the package's font folders, the files as data URLs; none unless the
    manifest opts in with artifact.embed_fonts."""
    if pkg.get("artifact.embed_fonts", False) is not True:
        return ""
    rules = []
    for folder in pkg.fonts():
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in FONT_MIME):
            data = path.read_bytes()
            family, weight, italic = _font_meta(path, data)
            ext = path.suffix.lower()
            rules.append(f"@font-face {{ font-family: {_css_str(family)}; font-weight: {weight}; "
                         f"font-style: {'italic' if italic else 'normal'}; "
                         f"src: url({_data_url(FONT_MIME[ext], data)}) format({_css_str(FONT_FORMAT[ext])}); }}")
    return "\n".join(rules)


def package_css(pkg):
    """The package's own CSS (paths.css), refused when it loads anything or leaves its style element."""
    if pkg.get("paths.css", None) is None:
        return ""
    path = pkg.path("css")
    if not path.is_file():
        raise PackageError(f"{MANIFEST}: paths.css not found at {path}")
    try:
        css = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise PackageError(f"{MANIFEST}: paths.css: {path} is not UTF-8 text (byte {e.start})") from None
    bad = CSS_LOAD.search(css)
    if bad:
        raise PackageError(f"{MANIFEST}: paths.css: {path} holds {bad.group(0).strip()!r}; the page loads "
                           f"nothing, so no @import, image-set() or url() but a data URL, no markup and no backslash escape")
    return css


def variables(pkg):
    """The :root block: the package's colors, roles, fonts and sizes as CSS custom properties."""
    tokens = pkg.tokens
    bg, fg = scheme_color(pkg, "bg1"), scheme_color(pkg, "tx1")
    dark = _luminance(bg) < deck.DARK
    pt_width = slide_size(pkg)[0] / deck.EMU_PER_PT
    title, body, caption = _sizes(pkg)
    fonts = (tokens.get("theme") or {}).get("fonts") or {}
    rows = [("--bg", bg), ("--fg", fg), ("--title", scheme_color(pkg, title_color(pkg))),
            ("--muted", f"color-mix(in srgb, var(--fg) {_num(pkg.get('sizes.strip_muted_pct'))}%, var(--bg))"),
            ("--page", "color-mix(in srgb, var(--bg) 78%, #000)"),
            ("--number", scheme_color(pkg, pkg.get("roles.number_on_dark" if dark else "roles.number_on_light")))]
    rows += [(f"--{key.replace('_', '-')}", "#" + pkg.color(key)) for key in ("ink", "accent", "accent_soft", "ground", "on_ground")]
    rows += [(f"--c-{slug(n)}", v) for n, v in brand_colors(pkg).items()]
    rows += [(f"--theme-{slug(n)}", v) for n, v in theme_colors(pkg).items()]
    rows += [("--code-ground", "#" + pkg.color(pkg.get("code.ground"))), ("--code-text", "#" + pkg.color(pkg.get("code.text"))),
             ("--code-key", "#" + pkg.color(pkg.get("code.key"))),
             ("--font-body", _stack(fonts.get("minor"))), ("--font-title", _stack(fonts.get("major"))),
             ("--font-code", _stack(pkg.get("code.font"), mono=True)),
             ("--pt", f"{100 / pt_width:.5f}cqw"),
             ("--size-title", f"{_num(title)}"), ("--size-caption", f"{_num(caption)}"),
             ("--size-display", _num(pkg.get("sizes.display_number_pt")))]
    return ":root {\n" + "\n".join(f"  {k}: {v};" for k, v in rows) + "\n}", dark


def base_css(pkg):
    """Fonts, variables and the package's css, in the order the cascade needs."""
    root, dark = variables(pkg)
    return "\n".join(part for part in (font_faces(pkg), root) if part), package_css(pkg), dark


# --- library renders and pictograms --------------------------------------------

def _renders_dir(pkg):
    index = pkg.file("library_index")
    try:
        data = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return under(index.parent, data.get("renders_dir") or "") if isinstance(data, dict) else index.parent


def render_uri(pkg, ref):
    """The library render of kit#slide as a data URL, None when the index names none; a render the
    index names and the folder lacks is refused by name."""
    rel = pkg.library[ref].get("render")
    if not rel:
        return None
    path = under(_renders_dir(pkg), rel)
    if not path.is_file():
        raise PackageError(f"{MANIFEST}: paths.library_index: the render of {ref} is {path}, which is not there")
    return _data_url(MIME.get(path.suffix.lower(), "image/png"), path.read_bytes())


def _icon_uri(name, dark):
    variants = deck._pictogram(name)
    path = variants.get("dark" if dark else "light") or next(iter(variants.values()))
    return _data_url("image/svg+xml", Path(path).read_bytes())


# --- the deck page --------------------------------------------------------------

def _code_html(el, pkg):
    if el["lang"] == codelib.ANSI:
        text = "#" + pkg.color(pkg.get("code.text"))
        lines = [[(ANSI_ESCAPE.sub("", line), text[1:])] for line in el["text"].split("\n")]
    else:
        lines = deck._code_lines(el)
    body = "\n".join("".join(f'<span style="color:#{c}">{esc(t)}</span>' for t, c in line) for line in lines)
    lang = f' data-lang="{esc(el["lang"])}"' if el["lang"] else ""
    return f'<pre class="code"{lang}><code>{body}</code></pre>'


def _element_html(el, pkg, dark):
    if el["code"]:
        return _code_html(el, pkg)
    icon = f'<img class="icon" src="{_icon_uri(el["icon"], dark)}" alt="">' if el["icon"] else ""
    classes = "el display" if el["emphasis"] == "number" else "el"
    parts = [f'<p class="{classes}" data-level="{el["level"]}">{icon}{esc(el["text"])}</p>']
    parts += [f'<p class="detail" data-level="{el["level"]}">{esc(d)}</p>' for d in el["detail"]]
    return "\n".join(parts)


def _value(v):
    """A chart value as written, without the exponent :g gives a large number."""
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def _chart_html(chart):
    """A slide's chart data as a table: the categories down, the series across."""
    head = "".join(f'<th scope="col">{esc(ser["name"])}</th>' for ser in chart["series"])
    rows = "\n".join(f'<tr><th scope="row">{esc(cat)}</th>'
                     + "".join(f"<td>{_value(ser['values'][i])}</td>" for ser in chart["series"]) + "</tr>"
                     for i, cat in enumerate(chart["categories"]))
    return (f'<table class="chart"><caption>{esc(chart["name"] or "Chart data")}</caption>\n'
            f"<tr><th></th>{head}</tr>\n{rows}\n</table>")


def _picture_html(s):
    """The slide's picture, the file deck._picture_file checked, as a data URL."""
    path = s["picture"]["file"]
    return (f'<figure class="picture"><img src="{_data_url(MIME[path.suffix.lower()], path.read_bytes())}" '
            f'alt="{esc(path.name)}"></figure>')


def _kit_html(s, pkg, dark):
    ref = s["library"]
    uri = render_uri(pkg, ref)
    picture = (f'<figure class="render"><img src="{uri}" alt="{esc(ref)}"></figure>' if uri else
               f'<figure class="render"><p class="no-render">No render in the library index for {esc(ref)}.</p></figure>')
    items = "\n".join(f"<li>{_element_html(el, pkg, dark)}</li>" for el in s["elements"])
    chart = f"\n{_chart_html(s['chart'])}" if s["chart"] else ""
    return f'<div class="kit">{picture}\n<div class="side"><ol class="fields">\n{items}\n</ol>{chart}</div></div>'


def _slide_html(n, total, s, d, pkg, dark, chapters):
    parts = [f'<section class="slide t-{slug(s["type"])}{" chapter" if s["layout"] in chapters else ""}" '
             f'id="s{n}" data-n="{n}">']
    if s["claim"]:
        parts.append(f"<h1>{esc(s['claim'])}</h1>")
    if s["library"]:
        main = _kit_html(s, pkg, dark)
    else:
        slots = sorted({el["slot"] for el in s["elements"]})
        if len(slots) > 1:
            cols = "\n".join('<div class="slot">\n' + "\n".join(
                _element_html(el, pkg, dark) for el in s["elements"] if el["slot"] == k) + "\n</div>" for k in slots)
            main = f'<div class="cols" style="--n:{len(slots)}">\n{cols}\n</div>'
        else:
            main = ('<div class="body">\n' + "\n".join(_element_html(el, pkg, dark) for el in s["elements"])
                    + "\n</div>")
        if s["chart"]:  # the build refuses a chart outside a kit composition; the page still shows its data
            main = f'<div class="with-media">{main}\n{_chart_html(s["chart"])}</div>'
    if s["picture"]:
        main = f'<div class="with-media">{main}\n{_picture_html(s)}</div>'
    parts.append(main)
    if s["source"]:
        parts.append(f'<p class="source">{esc(s["source"])}</p>')
    parts.append(f'<footer><span>{esc(d["footer"])}</span><span>{n}</span></footer>')
    if s["notes"]:
        parts.append(f'<aside class="notes" aria-label="Speaker notes">{esc(s["notes"])}</aside>')
    parts.append("</section>")
    return "\n".join(parts)


def _level_css(pkg):
    title, body, caption = _sizes(pkg)
    rules = []
    for n in range(1, 10):
        indent = f"{(n - 1) * 1.6:g}em"
        rules.append(f'.el[data-level="{n}"] {{ font-size: calc(var(--pt) * {_num(body[n])}); margin-left: {indent}; }}')
        rules.append(f'.detail[data-level="{n}"] {{ margin-left: {indent}; }}')
    return "\n".join(rules)


DECK_CSS = """
* { box-sizing: border-box; }
html, body { margin: 0; height: 100%; background: var(--page); color: var(--fg); font-family: var(--font-body); }
body { display: flex; flex-direction: column; align-items: center; justify-content: center; }
.stage { width: min(100vw, calc((100vh - 2.6rem) * 16 / 9)); aspect-ratio: 16 / 9; position: relative;
  container-type: size; overflow: hidden; }
.slide { position: absolute; inset: 0; background: var(--bg); color: var(--fg); display: flex; flex-direction: column;
  padding: 6cqw 6cqw 7cqw; gap: 1.6cqw; }
.slide[hidden] { display: none; }
.slide.chapter { background: var(--ground); color: var(--on-ground); justify-content: center; }
h1 { margin: 0 0 1cqw; font-family: var(--font-title); font-weight: 700; color: var(--title);
  font-size: calc(var(--pt) * var(--size-title)); line-height: 1.2; }
h1::after { content: ""; display: block; width: 5cqw; height: 0.35cqw; margin-top: 1.2cqw; background: var(--accent); }
.chapter h1, .t-title h1 { font-size: calc(var(--pt) * var(--size-title) * 1.5); }
.chapter h1 { color: var(--on-ground); }
.body, .slot { display: flex; flex-direction: column; gap: 1cqw; }
.cols { display: grid; grid-template-columns: repeat(var(--n), 1fr); gap: 3cqw; }
.el, .detail { margin: 0; line-height: 1.35; }
.detail { color: var(--muted); font-size: calc(var(--pt) * var(--size-caption)); }
.el.display { font-size: calc(var(--pt) * var(--size-display)); font-weight: 700; color: var(--number); line-height: 1.1; }
.icon { height: 1.1em; width: 1.1em; vertical-align: -0.15em; margin-right: 0.5em; }
.t-agenda .body { counter-reset: item; }
.t-agenda .el::before { counter-increment: item; content: counter(item) "  "; color: var(--accent); font-weight: 700; }
.t-quote .el:first-child { font-style: italic; font-size: calc(var(--pt) * var(--size-title)); }
pre.code { margin: 0.6cqw 0; padding: 1.4cqw 1.8cqw; background: var(--code-ground); color: var(--code-text);
  font-family: var(--font-code); font-size: calc(var(--pt) * var(--size-caption)); line-height: 1.25; overflow: hidden; }
pre.code code { font: inherit; }
.kit { display: grid; grid-template-columns: 3fr 2fr; gap: 3cqw; align-items: start; }
.render { margin: 0; }
.render img { width: 100%; display: block; border: 1px solid var(--muted); }
.no-render { color: var(--muted); font-size: calc(var(--pt) * var(--size-caption)); }
.fields { margin: 0; padding-left: 1.6em; display: flex; flex-direction: column; gap: 1cqw; }
.fields li::marker { color: var(--accent); font-weight: 700; }
.side { display: flex; flex-direction: column; gap: 2cqw; }
.with-media { display: grid; grid-template-columns: 1fr 1fr; gap: 3cqw; align-items: start; min-height: 0; flex: 1; }
.picture { margin: 0; min-height: 0; }
.picture img { display: block; max-width: 100%; max-height: 52cqh; object-fit: contain; }
table.chart { border-collapse: collapse; font-size: calc(var(--pt) * var(--size-caption)); }
table.chart caption { text-align: left; color: var(--muted); padding-bottom: 0.4cqw; }
table.chart th, table.chart td { padding: 0.3cqw 1cqw; border-bottom: 1px solid var(--muted); text-align: right; }
table.chart th[scope="row"] { text-align: left; }
.source { position: absolute; left: 6cqw; right: 6cqw; bottom: 4cqw; margin: 0; color: var(--muted);
  font-size: calc(var(--pt) * var(--size-caption) * 0.85); }
footer { position: absolute; left: 6cqw; right: 6cqw; bottom: 1.6cqw; display: flex; justify-content: space-between;
  color: var(--muted); font-size: calc(var(--pt) * var(--size-caption) * 0.8); }
.notes { display: none; position: absolute; left: 0; right: 0; bottom: 0; padding: 1.6cqw 6cqw 3cqw;
  background: var(--code-ground); color: var(--code-text); border-top: 0.3cqw solid var(--accent);
  font-size: calc(var(--pt) * var(--size-caption)); line-height: 1.4; }
.show-notes .notes { display: block; }
nav { height: 2.6rem; display: flex; align-items: center; gap: 1rem; color: var(--fg); font-family: var(--font-code); font-size: 0.9rem; }
nav button { background: none; border: 1px solid var(--muted); color: var(--fg); font: inherit; padding: 0.1rem 0.7rem; cursor: pointer; }
nav small { color: var(--muted); }
"""

DECK_JS = """(function () {
  var slides = [].slice.call(document.querySelectorAll(".slide")), at = 0, count = document.getElementById("count");
  function show(n) {
    at = Math.max(0, Math.min(slides.length - 1, n));
    slides.forEach(function (s, i) { s.hidden = i !== at; });
    count.textContent = (at + 1) + " / " + slides.length;
    try { history.replaceState(null, "", "#" + (at + 1)); } catch (e) {}
  }
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var k = e.key;
    if (k === "ArrowRight" || k === "ArrowDown" || k === "PageDown" || k === " ") show(at + 1);
    else if (k === "ArrowLeft" || k === "ArrowUp" || k === "PageUp") show(at - 1);
    else if (k === "Home") show(0);
    else if (k === "End") show(slides.length - 1);
    else if (k === "n") document.body.classList.toggle("show-notes");
    else return;
    e.preventDefault();
  });
  document.getElementById("prev").onclick = function () { show(at - 1); };
  document.getElementById("next").onclick = function () { show(at + 1); };
  show(parseInt(location.hash.slice(1), 10) - 1 || 0);
})();"""


def deck_page(pkg, deck_path):
    """The deck source at `deck_path` as one HTML page on the package's tokens."""
    deck.use(pkg)
    source = Path(deck_path)
    d = deck.validate(deck.read_source(source))
    for n, s in enumerate(d["slides"], 1):
        if s["picture"]:
            s["picture"]["file"] = deck._picture_file(source.parent, s["picture"], f"slide {n}")
    head, css, dark = base_css(pkg)
    types = pkg.get("layouts.types")
    chapters = set(pkg.get("layouts.chapter", None) or ([types["chapter"]["name"]] if "chapter" in types else []))
    total = len(d["slides"])
    slides = "\n".join(_slide_html(n, total, s, d, pkg, dark, chapters) for n, s in enumerate(d["slides"], 1))
    return (f"<!-- Generated by brokkr from {esc(source.name)}. Do not edit this file: change {esc(source.name)} "
            f"and run `python3 -m brokkr deck artifact` again. -->\n"
            f'<!doctype html>\n<html lang="{esc(d["language"])}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{esc(d["title"])}</title>\n'
            f"<style>\n{head}\n{DECK_CSS}\n{_level_css(pkg)}\n{css}\n</style>\n</head>\n<body>\n"
            f'<div class="stage">\n{slides}\n</div>\n'
            f'<nav><button id="prev" aria-label="Previous slide">&lsaquo;</button><span id="count">1 / {total}</span>'
            f'<button id="next" aria-label="Next slide">&rsaquo;</button><small>arrow keys move, n shows the notes</small></nav>\n'
            f"<script>\n{DECK_JS}\n</script>\n</body>\n</html>\n")


def write_deck(pkg, deck_path, out):
    """Write the deck page to `out`; returns the path."""
    return _write(deck_page(pkg, deck_path), out)


def _write(page, out):
    """Write the page to `out`; a path that cannot take a file is refused in one line."""
    out = Path(out)
    if out.is_dir():
        raise PackageError(f"{out} is a folder; give the path of the HTML file to write")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
    except OSError as e:
        raise PackageError(f"cannot write {out}: {e.strerror or e}") from None
    return out


# --- the design-system page -----------------------------------------------------

SYSTEM_CSS = """
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg); font-family: var(--font-body); line-height: 1.5; }
main { max-width: 68rem; margin: 0 auto; padding: 2rem 1.5rem 4rem; }
h1, h2, h3 { font-family: var(--font-title); color: var(--ink); line-height: 1.2; }
h2 { margin-top: 3rem; padding-bottom: 0.3rem; border-bottom: 2px solid var(--accent); }
nav.toc { display: flex; gap: 1.2rem; flex-wrap: wrap; margin: 1rem 0; }
nav.toc a { color: var(--accent); }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 0.35rem 0.6rem; border-bottom: 1px solid var(--muted); text-align: left; vertical-align: top; }
.swatch { display: inline-block; width: 3.2rem; height: 1.6rem; border: 1px solid var(--muted); vertical-align: middle; }
.hex, code, pre { font-family: var(--font-code); }
.muted, .meta { color: var(--muted); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(18rem, 1fr)); gap: 1.2rem; }
figure { margin: 0; }
figure img, .layout img { width: 100%; display: block; border: 1px solid var(--muted); }
figcaption { font-size: 0.85rem; margin-top: 0.3rem; }
.no-render { display: grid; place-items: center; aspect-ratio: 16 / 9; border: 1px dashed var(--muted); color: var(--muted); }
.layout { border: 1px solid var(--muted); padding: 0.8rem; margin: 1rem 0; }
.layout .row { display: grid; grid-template-columns: minmax(14rem, 1fr) 2fr; gap: 1rem; }
.wire { width: 100%; background: var(--bg); border: 1px solid var(--muted); }
.wire rect { fill: none; stroke: var(--accent); stroke-width: 18000; }
.wire rect.ftr, .wire rect.sldNum, .wire rect.dt { stroke: var(--muted); stroke-dasharray: 60000; }
.accents { display: flex; gap: 0.6rem; flex-wrap: wrap; }
.accents figure { text-align: center; font-size: 0.85rem; }
.accents .swatch { width: 4.5rem; height: 3rem; }
pre.sig { background: var(--code-ground); color: var(--code-text); padding: 1rem; overflow: auto; }
"""


def _hex_cell(value):
    return f'<td class="hex">{esc(value)}</td>'


def _swatch(hexv):
    return f'<span class="swatch" style="background:{esc(hexv)}"></span>'


def _roles_of(pkg, name):
    roles = pkg.get("roles")
    return [k for k, v in roles.items() if v == name]


def _colors_html(pkg):
    uses = {}
    for key, entry in (pkg.tokens.get("roles") or {}).items():
        if isinstance(entry, dict) and isinstance(entry.get("use"), str):
            uses.setdefault(entry.get("palette"), []).append((key, entry["use"]))
    rows = []
    for name, hexv in brand_colors(pkg).items():
        notes = "".join(f"<br><span class=\"muted\">{esc(k)}: {esc(u)}</span>" for k, u in uses.get(name, []))
        rows.append(f'<tr id="color-{slug(name)}"><td>{_swatch(hexv)}</td><td class="name">{esc(name)}</td>'
                    f'{_hex_cell(hexv)}<td>{esc(", ".join(_roles_of(pkg, name)))}{notes}</td></tr>')
    theme = []
    clr = color_map(pkg)
    for slot, hexv in theme_colors(pkg).items():
        used = ", ".join(k for k, v in clr.items() if v == slot and k != slot)
        theme.append(f'<tr id="theme-{slug(slot)}"><td>{_swatch(hexv)}</td><td class="name">{esc(slot)}</td>'
                     f'{_hex_cell(hexv)}<td>{esc(used)}</td></tr>')
    return ('<section id="colors"><h2>Colors</h2>\n<h3>Brand colors</h3>\n<table>\n<tr><th></th><th>Name</th><th>Hex</th>'
            '<th>Role</th></tr>\n' + "\n".join(rows) + '\n</table>\n<h3>Theme colors of the master</h3>\n<table>\n'
            '<tr><th></th><th>Slot</th><th>Hex</th><th>Scheme names</th></tr>\n' + "\n".join(theme) + "\n</table></section>")


def _type_html(pkg):
    rows = []
    for label, pt in type_scale(pkg):
        face = "var(--font-title)" if label == "Title" else "var(--font-body)"
        rows.append(f'<tr><td>{esc(label)}</td><td>{_num(pt)} pt</td>'
                    f'<td style="font-family:{face};font-size:{_num(pt)}pt;line-height:1.15">'
                    f'{"340+" if label == "Display number" else "A claim sets the point of a slide"}</td></tr>')
    code = pkg.get("code.font")
    rows.append(f'<tr><td>Code</td><td>{esc(code)}</td><td style="font-family:var(--font-code)">key: value  # {esc(code)}</td></tr>')
    return ('<section id="type"><h2>Type scale</h2>\n<table>\n<tr><th>Level</th><th>Size</th><th>Sample</th></tr>\n'
            + "\n".join(rows) + "\n</table></section>")


def _wireframe(pkg, layout):
    cx, cy = (_value(v) for v in slide_size(pkg))
    rects = []
    for ph in layout.get("placeholders") or []:
        try:
            x, y, w, h = (int(ph[k]) for k in ("x", "y", "cx", "cy"))
        except (KeyError, TypeError, ValueError):
            continue
        kind = esc(re.sub(r"[^A-Za-z0-9]", "", str(ph.get("type", "obj"))))
        rects.append(f'<rect class="{kind}" x="{x}" y="{y}" width="{w}" height="{h}"><title>{kind} {esc(ph.get("idx"))}</title></rect>')
    return (f'<svg class="wire" viewBox="0 0 {cx} {cy}" role="img" aria-label="{esc(layout["name"])} placeholders">'
            + "".join(rects) + "</svg>")


def _comp_title(pkg, ref):
    e = pkg.library[ref]
    return e.get("title") or e.get("name") or ref


def _layouts_html(pkg, sample=None):
    types = pkg.get("layouts.types")
    out = []
    for layout in pkg.tokens["layouts"]:
        name = layout["name"]
        used = [t for t, spec in types.items() if spec["name"] == name]
        comps = [ref for ref, e in pkg.library.items() if e.get("layout") == name]
        shown = [r for r in comps if pkg.library[r].get("render")]
        pics = "".join(f'<figure><img src="{render_uri(pkg, r)}" alt="{esc(_comp_title(pkg, r))}">'
                       f"<figcaption>{esc(_comp_title(pkg, r))}</figcaption></figure>" for r in shown[:min(2, sample or 2)])
        names = "; ".join(f"{esc(_comp_title(pkg, r))} (<code>{esc(r)}</code>)" for r in comps)
        out.append(f'<article class="layout" id="layout-{slug(name)}"><h3>{esc(name)}</h3>\n'
                   f'<p class="meta">Slide types: {esc(", ".join(used)) or "none, name it with layout:"}. '
                   f'Compositions on this layout: {names or "none"}.</p>\n'
                   f'<div class="row">{_wireframe(pkg, layout)}<div class="grid">{pics}</div></div></article>')
    return '<section id="layouts"><h2>Layouts</h2>\n' + "\n".join(out) + "</section>"


def _compositions_html(pkg, sample=None):
    """The compositions by tag; with `sample`, the first that many renders of a tag are drawn, the others named."""
    groups, seen = {}, set()
    for ref, e in pkg.library.items():
        for tag in dict.fromkeys(str(t) for t in e.get("tags") or ["untagged"]):  # an entry once per tag
            groups.setdefault(tag, []).append(ref)
    order = [t for t in groups if t != "untagged"] + (["untagged"] if "untagged" in groups else [])
    out = []
    for tag in order:
        figs, refs, left = [], groups[tag], []
        if sample is not None:
            rendered = [r for r in refs if pkg.library[r].get("render")]
            left = rendered[sample:]
            refs = [r for r in refs if r not in left]
        for ref in refs:
            uri = render_uri(pkg, ref)
            picture = (f'<img src="{uri}" alt="{esc(_comp_title(pkg, ref))}">' if uri else
                       '<p class="no-render">no render in the library index</p>')
            ident = "" if ref in seen else f' id="kit-{slug(ref)}"'
            seen.add(ref)
            figs.append(f'<figure class="comp"{ident}>{picture}<figcaption>{esc(_comp_title(pkg, ref))}<br>'
                        f'<code>{esc(ref)}</code> on {esc(pkg.library[ref].get("layout", ""))}</figcaption></figure>')
        note = (f'\n<p class="meta">{len(groups[tag]) - len(left)} of {len(groups[tag])} compositions shown; not drawn: '
                + ", ".join(f"<code>{esc(r)}</code>" for r in left) + "</p>") if left else ""
        out.append(f'<section class="tag" id="tag-{slug(tag)}"><h3>{esc(tag)}</h3>\n<div class="grid">'
                   + "\n".join(figs) + "</div>" + note + "</section>")
    return '<section id="compositions"><h2>Kit compositions</h2>\n' + "\n".join(out) + "</section>"


def _diagram_html(pkg):
    prof = palette.profile(pkg)
    base = "".join(f'<figure>{_swatch(prof[k])}<figcaption>{k}<br><code>{esc(prof[k])}</code></figcaption></figure>'
                   for k in palette.COLORS)
    roles = {i: [r for r, at in prof["roles"].items() if at == i] for i in range(len(prof["accents"]))}
    accents = "".join(f'<figure>{_swatch(c)}<figcaption>{i}<br><code>{esc(c)}</code><br>{esc(", ".join(roles[i]))}</figcaption></figure>'
                      for i, c in enumerate(prof["accents"]))
    return (f'<section id="diagram"><h2>Diagram palette</h2>\n<p class="meta">{esc(prof["name"])}: {esc(prof["description"])} '
            f'Tint {_num(prof["tint"])}, Excalidraw font {prof["font_family"]}.</p>\n<div class="accents">{base}</div>\n'
            f'<h3>Accents</h3>\n<div class="accents">{accents}</div></section>')


def _template_text(path, key):
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise PackageError(f"{MANIFEST}: signature.{key}: {path} is not UTF-8 text (byte {e.start})") from None


def _signature_html(pkg):
    html_path, text_path, prefix = signature._section(pkg)
    html_src, text_src = _template_text(html_path, "html"), _template_text(text_path, "text")
    fields = sorted(set(re.findall(r"\$\{(\w+)\}", html_src + text_src)))
    colors = [f for f in fields if f.startswith("color_")]
    people = [f for f in fields if not f.startswith("color_")]
    swatches = ""
    for c in colors:
        try:
            swatches += f'<figure>{_swatch("#" + pkg.color(c[6:]))}<figcaption>{esc(c[6:])}</figcaption></figure>'
        except PackageError:
            pass  # a role naming a theme color has no hex, and the signature cannot use it either
    return (f'<section id="signature"><h2>Signature</h2>\n<p class="meta">Fields of the person file: '
            f'{esc(", ".join(people)) or "none"}.' + (f" Images load from {esc(prefix)} only." if prefix else "")
            + f'</p>\n<div class="accents">{swatches}</div>\n<h3>Text template</h3>\n<pre class="sig">{esc(text_src)}</pre></section>')


def design_page(pkg, sample=None):
    """The package's design system as one HTML page. `sample` draws at most that many library renders per tag
    (and per layout), so a large library does not make a page of hundreds of megabytes; the rest are named."""
    if sample is not None and (not isinstance(sample, int) or isinstance(sample, bool) or sample < 1):
        raise PackageError(f"design-system: sample is a number of renders per tag, 1 or more, not {sample!r}")
    head, css, _ = base_css(pkg)
    sections = [("colors", _colors_html(pkg)), ("type", _type_html(pkg)), ("layouts", _layouts_html(pkg, sample)),
                ("compositions", _compositions_html(pkg, sample))]
    if pkg.get("diagram", None) is not None:
        sections.append(("diagram", _diagram_html(pkg)))
    if pkg.get("signature", None) is not None:
        sections.append(("signature", _signature_html(pkg)))
    toc = " ".join(f'<a href="#{i}">{i}</a>' for i, _ in sections)
    return (f"<!-- Generated by brokkr from the tokens and the library of the package {esc(pkg.name)}. Do not edit "
            f"this file: change the package and run `python3 -m brokkr design-system` again. -->\n"
            f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{esc(pkg.name)} design system</title>\n'
            f"<style>\n{head}\n{SYSTEM_CSS}\n{css}\n</style>\n</head>\n<body>\n<main>\n"
            f'<h1>{esc(pkg.name)}</h1>\n<p class="meta">The design system of the package, from its tokens and library.</p>\n'
            f'<nav class="toc">{toc}</nav>\n' + "\n".join(s for _, s in sections) + "\n</main>\n</body>\n</html>\n")


def write_design_system(pkg, out, sample=None):
    """Write the design-system page to `out`; returns the path."""
    return _write(design_page(pkg, sample), out)
