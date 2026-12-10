"""packages/personal/sync.py on a tiny fake ravnix tree (never the real checkout)."""
import importlib.util
import json
from pathlib import Path

import pytest

SYNC = Path(__file__).resolve().parent.parent / "packages" / "personal" / "sync.py"
spec = importlib.util.spec_from_file_location("personal_sync", SYNC)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

NAMES = ("rosewater flamingo pink mauve red maroon peach yellow green teal sky sapphire blue lavender "
         "text subtext1 subtext0 overlay2 overlay1 overlay0 surface2 surface1 surface0 base mantle crust").split()
HEX = {n: "#%02x%02x%02x" % (i * 9 % 256, i * 5 % 256, 200 - i) for i, n in enumerate(NAMES)}
LADDER = [("deepest", "crust"), ("dock", "mantle"), ("canvas", "base"), ("wash", "surface0"),
          ("selected", "surface1"), ("line", "surface2"), ("muted", "overlay0"),
          ("placeholder", "overlay1"), ("secondary", "subtext0"), ("label", "subtext1"), ("text", "text")]

OPTIONS = """\
  accents = [
    "mauve"
    "teal"
  ];
      default = if hostAccent != null then hostAccent else "mauve";
      description = "x";
    #   fontSize   terminal 9 pt, ui (GTK and Qt applications) 11 pt, title
    roles = {
%s      accent = palette.${cfg.accent};
    };
    lineWidth = {
      frame = 1;
      marker = 2;
    };
    font = "Test Mono";
    fontSize = {
      terminal = 9;
      launcher = 11;
      bar = 14;
      ui = 11;
      title = 10;
    };
""" % "".join(f"      {r} = palette.{p};\n" for r, p in LADDER)


def style(radius="Radius 0 everywhere. A rounded corner is a bug."):
    rows = "".join(f"| {r} | {p.title()} | `{HEX[p]}` | Use of {r} |\n" for r, p in LADDER)
    return f"""\
Catppuccin **Mocha**, always. | An accent may not be one of the state hues (Red, Peach)
### Surfaces and text
| Role | Catppuccin | Hex | Use |
| --- | --- | --- | --- |
{rows}
### State
| State | Color | Hex | Seen today |
| --- | --- | --- | --- |
| warning, needs a person | Peach | `{HEX['peach']}` | CPU |
| failure, urgent | Red | `{HEX['red']}` | workspace |
Text on an accent fill is always Crust.
- One accent, never two. No gradients, no glow, no shadow.
- No transparency and no blur. Hover is a wash.
Terminal colors: black is Surface1, red Red, green Green, yellow Yellow, blue Blue, magenta Pink, cyan Teal, white Subtext1. The bright set is Surface2, Red, Green, Yellow, Blue, **the accent** in the bright magenta slot, Teal, Subtext0.
A terminal selection is accent fill with Crust text. A terminal cursor is an accent block with Crust text.
A diff line: 20 percent for a line, 35 percent for a changed word and 10 percent for a dimmed line.
## Borders, shape and layout
### Borders
| Thing | Frame |
| --- | --- |
| Tiled window, any application | none |
| Launcher and menus | 1 px accent |
- TUIs use the single light line (`┌ ─ ┐ │ └ ┘`).
### Shape and layout
- {radius}
- Gaps are 0, inside and outside.
- A floating window opens centered. The quick terminal is 40 percent wide and 70 percent high of the workspace. A window pinned on top of every workspace is 960 by 600.
- The bar sits on the top edge, 32 px high, in every mode. A module under the pointer gets the Surface0 wash and the 2 px accent underline. Every module that shows a value has a fixed width. Every module that shows a number has a fixed width sized to its widest value.
- The terminal pads its content by 14 px on every side.
- The pointer hides while you type and after 8 seconds idle. The cursor theme is Catppuccin Mocha in the accent, at 24 px.
### Fills
| Looks like | Means | Where |
| --- | --- | --- |
| accent fill, Crust text | where you are | the active workspace |
## Type
| Surface | Size |
| --- | --- |
| Terminal, editor, notifications | 9 pt |
| Sway window titles | 10 pt |
| Launcher and menus | 11 pt |
| Bar | 14 px |
**Bold** means where or when you are: the prompt. *Italic* means context: the branch. Everything else is regular. Underline is for the 2 px marker and for links.
Application icons use Papirus-Dark with folders in the accent.
## Surfaces
| Surface | Choices |
| --- | --- |
| Launcher | Base, fixed width of 50 characters |
### Lock screen
The ring is 110 px in radius and 10 px thick. It turns Base at 80 percent while it prints.
| State | Ring |
| --- | --- |
| idle | Surface2 |
## Diagrams
- **Canvas** Base. Monospace throughout.
- **Title** at the top left, bold, Text, about two and a half times the body size.
- **Boxes** are square: Surface0 fill, a 1 px frame and a 2 px bar along the bottom edge in the category color.
- **Leader lines** are 1 px, from the object to its note, in Overlay1. Notes are small, in Subtext1.
- **Category order**: accent, Blue, Green, then Surface2 for neutral or unused. Seven at most.
```text
%%{{init: {{"theme": "base", "themeVariables": {{
  "background": "{HEX['base']}", "fontFamily": "Test Mono" }}}}}}%%
```
Mauve for `huginn` and Blue for `muninn`. The wordmark: "rav" in Text and "nix" in Mauve. A clear space of at least a quarter of its height.
There is no animation, no transition, no blinking cursor.
"""


