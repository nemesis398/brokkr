# brokkr

Design generators that keep no design of their own. A *design package* holds the
master, the tokens, the kit decks and the pictograms; brokkr reads them through the
package's manifest `design.yaml` and builds from them.

It holds three generators: `deck`, a pptx deck from one `deck.yaml` on the package's
master, with the package's kit compositions, pictograms, code boxes and motion; `doc`, a
docx from one `doc.yaml` on the package's document template; and `sheet`, an xlsx from
one `sheet.yaml` on the package's sheet template. Four more commands read the same
package: `palette` writes its diagram palette, `icons` exports web, PWA, Android and iOS
icons from one square source, `signature` builds a mail signature from a person file, and
`design-system` writes its design system as one HTML page (`deck artifact` does the same for
a deck).
The presentation skill (`skills/presentation/`) plans a deck and lints its story before
the build.

## Use

```sh
python3 -m brokkr deck build  --package DIR deck.yaml out.pptx
python3 -m brokkr deck check  --package DIR out.pptx
python3 -m brokkr deck fields --package DIR KIT#SLIDE
python3 -m brokkr deck render --package DIR out.pptx out_dir/
python3 -m brokkr doc build   --package DIR doc.yaml out.docx      # and check, render
python3 -m brokkr sheet build --package DIR sheet.yaml out.xlsx    # and check, render
python3 -m brokkr deck pdf    --package DIR out.pptx out.pdf       # and doc, sheet: a PDF
python3 -m brokkr deck artifact --package DIR deck.yaml out.html   # the deck as one HTML page
python3 -m brokkr design-system --package DIR [--sample N] out.html  # the package's design system
python3 -m brokkr palette     --package DIR [--out FILE]
python3 -m brokkr icons       --package DIR [--set web,pwa,android,ios] art.svg out_dir/
python3 -m brokkr signature   --package DIR person.yaml out_dir/
python3 skills/presentation/lint.py lint --package DIR deck.yaml
```

Without `--package`, brokkr takes `BROKKR_PACKAGE`, then the nearest directory above
its own copy that holds a `design.yaml` (for a package that vendors brokkr).

