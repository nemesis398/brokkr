# Packages

## The personal packages

`packages/personal/` holds my own design package, two flavors of one design: `mocha/`
(name `personal-mocha`, dark) and `latte/` (name `personal-latte`, light). Each is a whole
package: master, a kit of 107 compositions with a render of each, doc and sheet templates,
tokens, `design.yaml`, the fonts (JetBrains Mono, OFL), an art mark in the flavor's text
color and a mail signature. A manifest holds one set of roles, so the two flavors are two
packages built from one source, `tokens.json` beside `build.py`, which `sync.py` writes
from ravnix.

Decks take `personal-mocha`, documents and sheets take `personal-latte`, unless you name the
other. Pass the folder as `--package packages/personal/mocha` or `--package packages/personal/latte`.

`build.py` writes both flavors, byte for byte the same on every run:

```sh
python3 packages/personal/build.py [DEST] [--fonts DIR]
python3 packages/personal/build.py [DEST] --renders
```

`DIR` is JetBrains Mono's truetype folder; without `--fonts` the build reads
`JETBRAINS_MONO_DIR`. With Nix, `$(nix build --no-link --print-out-paths nixpkgs#jetbrains-mono)/share/fonts/truetype`
is that folder. The build never fetches the fonts. It checks the fonts and the libraries
first, writes each flavor beside the old one and swaps it in when it is whole, so a build that
fails leaves the committed package as it was. `DEST` defaults to the folder of `build.py`.

`build.py` describes the package in a `brokkr.builder.Spec` and leaves the master, the kit, the
templates and the fonts to the shared builder in `brokkr/builder/`, whose docstrings hold the
interface; the kit's compositions live in `brokkr/compositions/`. Another package gets the same
master and kit by writing its own Spec.

`--renders` draws one PNG per composition into `library/renders/` through `brokkr deck render`,
so it needs podman, the Document Builder and `pdftoppm`. A build keeps the renders that are
there and does not make them; run `--renders` after a build that changed a composition.

## A package's own look

A Spec may switch on style hooks and bring compositions of its own. Without them the builder
writes what it always wrote, byte for byte. The classes are in `brokkr/builder/style.py` and
`brokkr/builder/__init__.py`; their docstrings hold every field.

- `Spec.style` takes a `Style` or `None`. A `Style` has `card_radius` and `panel_radius` (EMU, 0
  keeps a corner square), `shadow` (a `Shadow` under every card), `card_fill` and `card_border`,
  `eyebrow` (an `Eyebrow`), `script` (a `Script`) and `pills` (number badges, tags and chips drawn
  fully rounded). Every composition draws its cards, panels, bars, badges and tags through
  `ctx.card`, `ctx.panel`, `ctx.bar`, `ctx.badge` and `ctx.tag`, which honor it.
- `Shadow(slot, alpha, blur, distance, direction=90)`: an outer shadow, its color at an opacity
  above 0 and at most 1, its blur and distance in EMU, its direction in degrees clockwise from the
  right.
- `Eyebrow(slot, spacing=0.0, caps=True)`: a short line above the title, at the caption size, its
  letter spacing in em, set in capitals through the run's `cap="all"`. The master's title and
  chapter layouts gain an eyebrow placeholder above the title; `ctx.eyebrow` draws one in a
  composition.
- `Script(size, slot=None)`: the subtitle of the title and chapter layouts in the spec's display
  font at `size` points, refused below `SCRIPT_FLOOR` (24 pt) or without `fonts.display`.
  `ctx.script` draws such a line in a composition under the same rule.
- A style color (`card_fill`, `card_border`, each `slot`) is a theme slot (`bg1`, `tx1`, `bg2`,
  `tx2`, `accent1` to `accent6`, `hlink`, `folHlink`) or the name of a color in the flavor's
  `palette`. Each flavor resolves a palette name to its own hex, drawn as `srgbClr`; a theme slot
  wins over a palette color of the same name, and a name a flavor's palette lacks is refused in one line.
