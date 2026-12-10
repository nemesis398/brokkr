"""Code colors and code images for the deck builder, from the package's syntax theme.

The manifest key `code.syntax` is the theme: either a Pygments style name ("monokai")
or a map from Pygments token types to the package's color names (roles or brand colors):

  code:
    syntax:
      Keyword: accent_soft
      Name.Tag: accent_soft
      Literal.String: signal
      Comment: signal

A token takes the entry of its own type, else of the nearest parent type that has one
(Comment.Single falls back to Comment), else the code's text color (code.text).

runs() splits code into colored runs with a Pygments lexer, one list per line. A code
image is rendered by Charm's freeze: the runs are handed to it as 24-bit ANSI text
(`--language ansi`), so freeze draws exactly the colors of the text path and its own
chroma themes are never consulted; terminal output that carries its own ANSI colors
(`lang: ansi`) is handed over as it is. freeze runs in a network namespace of its own
(`unshare -rn`) where the system allows one; it reads one file and writes one, either way.
"""
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

ANSI = "ansi"  # lang for terminal output that carries its own ANSI colors (image only)
SYNTAX = "code.syntax"
FREEZE_HINT = "nix shell nixpkgs#charm-freeze"
FREEZE_TIMEOUT = 60  # seconds
RADIUS = 8  # corner radius of the frozen window, in points


class CodeError(ValueError):
    """A lang, a syntax theme or freeze is not what a code element needs."""


def lexer(lang):
    """The Pygments lexer for `lang`, refused by name when Pygments has none."""
    from pygments.lexers import get_lexer_by_name
    from pygments.util import ClassNotFound
    try:
        return get_lexer_by_name(lang, stripnl=False, stripall=False, ensurenl=False)
    except ClassNotFound:
        raise CodeError(f"lang {lang!r} is not a Pygments lexer name (yaml, python, bash, console ...), "
                        f"or '{ANSI}' for terminal output with its own colors") from None


def _token_type(name):
    from pygments.token import STANDARD_TYPES, Token, string_to_tokentype
    if not isinstance(name, str):
        return None
    ttype = string_to_tokentype(name if name.startswith("Token") else f"Token.{name}")
    return ttype if ttype in STANDARD_TYPES or ttype is Token else None


def syntax(pkg):
    """{Pygments token type: hex} from the package's code.syntax, refused by name when it is
    missing or malformed."""
    value = pkg.get(SYNTAX, None)
    if value is None:
        raise CodeError(f"the package gives no {SYNTAX}; a code element with lang needs its syntax theme, "
                        f"a Pygments style name or a map from token types to the package's colors")
    if isinstance(value, str):
        from pygments.styles import get_all_styles, get_style_by_name
        from pygments.util import ClassNotFound
        try:
            style = get_style_by_name(value)
        except ClassNotFound:
            raise CodeError(f"{SYNTAX} names no Pygments style {value!r}; one of "
                            f"{', '.join(sorted(get_all_styles()))}") from None
        return {ttype: s["color"].upper() for ttype, s in style if s["color"]}
    if isinstance(value, dict) and value:
        from .package import PackageError
        out = {}
        for name, color in value.items():
            ttype = _token_type(name)
            if ttype is None:
                raise CodeError(f"{SYNTAX}: {name!r} is no Pygments token type (Keyword, Name.Tag, "
                                f"Literal.String, Comment ...)")
            if not isinstance(color, str):
                raise CodeError(f"{SYNTAX}.{name}: {color!r} is not a color name (a role or a brand color)")
            try:
                out[ttype] = pkg.color(color)
            except PackageError as e:
                raise CodeError(f"{SYNTAX}.{name}: {e}") from None
        return out
    raise CodeError(f"{SYNTAX} is a Pygments style name or a map from Pygments token types to the "
                    f"package's color names, not {value!r}")


def colors(pkg):
    """Every hex the package's syntax theme may set; empty when it has none or a bad one."""
    try:
        return set(syntax(pkg).values())
    except CodeError:
        return set()


def runs(text, lang, pkg):
    """[[(text, hex)]] per line of `text`, each token colored from the syntax theme and
    neighbors of one color merged; the runs of a line join to the line."""
    from pygments.token import Token
    theme = syntax(pkg)
    default = theme.get(Token) or pkg.color(pkg.get("code.text"))
    lines = [[]]
    for ttype, value in lexer(lang).get_tokens(text):
        while ttype not in theme and ttype.parent is not None:
            ttype = ttype.parent
        color = theme.get(ttype, default)
        for i, part in enumerate(value.split("\n")):
            if i:
                lines.append([])
            if not part:
                continue
            line = lines[-1]
            if line and line[-1][1] == color:
                line[-1] = (line[-1][0] + part, color)
            else:
                line.append((part, color))
    return lines[:text.count("\n") + 1]