`deck artifact` writes the deck as one self-contained HTML page for drafting in a claude.ai
artifact: one 16:9 section per slide with the claim as its title, the elements as text with
their levels, a display number, code in the package's syntax colors, the source line and the
footer, arrow keys and a slide counter, and the speaker notes behind the `n` key. A kit
composition is drawn in the pptx, so the page shows its library render (the index's
`renders_dir` and the entry's `render`) with the filled texts listed beside it. The page loads
nothing: pictures are data URLs, and so are the fonts of `paths.fonts`, but only when the
manifest has `artifact: {embed_fonts: true}`. Without it the page names the families in its font
stack and embeds nothing, because a font's licence may not allow passing the file on. A slide's
`picture:` is shown as a data URL and its `chart:` as a table of its data beside the render. Colors, roles and fonts of the
package are CSS custom properties on `:root`; `paths.css`, a CSS file of the package, follows them
and wins. The first line says the page is generated; change `deck.yaml` and write it again.
`design-system` writes the package's design system the same way, as one page: the colors with name,
hex and role, the type scale set in the package's fonts, the layouts with their placeholders and
renders, the kit compositions by tag with their renders, and the diagram palette and the
signature when the package has them. `--sample N` draws at most N renders per tag (and per layout)
and names the compositions it leaves out, for a library whose renders would make a page of hundreds of
megabytes. A `~` in the library index's `renders_dir`, in a render entry or in a pictogram `file` is the
home folder, as in `paths:`.

`pdf` turns a pptx, docx or xlsx into a PDF (a deck: one page per slide) and refuses one
that has no page or lacks a font: every font the tokens name for a deck, the fonts the styles of a docx or xlsx
name (a docx's: those of the styles its body uses, a theme slot resolved through its theme; an xlsx's: those of
the cells that hold a value), so a template made by hand passes with its own font. A file that names no font
is checked against the tokens' heading and body font (`major`, `minor`) for a docx and body font (`minor`) for
an xlsx, or every font the tokens name; it needs `pdfinfo` and `pdffonts` (poppler).

`palette` writes the `diagram:` section as the flat JSON profile the diagram skill reads,
by default to `diagram-profiles/<name>.json` in the package.

`icons` takes a square SVG or a PNG of at least 1024 px and writes the favicon set, the
PWA icons with a maskable one and a `manifest.webmanifest`, the Android mipmaps and the
iOS `AppIcon.appiconset` with its `Contents.json`, each file checked against the size it
states. `--set` picks some of them. The iOS images carry no alpha channel.

`signature` fills the package's HTML and text templates from a person file, a YAML
mapping of field to value (`name`, `role`, `mail` and whatever the templates use), and
writes `signature.html` and `signature.txt`. A template uses `${field}` for a value of
the person file and `${color_<name>}` for a color of the package; a field the person
lacks is named. The result is checked before it is written: one `prefers-color-scheme:
dark` rule and no other style block, no external stylesheet or script, images and
`url()` only under `logo_url_prefix`, links only `mailto:`, `tel:`, `https:` or under
it, no width above 600 px, a contrast of 4.5:1 for every text against its nearest
declared background (or `roles.ground`), and a text twin that holds what the HTML shows.

A code element (`code: true` in `deck.yaml`) takes `lang`, a Pygments lexer name, for
syntax colors from the package's `code.syntax`; `image: true` renders it with Charm's
`freeze` as a picture, the SVG embedded with a PNG fallback like a pictogram
(`lang: ansi` hands terminal output with its own colors over as it is).

A slide whose kit composition holds a chart replaces the chart's data with `chart:`, in the
XML and in the embedded workbook; the chart keeps its type and colors, the values take the
number format of the kit's first series, and a series added takes the look of the kit's last
series. `categories` is a list of strings (quote a year: `["2024", "2025"]`), `series` a list
of `name` and `values`, one number per category. A slide with more than one chart
names its shape in `chart.name`; a slide with no chart is refused.

```yaml
- type: title-only
  claim: Builds grew in spring.
  library: basics#12
  elements: [Builds per week]
  chart:
    categories: [Jan, Feb, Mar, Apr]
    series:
      - {name: Builds, values: [12, 18, 15, 21]}
      - {name: Failures, values: [3, 2, 4, 1.5]}
```

A slide whose layout has a picture placeholder fills it with `picture:`, a PNG, JPEG or
SVG file relative to `deck.yaml` (an SVG is rendered with cairosvg for the placeholder at
200 dpi). The picture is cropped to fill the placeholder, never distorted. A layout with
more than one picture placeholder takes `{path: ..., slot: N}`, N counted in reading order.
A missing file, one Pillow cannot open, or a layout with no picture placeholder is refused.

```yaml
- type: picture
  layout: Picture
  claim: The new hall from above.
  picture: pictures/hall.jpg        # or {path: pictures/hall.jpg, slot: 2}
```

`render`, `pdf` and the morph check run the ONLYOFFICE document builder in a container
with no network. `BROKKR_BUILDER_DIR` names the unpacked builder (default
`~/Work/onlyoffice-documentbuilder-10.0.0`), `BROKKR_IMAGE` the image it runs in
(default `docker.io/library/debian:stable-slim`). `render` and `pdf` convert with the
release's `x2t`, after `docbuilder` has built a font cache in the same run, because every
file `docbuilder` saves carries an "Unregistered Version" stamp; the morph check saves a
pptx, which only `docbuilder` can, so its output carries the stamp. It is a probe only.

## The manifest

A missing key is refused by name when the package loads. Paths are relative to the
package root, or start at a variable (`$NAME/...`), whose default the `env` mapping gives.

The manifest is trusted like code: brokkr reads every file it names, and its paths may
leave the package (`../`, an absolute path, a variable). Use only a package you trust.

| Key | Holds |
| --- | --- |
| `name` | the package's name |
| `paths.master`, `paths.tokens` | the master pptx and its tokens JSON |
| `paths.library_index`, `paths.pictograms_index` | the kit library index and the pictogram index |
| `paths.kits_dir` | a directory, or a list of them, holding the kit decks (`KIT.pptx`) |
| `paths.doc_template`, `paths.sheet_template` | optional: the docx and the xlsx or xltx template `doc` and `sheet` build on |
| `paths.css` | optional: a CSS file the `deck artifact` and `design-system` pages take after their generated variables; it may not load anything: no `@import`, no `url()` but a data URL, no `image-set()` or `src()`, no backslash at all (so no CSS escapes, even harmless ones), and no markup |
| `paths.fonts` | optional: a font folder, or a list of them, that every builder call (`render`, `pdf`, the morph check) mounts read-only, so the PDF embeds the package's fonts instead of a fallback; a missing folder is refused by name when the builder runs |
| `artifact.embed_fonts` | optional, `true` or `false` (default): whether `deck artifact` and `design-system` embed the fonts of `paths.fonts` in the page. Set it only for fonts whose licence lets you pass them on |
| `layouts.types` | slide type to `{name, slots}`: the layout name and its placeholder idx, or `agenda` |
| `layouts.source_idx` | the placeholder idx a source line goes into |
| `layouts.eyebrow_idx` | optional: the placeholder idx a slide's `eyebrow:` goes into; the builder writes it when the spec's style has an eyebrow |
| `layouts.chapter`, `layouts.agenda` | optional, each a list of layout names: the layouts that are chapter and agenda slides (default: the `chapter` and `agenda` types' own) |
| `roles.*` | `ink`, `accent`, `accent_soft`, `ground`, `on_ground` name token colors; `number_on_light`, `number_on_dark` name scheme colors of the master (`bg1`, `tx1`, `bg2`, `tx2`, `accent1` to `accent6`, `hlink`, `folHlink`) |
| `sizes.*` | `strip_pt`, `strip_muted_pct`, `display_number_pt`, `bullet_scale`, `cap_height`, `top_margin` |
| `sizes.char_em` | optional, a number above 0 and at most 1: the em width the fit estimate gives every character and the gap between words, for a package whose type is fixed-width (`0.6` for a monospace font). Without it the estimate uses proportional widths (0.28 to 0.85 em by character class), so a long title in a monospace font can pass `deck check` and still overflow |
| `code.*` | the code box: `font`, optional `em` (the advance of every glyph per pt, for fixed-width code type), and the roles of its `ground`, `text` and `key`. Without `em` a code box is measured like any text instead of by its count of characters |
| `code.syntax` | optional, needed by a code element with `lang`: a Pygments style name, or a map from Pygments token types (`Keyword`, `Literal.String`) to the package's color names; a token without an entry takes its nearest parent's, else `code.text` |
| `styles.footer` | the footer, with `{title}` |
| `styles.doc` | optional, whole when given: the doc template's style names `title`, `subtitle`, `heading` (with `{level}`), `bullet`, `number`, `quote`, `caption`, `table`, and `table_text_floor_pt`, the smallest size a table's text may have |
| `styles.sheet` | optional, whole when given: the sheet template's named cell styles `title`, `subtitle`, `info`, `head`, `total`; `total_label`, the text in the total row; and `columns`, per column type (`text`, `int`, `number`, `euro`, `percent`, `date`) a `{style, format}` with an optional number format |
| `rules.max_elements`, `rules.modes` | the most elements on a slide; the deck modes |
| `rules.icon_source` | `library` (pictograms only) or `any` (an svg path is allowed too) |
| `rules.claim_end` | optional, read by the presentation lint: the characters a claim may end with; `deck build` does not check it |
| `rules.named_layouts` | optional, for the lint: the layouts whose title is a name, not a claim (no end mark, no composition count) |
| `rules.chapter_is_agenda_item` | optional, for the lint: a chapter slide's title repeats an agenda item word for word |
| `rules.default_language` | optional: the language of a doc or sheet source that gives none |
| `rules.language.<code>` | optional, for the lint, per deck language: `pronouns` (matched as written) and `pronouns_any_case`, which the lint names on a slide; `abbreviations` as written (`"e. g."`), whose full stop ends no sentence; `ordinals: true` when a number with a full stop is an ordinal |
| `layouts.quote` | optional, a list of layout names: the quote layouts (default: the `quote` type's own) |
| `kits.furniture` | a list of the shape-name prefixes of kit furniture a composition leaves out |
| `diagram.*` | optional, needed by `palette`: `background`, `text`, `muted`, `line` (token color names), `accents` (six or more token color names), `roles` (`primary`, `secondary`, `before`, `after`: indexes into `accents`), `tint` (0 to 1), `font_family` (an Excalidraw font id), and optionally `roughness` (0 to 2), `name` and `description` |
| `signature.*` | optional, needed by `signature`: `html` and `text`, the template files in the package, and `logo_url_prefix`, the one `https://` address, ending in `/`, an image may load from (without it no image may) |
| `env` | optional: defaults for the variables paths start at |

The person file is a YAML mapping of field to value, for example `name: Ada Example`,
`role: Head of Examples`, `mail: ada@example.com`. An empty value counts as missing.

`tests/fixtures/plain/` is a whole package built from python-pptx's default template;
`build.py` writes its master, tokens, kits and library index, and `office.py` its doc and
sheet templates from python-docx's and openpyxl's defaults.

## The personal packages

`packages/personal/` holds a second design package, two flavors of one design: `mocha/`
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

## Tests

```sh
python3 -m pytest -q
```

They need python-pptx, python-docx, openpyxl, PyYAML, lxml, Pillow, cairosvg and Pygments,
Charm's `freeze` for the code images, and pdftoppm, pdftotext and pdffonts (poppler); the
render tests need the builder. The test that proves a package font gets embedded also needs a folder with an
OFL font in `BROKKR_TEST_FONT_DIR`, and skips without one. With Nix:

```sh
nix shell nixpkgs#poppler-utils nixpkgs#charm-freeze -c nix shell --impure --expr \
  'let p = (builtins.getFlake "nixpkgs").legacyPackages.x86_64-linux; in p.python3.withPackages (ps: [
    ps.pytest ps.python-pptx ps.pyyaml ps.openpyxl ps.python-docx ps.lxml ps.pillow ps.cairosvg ps.pygments ])' \
  -c python3 -m pytest -q
```

## License

MIT