@pytest.fixture
def fake(tmp_path):
    root = tmp_path / "ravnix"
    (root / "modules/theme").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "modules/theme/palette.nix").write_text(
        "{\n" + "".join(f'  {n} = "{HEX[n]}";\n' for n in NAMES) + "}\n")
    (root / "modules/theme/options.nix").write_text(OPTIONS)
    (root / "docs/style.md").write_text(style())
    return root


def run(root, tmp_path, *args):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    rc = sync.main([str(root), "--out", str(out), *args])
    return rc, out


def test_tokens_and_decisions_from_a_fake_tree(fake, tmp_path):
    rc, out = run(fake, tmp_path)
    assert rc == 0
    t = json.loads((out / "tokens.json").read_text())
    colors = t["brand"]["colors"]
    assert len(colors) == 27 and colors["mauve"] == {"hex": HEX["mauve"]}  # 26 + accent
    assert colors["accent"] == colors["mauve"]
    assert t["roles"]["canvas"] == {"palette": "base", "hex": HEX["base"], "use": "Use of canvas"}
    assert t["roles"]["accent"]["palette"] == "mauve"
    assert t["line"] == {"frame": {"px": 1}, "marker": {"px": 2}}
    assert t["font"]["family"] == "Test Mono"
    assert t["font"]["size"]["bar"] == {"value": 14, "unit": "px"}
    assert t["font"]["size"]["ui"] == {"value": 11, "unit": "pt"}
    assert t["radius"]["all"] == {"px": 0} and t["spacing"]["gap"] == {"px": 0}
    assert t["bar"]["height_px"] == 32 and t["spacing"]["terminal_padding"] == {"px": 14}
    assert t["state"]["warning"]["hex"] == HEX["peach"]
    assert t["terminal"]["ansi_bright"]["magenta"] == "accent"
    assert t["diagram"]["title_scale"] == 2.5 and t["diagram"]["categories"]["max"] == 7
    assert t["diagram"]["mermaid"]["background"] == HEX["base"]
    assert t["accent"]["allowed"] == ["mauve", "teal"] and t["accent"]["refused"] == ["red", "peach"]
    md = (out / "DECISIONS.md").read_text()
    assert "`docs/style.md:" in md and "`modules/theme/palette.nix:4`" in md
    assert "| `brand.colors.mauve` |" in md and "today" in md and "waits for the master |" in md


def test_accent_parameter(fake, tmp_path):
    rc, out = run(fake, tmp_path, "--accent", "teal")
    t = json.loads((out / "tokens.json").read_text())
    assert rc == 0 and t["roles"]["accent"]["hex"] == HEX["teal"] and t["brand"]["colors"]["accent"]["hex"] == HEX["teal"]
    assert run(fake, tmp_path, "--accent", "red")[0] == 1  # a state hue is no accent


def test_output_is_deterministic(fake, tmp_path):
    _, out = run(fake, tmp_path)
    first = (out / "tokens.json").read_bytes(), (out / "DECISIONS.md").read_bytes()
    run(fake, tmp_path)
    assert first == ((out / "tokens.json").read_bytes(), (out / "DECISIONS.md").read_bytes())


def test_a_changed_spec_fails_loudly(fake, tmp_path, capsys):
    (fake / "docs/style.md").write_text(style(radius="Radius 4 for rounded buttons."))
    rc, _ = run(fake, tmp_path)
    assert rc == 1 and "the radius" in capsys.readouterr().err


def test_missing_checkout_fails(tmp_path, capsys):
    assert run(tmp_path / "nope", tmp_path)[0] == 1
    assert "ravnix checkout" in capsys.readouterr().err