- `Spec.compositions` is a list of modules, each with `compositions(ctx)` as a module of
  `brokkr/compositions/` has. Their slides join the kit and the library after the shared ones and
  pass the same `deck check`; a name a shared composition already has is refused in one line.
  `deck build` keeps a kit drawing only on a layout without text slots of its own: on a layout
  with generic slots (Title, Chapter, Content) the drawing is dropped and the elements fill the
  placeholders. A composition of its own that draws a hero slide therefore sits on Blank or
  Title Only.
- The doc template's optional page roles, besides `heading` and `title_rule`: `header_band` (a band
  across the top of every page, with `Flavor.mark`, a PNG or JPEG of the package's mark, centered
  on it), `eyebrow` and `script` (the paragraph styles `Eyebrow` and `Script subtitle`, the latter
  at `TypeScale.page_script` points, 24 or more, in the display font), `table_head` (the table's
  head row, and the sheet's `Table Head`) and `table_border` (every line of the doc table). Each is
  a hex color or the name of a palette color, and each is off unless the flavor's `page` names it.
- `Flavor.logo` takes a `Logo(on_light, on_dark, width)`: a PNG or JPEG of the logo for a light
  ground, the same logo for a dark ground, and its width in EMU; its height follows from the
  image. The master and every layout carry it top right inside the margin, its top level with the
  title's, in the image of the ground under it: every layout of a dark flavor takes `on_dark`. On
  the accent (the accent layouts and Quote Band) the image follows the text written there, `bg1`:
  a light flavor's accent layouts take `on_dark`, a dark flavor's take `on_light`. Every text placeholder that would run under
  it ends 200000 EMU left of it, so a title never runs under the logo. A logo that reaches below the
  title rule or the top of a band on any layout (Title Band's starts 1300000 EMU from the top), that
  leaves a text placeholder it cuts less than half its width, or that is wider than half the width
  between the margins less that gap, is refused, naming the layout and the limit. Both images
  are read: one that is no PNG or JPEG, or two whose aspects are more than 1 % apart, is refused.
- `Spec.layouts` takes the package's own layouts, a `Layout(name, ground="ground",
  furniture=("footer", "number"), color=None, type=None)` each. `ground` is `ground` (the flavor's
  own) or `accent` (accent1 over the whole slide), which also picks the logo's image; `furniture`
  names which of footer and slide number it carries; `color` is theirs, a theme slot or a palette
  color, by default the master's on the ground and `bg1` on the accent. Each joins the master after
  brokkr's 24 and `design.yaml`'s `layouts.types` under `type` (by default the name in lower case,
  its words joined by `-`) with `slots: []`, so a slide on it carries no claim and a kit
  composition of the package's own draws on it. A name or type of brokkr's own is refused.
- A kit drawing that covers the slide (a picture over the whole of it) covers the layout's logo
  too, so it draws the logo itself: `ctx.logo(on="accent")` gives the logo as a picture in the
  master's spot, in the image of `on` (`ground` or `accent` as on a layout, or `light` or `dark`
  for a photo, which names the image outright), and nothing when the flavor has none.
  Add it after the picture, through `ctx.add`, which relates its image to the slide.
- A deck's picture that reaches the logo's spot (the picture placeholders of Image Right and Image
  Full cover the top right) would hide the layout's logo, so `deck build` draws the logo again on top
  of it, in the master's spot and in the image for a dark ground (`on_dark`). Without a logo nothing
  changes.
- `deck check` refuses a text that wraps in its pill: a tag, chip or badge drawn fully rounded
  holds each paragraph on one line, measured against the pill's straight part. The builder marks
  the badges, tags and chips it draws as pills, and only those are measured: a card or a panel
  rounded as far is no pill.

A deck fills the eyebrow placeholder with one line on the slide, as it gives a source line:

```yaml
- type: chapter
  eyebrow: Part two
  claim: What the second part covers
  elements: [The subtitle line]
```

The eyebrow is no element: it takes no slot, detail, icon or emphasis, and a layout without the
placeholder refuses it in one line.
