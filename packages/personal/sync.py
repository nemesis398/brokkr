#!/usr/bin/env python3
"""Write the personal package's tokens.json and DECISIONS.md from a ravnix checkout.

    python3 sync.py [RAVNIX] [--accent mauve] [--out DIR]

RAVNIX defaults to ~/Git/ravnix. Nothing is copied by hand: the palette, roles, line
widths, font and sizes are parsed from modules/theme/ (palette.nix, options.nix), and every
other decision from docs/style.md, each through a pattern that must match, so a spec that
changed shape fails loudly instead of producing stale tokens. The ravnix data is read as
text, not evaluated: the theme's options need the module system, which a plain `nix eval`
of the files does not give without a host to evaluate them in.
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STYLE, PALETTE, OPTIONS = "docs/style.md", "modules/theme/palette.nix", "modules/theme/options.nix"
NUMBERS = {"seven": 7, "two and a half": 2.5, "quarter": 0.25}


class SyncError(Exception):
    pass


def clean(s):
    return re.sub(r"\*+|`", "", s).strip()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", re.split(r"[,(]", clean(s).lower())[0]).strip("_")


class Tree:
    def __init__(self, root):
        self.root = Path(root)
        self.lines = {}
        self.items = []  # (key, value, "file:line", consumer)
        self.tokens = {}

    def read(self, rel):
        if rel not in self.lines:
            p = self.root / rel
            if not p.is_file():
                raise SyncError(f"{p} is missing; is {self.root} a ravnix checkout?")
            self.lines[rel] = p.read_text(encoding="utf-8").splitlines()
        return self.lines[rel]

    def find(self, rel, pattern, what):
        """(match, line number) of the first line whose cleaned text matches."""
        rx = re.compile(pattern)
        for n, line in enumerate(self.read(rel), 1):
            m = rx.search(clean(line))
            if m:
                return m, n
        raise SyncError(f"{rel}: no line for {what} (pattern {pattern!r})")

    def put(self, key, value, rel, line, consumer="master"):
        node = self.tokens
        *path, last = key.split(".")
        for p in path:
            node = node.setdefault(p, {})
        node[last] = value
        self.items.append((key, value, f"{rel}:{line}", consumer))

    def table(self, rel, heading, what):
        """[(cells, line number)] of the first table under the heading, up to the next heading."""
        lines, rows, seen = self.read(rel), [], False
        for n, line in enumerate(lines, 1):
            if not seen:
                seen = re.search(heading, line) is not None and line.startswith("#")
                continue
            if line.startswith("#") and not rows:
                break
            if line.startswith("#"):
                break
            if line.startswith("|"):
                cells = [clean(c) for c in line.strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append((cells, n))
            elif rows:
                break
        if len(rows) < 2:
            raise SyncError(f"{rel}: no table under heading {heading!r} for {what}")
        return rows[1:]  # without the header


def nix_attrs(tree, rel, name):
    """{key: value} of a flat `name = { key = value; ... };` block, with line numbers."""
    lines = tree.read(rel)
    start = next((i for i, l in enumerate(lines) if re.match(rf"\s*{name} = \{{\s*$", l)), None)
    if start is None:
        raise SyncError(f"{rel}: no `{name} = {{` block")
    out = {}
    for i in range(start + 1, len(lines)):
        if lines[i].strip().startswith("}"):
            return out
        m = re.match(r'\s*(\w+) = (?:"([^"]*)"|(\d+)|palette\.(\w+|\$\{[^}]*\}));', lines[i])
        if m:
            k, s, n, ref = m.groups()
            out[k] = (s if s is not None else int(n) if n is not None else ("palette", ref), i + 1)
    raise SyncError(f"{rel}: block `{name}` is not closed")


def sync(root, accent="mauve"):
    t = Tree(root)
    # --- palette (26 colors) ---
    palette = {}
    for n, line in enumerate(t.read(PALETTE), 1):
        m = re.match(r'\s*(\w+) = "(#[0-9a-fA-F]{6})";', line)
        if m:
            palette[m[1]] = (m[2].lower(), n)
    if len(palette) != 26:
        raise SyncError(f"{PALETTE}: {len(palette)} colors, Mocha has 26")
    m, n = t.find(STYLE, r"Catppuccin (Mocha), always", "the flavor")
    t.put("palette.flavor", m[1].lower(), STYLE, n)
    for name, (hexv, n) in palette.items():
        t.put(f"brand.colors.{name}", {"hex": hexv}, PALETTE, n, consumer="today")
    hexof = lambda name: palette[name.lower()][0]

    # --- accent ---
    lines = t.read(OPTIONS)
    a0 = next((i for i, l in enumerate(lines) if re.match(r"\s*accents = \[", l)), None)
    if a0 is None:
        raise SyncError(f"{OPTIONS}: no `accents = [` list")
    allowed = []
    for l in lines[a0 + 1:]:
        if l.strip().startswith("]"):
            break
        allowed.append(l.strip().strip('"'))
    d, dn = t.find(OPTIONS, r'default = if hostAccent != null then hostAccent else "(\w+)"', "the accent default")
    if accent not in allowed:
        raise SyncError(f"accent {accent!r} is not one of {allowed}")
    t.put("accent.default", d[1], OPTIONS, dn)
    t.put("accent.allowed", allowed, OPTIONS, a0 + 1)
    m, n = t.find(STYLE, r"An accent may not be one of the state hues \(([^)]+)\)", "refused accents")
    t.put("accent.refused", [x.strip().lower() for x in m[1].split(",")], STYLE, n)
    t.put("accent.selected", accent, "sync.py --accent", 0)
    t.put("brand.colors.accent", {"hex": hexof(accent)}, PALETTE, palette[accent][1], consumer="today")

    # --- roles, line widths, font, sizes (options.nix) ---
    for role, (ref, n) in nix_attrs(t, OPTIONS, "roles").items():
        if role == "accent":
            t.put("roles.accent", {"palette": accent, "hex": hexof(accent)}, OPTIONS, n)
        else:
            t.put(f"roles.{role}", {"palette": ref[1], "hex": hexof(ref[1])}, OPTIONS, n)
    for k, (v, n) in nix_attrs(t, OPTIONS, "lineWidth").items():
        t.put(f"line.{k}", {"px": v}, OPTIONS, n)
    m, n = t.find(OPTIONS, r'font = "([^"]+)";', "the font")
    t.put("font.family", m[1], OPTIONS, n)
    # units and the role of each size from the type table of the spec
    units = {}
    keyed = {"terminal": "terminal", "sway window titles": "title", "launcher": "launcher", "bar": "bar"}
    for cells, n in t.table(STYLE, r"Type$", "the size scale"):
        key = next((v for k, v in keyed.items() if cells[0].lower().startswith(k)), None)
        sm = re.fullmatch(r"(\d+) (pt|px)", cells[1])
        if key and sm:
            units[key] = (int(sm[1]), sm[2], n)
    um, un = t.find(OPTIONS, r"ui \(GTK and Qt applications\) (\d+) (pt|px)", "the ui size unit")
    units["ui"] = (int(um[1]), um[2], un)
    for k, (v, n) in nix_attrs(t, OPTIONS, "fontSize").items():
        want = units.get(k)
        if not want or want[0] != v:
            raise SyncError(f"{OPTIONS}:{n}: fontSize.{k} = {v} does not match the type table of {STYLE} ({want})")
        t.put(f"font.size.{k}", {"value": v, "unit": want[1]}, OPTIONS, n)
    m, n = t.find(STYLE, r"Bold means ([^:]+):.*Italic means ([^:]+):.*Underline is for (.+)\.$", "weight and slant")
    t.put("font.emphasis", {"bold": m[1], "italic": m[2], "underline": m[3], "else": "regular"}, STYLE, n)
    m, n = t.find(STYLE, r"Application icons use (Papirus-Dark) with folders in the accent", "the icon theme")
    t.put("font.icons", {"theme": m[1], "folders": "accent"}, STYLE, n)

    # --- state colors, checked against the palette ---
    for cells, n in t.table(STYLE, r"State$", "state colors"):
        color = cells[1].lower()
        if color not in palette or hexof(color) != cells[2].lower():
            raise SyncError(f"{STYLE}:{n}: {cells[1]} {cells[2]} does not match {PALETTE}")
        t.put(f"state.{slug(cells[0])}", {"palette": color, "hex": hexof(color), "means": cells[0]}, STYLE, n)
    for cells, n in t.table(STYLE, r"Surfaces and text$", "the neutral ladder"):
        role = cells[0]
        got = t.tokens["roles"].get(role)
        if not got or got["hex"] != cells[2].lower():
            raise SyncError(f"{STYLE}:{n}: role {role} {cells[2]} does not match {OPTIONS} and {PALETTE}")
        t.put(f"roles.{role}.use", cells[3], STYLE, n)

    # --- shape and layout ---
    pat = lambda p, what: t.find(STYLE, p, what)
    m, n = pat(r"^- Radius (\d+) everywhere", "the radius")
    t.put("radius.all", {"px": int(m[1])}, STYLE, n)
    m, n = pat(r"^- Gaps are (\d+), inside and outside", "the gaps")
    t.put("spacing.gap", {"px": int(m[1])}, STYLE, n)
    m, n = pat(r"The bar sits on the (\w+) edge, (\d+) px high", "the bar")
    t.put("bar", {"edge": m[1], "height_px": int(m[2]), "workspaces": "numbers, no names, no icons"}, STYLE, n)
    m, n = pat(r"gets the (Surface0) wash and the (\d+) px accent underline", "the bar hover")
    t.put("bar.hover", {"wash": m[1].lower(), "underline": "accent", "underline_px": int(m[2])}, STYLE, n)
    m, n = pat(r"The quick terminal is (\d+) percent wide and (\d+) percent high", "the quick terminal")
    t.put("windows.quick_terminal", {"width_percent": int(m[1]), "height_percent": int(m[2])}, STYLE, n)
    m, n = pat(r"pinned on top of every workspace is (\d+) by (\d+)", "the pinned window")
    t.put("windows.pinned", {"width_px": int(m[1]), "height_px": int(m[2])}, STYLE, n)
    m, n = pat(r"pads its content by (\d+) px on every side", "the terminal padding")
    t.put("spacing.terminal_padding", {"px": int(m[1])}, STYLE, n)
    m, n = pat(r"hides while you type and after (\d+) seconds idle", "the pointer")
    t.put("pointer.hide_idle_seconds", int(m[1]), STYLE, n)
    m, n = pat(r"cursor theme is (Catppuccin Mocha) in the accent, at (\d+) px", "the cursor theme")
    t.put("pointer.theme", {"name": m[1], "color": "accent", "size_px": int(m[2])}, STYLE, n)
    m, n = pat(r"fixed width of (\d+) characters", "the launcher width")
    t.put("launcher.width_chars", int(m[1]), STYLE, n)
    m, n = pat(r"The ring is (\d+) px in radius and (\d+) px thick", "the lock ring")
    t.put("lock_ring", {"radius_px": int(m[1]), "thickness_px": int(m[2])}, STYLE, n)
    m, n = pat(r"turns Base at (\d+) percent", "the lock ring inside")
    t.put("lock_ring.inside_print_opacity_percent", int(m[1]), STYLE, n)
    for cells, n in t.table(STYLE, r"Lock screen$", "ring states"):
        t.put(f"lock_ring.states.{slug(cells[0])}", cells[1], STYLE, n)
    m, n = pat(r"TUIs use the single light line \((.+?)\)\.", "the TUI line")
    t.put("tui.line", m[1].split(), STYLE, n)
    m, n = pat(r"A terminal selection is (accent) fill with (Crust) text\. A terminal cursor is an (accent) block with (Crust) text", "selection and cursor")
    t.put("terminal.selection", {"fill": m[1], "text": m[2].lower()}, STYLE, n)
    t.put("terminal.cursor", {"fill": m[3], "text": m[4].lower(), "blink": False}, STYLE, n)
    m, n = pat(r"Text on an accent fill is always (Crust)", "text on accent")
    t.put("roles.on_accent", m[1].lower(), STYLE, n)
    m, n = pat(r"black is (\w+), red (\w+), green (\w+), yellow (\w+), blue (\w+), magenta (\w+), cyan (\w+), white (\w+)\. "
               r"The bright set is (\w+), (\w+), (\w+), (\w+), (\w+), the accent in the bright magenta slot, (\w+), (\w+)\.",
               "the terminal color map")
    names = "black red green yellow blue magenta cyan white".split()
    g = [x.lower() for x in m.groups()]
    bright = g[8:13] + ["accent"] + g[13:]
    t.put("terminal.ansi", dict(zip(names, g[:8])), STYLE, n)
    t.put("terminal.ansi_bright", dict(zip(names, bright)), STYLE, n)
    m, n = pat(r"(\d+) percent for a line, (\d+) percent for a changed word and (\d+) percent for a dimmed line", "diff mixing")
    t.put("diff.mix_percent", {"line": int(m[1]), "word": int(m[2]), "dimmed": int(m[3]), "over": "canvas"}, STYLE, n)

    # --- borders, fills, surfaces (tables) ---
    for cells, n in t.table(STYLE, r"Borders$", "the frames"):
        t.put(f"borders.{slug(cells[0])}", cells[1], STYLE, n)
    for cells, n in t.table(STYLE, r"Fills$", "the fills"):
        t.put(f"fills.{slug(cells[1])}", {"looks": cells[0], "where": cells[2]}, STYLE, n)
    for cells, n in t.table(STYLE, r"Surfaces$", "the surfaces"):
        t.put(f"surfaces.{slug(cells[0])}", cells[1], STYLE, n)

    # --- rules that forbid things ---
    for key, p, what in [
        ("rules.shadow", r"No gradients, no glow, no shadow\.", "no shadow"),
        ("rules.transparency", r"No transparency and no blur\.", "no transparency"),
        ("rules.motion", r"There is no animation, no transition, no blinking cursor", "no motion"),
    ]:
        _, n = pat(p, what)
        t.put(key, "none", STYLE, n)
    _, n = pat(r"Every module that shows a number has a fixed width", "fixed widths")
    t.put("rules.fixed_width_for_changing_values", True, STYLE, n)
    _, n = pat(r"Radius 0 everywhere\. A rounded corner is a bug", "rounded corners")
    t.put("rules.rounded_corners", False, STYLE, n)

    # --- diagrams and docs ---
    m, n = pat(r"Title at the top left, bold, Text, about (two and a half) times the body size", "diagram title")
    t.put("diagram.title_scale", NUMBERS[m[1]], STYLE, n)
    m, n = pat(r"Category order: (.+?), then (\w+) for neutral or unused\. (\w+) at most", "category order")
    t.put("diagram.categories", {"order": [x.strip().lower() for x in m[1].split(",")], "neutral": m[2].lower(),
                                 "max": NUMBERS[m[3].lower()]}, STYLE, n)
    m, n = pat(r"Leader lines are (\d+) px, .* in (Overlay1)\. Notes are small, in (Subtext1)", "leader lines")
    t.put("diagram.leader", {"px": int(m[1]), "color": m[2].lower(), "note_color": m[3].lower()}, STYLE, n)
    m, n = pat(r"Boxes are square: (Surface0) fill, a (\d+) px frame and a (\d+) px bar along the bottom edge", "diagram boxes")
    t.put("diagram.box", {"fill": m[1].lower(), "frame_px": int(m[2]), "bar_px": int(m[3]), "radius_px": 0}, STYLE, n)
    m, n = pat(r"Canvas (Base)\. Monospace throughout", "diagram canvas")
    t.put("diagram.canvas", m[1].lower(), STYLE, n)
    # the shared Mermaid init block
    text = "\n".join(t.read(STYLE))
    mm = re.search(r"%%\{init: (\{.*?\})\s*\}%%", text, re.S)
    if not mm:
        raise SyncError(f"{STYLE}: no Mermaid init block")
    n = text[:mm.start()].count("\n") + 1
    t.put("diagram.mermaid", json.loads(mm[1])["themeVariables"] | {"theme": "base"}, STYLE, n)

    # --- identity ---
    m, n = pat(r"Mauve for (huginn) and Blue for (muninn)", "host colors")
    t.put("identity.host_color", {m[1]: "mauve", m[2]: "blue"}, STYLE, n)
    m, n = pat(r'"rav" in (\w+) and "nix" in (\w+)', "the wordmark")
    t.put("identity.wordmark", {"rav": m[1].lower(), "nix": m[2].lower()}, STYLE, n)
    m, n = pat(r"clear space of at least a (quarter) of its height", "the logo clear space")
    t.put("identity.nixos_logo_clear_space_of_height", NUMBERS[m[1]], STYLE, n)
    return t


CONSUMED = {"today": "today (brand.colors, read by Package.color)", "master": "waits for the master"}


def decisions_md(t, accent):
    out = ["# Decisions of the personal design",
           "",
           "Generated by `sync.py` from a ravnix checkout; do not edit by hand. Each row is one decision "
           "of the style spec or the theme module, with the ravnix `file:line` it comes from. "
           f"The accent is a parameter (here: {accent}).", "",
           "| Decision | Value | Source | Consumed |", "| --- | --- | --- | --- |"]
    for key, value, src, consumer in t.items:
        v = json.dumps(value, ensure_ascii=False).replace("|", "\\|")
        out.append(f"| `{key}` | `{v}` | {src if src.startswith('sync') else '`' + src + '`'} | {CONSUMED[consumer]} |")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ravnix", nargs="?", default="~/Git/ravnix")
    ap.add_argument("--accent", default="mauve")
    ap.add_argument("--out", default=str(HERE))
    a = ap.parse_args(argv)
    try:
        t = sync(Path(a.ravnix).expanduser(), a.accent)
    except SyncError as e:
        print(f"sync: {e}", file=sys.stderr)
        return 1
    tokens = {"name": "personal", **t.tokens}
    out = Path(a.out)
    (out / "tokens.json").write_text(json.dumps(tokens, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "DECISIONS.md").write_text(decisions_md(t, a.accent), encoding="utf-8")
    print(f"sync: {len(t.items)} decisions written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