def to_ansi(lines):
    """The colored lines as text with 24-bit ANSI colors, as freeze reads terminal output."""
    def run(text, hexv):
        r, g, b = (int(hexv[i:i + 2], 16) for i in (0, 2, 4))
        return f"\x1b[38;2;{r};{g};{b}m{text}"
    return "\n".join("".join(run(t, c) for t, c in line) + "\x1b[0m" for line in lines)


@lru_cache(maxsize=None)
def _no_network():
    """["unshare", "-rn"] when this system lets a user open a network namespace, else []."""
    unshare = shutil.which("unshare")
    if unshare and subprocess.run([unshare, "-rn", "true"], capture_output=True).returncode == 0:
        return [unshare, "-rn"]
    return []


def freeze_svg(ansi, pkg, size_pt, padding_pt):
    """The ANSI text as freeze's SVG of a window in the package's code ground and font at
    `size_pt`: (svg bytes, width pt, height pt), one SVG unit to the point."""
    exe = shutil.which("freeze")
    if not exe:
        raise CodeError(f"a code element with image: true needs Charm's freeze on PATH ({FREEZE_HINT})")
    font = pkg.get("code.font")
    ground, text = (pkg.color(pkg.get(f"code.{k}")) for k in ("ground", "text"))
    with tempfile.TemporaryDirectory(prefix="brokkr-freeze-") as tmp:
        src, out = Path(tmp) / "code.ansi", Path(tmp) / "code.svg"
        src.write_text(ansi, encoding="utf-8")
        cmd = _no_network() + [
            exe, str(src), "--config", "base", "--language", "ansi", "--output", str(out),
            "--font.family", font, "--font.size", f"{size_pt:g}", "--line-height", "1.2",
            "--background", f"#{ground}", "--window", "--padding", f"{padding_pt:.2f}", "--margin", "0",
            "--border.radius", str(RADIUS)]
        # stdin closed: freeze reads a piped stdin in place of the file and would wait on ours
        try:
            r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=tmp,
                               env={"PATH": "/nonexistent", "HOME": tmp, "TERM": "dumb"}, timeout=FREEZE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise CodeError(f"freeze did not finish within {FREEZE_TIMEOUT} s") from None
        if r.returncode:
            raise CodeError(f"freeze failed ({r.returncode}): {(r.stderr or r.stdout).strip()[:300]}")
        if not out.is_file():
            raise CodeError("freeze finished but wrote no SVG")
        svg = out.read_text(encoding="utf-8")
    # text without a color of its own (terminal output between its escapes) in the code's text color
    svg = re.sub(r"<g\b[^>]*\bfont-family=[^>]*>",
                 lambda m: re.sub(r'\bfill="[^"]*"', f'fill="#{text}"', m.group(0), count=1), svg, count=1)
    # a monospace font where the code font is missing; no empty run (ONLYOFFICE's SVG
    # renderer sets the lines after one on the line before)
    svg = re.sub(r'(<g\b[^>]*\bfont-family="[^"]*)"', r'\1, monospace"', svg, count=1)
    svg = re.sub(r"<tspan\b[^>]*/>", "", svg)
    head = re.search(r"<svg\b[^>]*>", svg)
    size = [re.search(rf'\b{k}="([\d.]+)(?:px)?"', head.group(0)) if head else None for k in ("width", "height")]
    if not all(size):
        raise CodeError("freeze wrote an SVG without its width and height")
    return svg.encode("utf-8"), float(size[0].group(1)), float(size[1].group(1))


def png(svg, width_px, height_px):
    """The SVG as a PNG of this size (cairosvg, else rsvg-convert); a failed render is a CodeError."""
    try:
        import cairosvg
    except ImportError:
        cairosvg = None
    if cairosvg is not None:
        try:
            return cairosvg.svg2png(bytestring=svg, output_width=width_px, output_height=height_px)
        except Exception as e:  # the XML parser's errors and cairosvg's own: the SVG does not render
            raise CodeError(f"cairosvg could not render the SVG: {' '.join(str(e).split())[:300]}") from None
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise CodeError("an SVG image needs cairosvg or rsvg-convert for its PNG (nix shell nixpkgs#librsvg)")
    r = subprocess.run([rsvg, "-w", str(width_px), "-h", str(height_px)], input=svg, capture_output=True)
    if r.returncode or not r.stdout:
        raise CodeError(f"rsvg-convert failed ({r.returncode}): "
                        f"{r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout
