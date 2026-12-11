# Changelog

## 0.5.3 - 2026-12-11

- A date column's number format has its bare dots escaped (`DD.MM.YYYY` becomes `DD\.MM\.YYYY`; a quoted
  or already escaped dot, the dot of fractions of a second and a format with no date code stay). Since
  0.5.2 the Document Builder, converting in the sheet's locale, read the bare dot as a decimal separator
  and printed 17.01.2027 as "17,01,2027" in the PDF of a German sheet. The package's templates are
  unchanged; an English sheet read the dots correctly before and still does.

## 0.5.2 - 2026-12-11

- `sheet build` prints every worksheet one page wide and as many pages tall as it takes, on the
  orientation and paper size of the template's first sheet; a wide table is no longer cut across pages.
- `sheet pdf` and `sheet render` hold every worksheet, not the first only.
- The figures follow the sheet's language: a figure column's number format names the sheet's locale
  (`[$-407]` for German, `[$-409]` for English) unless the package's format starts with a locale of its
  own (`[$-809]`, or a currency in one, `[$€-407]`), and the Document Builder converts in the workbook's
  language: a regional tag in its language's (en-GB in English), a workbook that names none in the
  package's default, one in a language brokkr does not know in the converter's own. A euro cell of a German sheet shows "1.750,00 €" in LibreOffice and
  the builder's PDF, as in Excel on a German system.
- A figure column without a set width is as wide as its widest figure as its number format shows it
  (decimals, thousands separators, minus, percent and the texts around it), the header and the bold total
  among them, plus 3, held to 10 to 60 characters; a 4-digit euro total no longer prints as "####".
- `builder_pdf`, `write_pdf` and `render_pages` take more x2t task elements as `params`.

## 0.5.1 - 2026-12-11

- `Flavor.logo` takes a `Logo` (an image for light grounds, one for accent or dark grounds, a width in
  EMU). The master and every layout carry it top right inside the margin, in the image of the ground
  under it, and every text placeholder that would run under it ends left of it. A logo that reaches
  below the title rule or the top of a band on any layout, or that leaves a text placeholder it cuts
  less than half its width, is refused, naming the layout and the limit. Both images are read: one that is
  no image, or two more than 1 % apart in aspect, is refused.
- `Spec.layouts`: a package's own layouts (`Layout`: a name, the flavor's ground or the accent, which
  furniture, the footer and number color as a theme slot or palette color) follow brokkr's in the master
  and in `design.yaml`'s `layouts.types`, with no slots. This replaces wrapping `master.layouts`.
- On the accent the logo's image follows the text written there (`bg1`): `on_dark` in a light flavor,
  `on_light` in a dark one.
- `ctx.logo(on="accent")` draws the logo in the master's spot, for a kit drawing that covers the slide;
  `on="light"` and `on="dark"` pick the image for a photo.
- `deck build` draws the logo, in its `on_dark` image, on top of a slide's picture that reaches the
  logo's spot (Image Right, Image Full).
- `deck check` refuses a text that wraps in its pill (a tag, chip or badge drawn fully rounded, which
  the builder marks; never a card or a panel rounded as far).
- Without a logo and layouts of its own, a package builds byte for byte as with 0.5.0.

## 0.5.0 - 2026-12-11

- A package's own look, all optional: `Spec.style` takes a `Style` (`brokkr/builder/style.py`) with
  rounded cards and panels, a `Shadow` under every card, a card fill and border, pill badges, tags and
  chips, an `Eyebrow` above the titles and a `Script` subtitle in the display font, refused below 24 pt.
  Every shared composition draws its cards, panels, bars, badges and tags through the new `ctx.card`,
  `ctx.panel`, `ctx.bar`, `ctx.badge` and `ctx.tag`; `ctx.eyebrow` and `ctx.script` draw an eyebrow and a
  script line. A style color is a theme slot or a color of the flavor's palette, resolved per flavor.
- With an eyebrow in the style, the master's title and chapter layouts carry an eyebrow placeholder,
  `design.yaml` names it as `layouts.eyebrow_idx`, and a slide fills it with the new one-line key
  `eyebrow:`. The eyebrow is no element and takes no slot.
- `Spec.compositions`: a package's own composition modules join the kit and the library after the shared
  ones and pass the same `deck check`; a name clash with a shared composition is refused.
- The doc template gains the optional page roles `header_band` (with `Flavor.mark` on it), `eyebrow`,
  `script` (at `TypeScale.page_script`), `table_head` and `table_border`; the sheet template takes
  `table_head` for its head row. Each may name a palette color.
- Without a style and compositions of its own, a package builds byte for byte as with 0.4.2.

## 0.4.2 - 2026-12-10

- `deck artifact` and `design-system` expand a `~` in the library index's `renders_dir`, in a render
  entry and in a pictogram index's `file`, as `paths:` always did; before, a package whose
  `renders_dir` began with `~` failed on every kit slide. The other manifest paths (`paths.*`, the
  signature templates, `paths.css`, `paths.fonts`) already went through the same expansion.
- `design-system --sample N` draws at most N library renders per tag (and per layout), the ones with a
  render first in library order, and names the compositions it leaves out under the tag. A library of
  hundreds of megabytes of renders now makes a page of a few. Without it the page is as before.
- `doc pdf` and `sheet pdf` demand the fonts the built file's styles name, not the ones the tokens name:
  a docx's fonts are those of the styles its body uses (the document defaults, a style by its `basedOn`
  chain, a run's own font, a theme slot resolved through the document's theme), an xlsx's those of the cell
  formats of the cells that hold a value. So a package's templates made by hand, in a font of their own,
  pass, and a font a template sets but the document never uses is not demanded. A file that names no font,
  or cannot be read, is checked as in 0.4.1 (the tokens' heading and body font, or every font they name).
  `deck pdf` still demands every font the tokens name.
- The same check reads more and misses less. A docx's headers and footers (those its sections reference),
  footnotes and endnotes are read through the relationships, so a main part named `document2.xml` works;
  a table style counts with the fonts of its conditions; an xlsx's rich-text runs, shared or inline, count.
  A style or cell format in use that resolves to no font (only an `eastAsia` font, a font without a name,
  a missing font id, no default paragraph style and no document default) no longer drops out while another
  font is found: the file falls back to the tokens' fonts. A part that is malformed, or an `rFonts` directly
  under a part's root, gives the fallback instead of a traceback.
- `design-system --sample N` counts a composition once per tag when its entry lists the tag twice; before,
  the sample drew nothing of it and still said it showed one.

## 0.4.1 - 2026-12-10

- `doc pdf` demands only the heading and body font (the theme's `major` and `minor` fonts) and
  `sheet pdf` only the body font (`minor`), the fonts their templates set, not every font the tokens
  name, so a package with a display font that a document never sets can pass. This holds when
  `theme.fonts` is a mapping with `major` or `minor`; a name, a list, a mapping without them and
  fonts named only in the top-level `fonts` still demand every font, as in 0.4.0. `deck pdf` still
  demands every font the tokens name.

## 0.4.0 - 2026-12-10

- `deck artifact` draws a slide title in the color of the master's title style (a new `--title` custom
  property from its `titleStyle`, `tx1` unless a flavor sets `title_slot`), not always the `ink` role.
- `brokkr/builder/` and `brokkr/compositions/`: the builder that made the personal package, its
  master of twenty-four layouts, its kit of compositions, the doc and sheet templates, the font copy
  and the renders, moved into brokkr, so a vendored brokkr carries them. A package describes itself
  in a `builder.Spec` (name, title, `Fonts` with heading, body, an optional display font for the
  title layouts' script line and an optional code font, a `TypeScale`, an optional `char_em`, and
  its `Flavor`s, each with its theme colors by place and its page colors by role) and calls
  `builder.build(spec, dest)`. `packages/personal/build.py` is now such a caller, and its output is
  byte-identical. The test fixture `tests/fixtures/serif/` is a second one, in a proportional serif.
- The manifest's `code.em` is optional: a package gives it for fixed-width code type, and without it
  `deck` measures a code box like any text instead of counting its characters. The builder writes it
  from `Fonts.code_em`, which a code font requires, or from `char_em` when the code falls back to a
  fixed-width body font; a proportional body font gets none.
- `builder.Fonts.cap_height`: the body font's cap height, which the builder's default `design.yaml`
  writes as `sizes.cap_height` and needs; it no longer assumes 0.73.
- `builder.Flavor.title_slot`: the theme slot the master's title style takes, so every slide title
  on the ground is set in it (a title on an accent band or ground stays `bg1`). Default `tx1`, as
  before.
- `builder.Flavor.page` takes two optional roles for the doc template: `heading` colors all three
  heading levels (without it they stay `accent`, `text` and `secondary`), and `title_rule` draws a
  rule under the title (without it there is none).
- `builder.Spec.check` refuses a type scale whose body sizes grow with the level or go below the
  caption. The kit's fixed line heights (the table's heading and rows, the panels of four's heading
  and lines) take the larger of the line and the type, so a larger scale never sets glyphs taller
  than their line; the personal package's output is unchanged.

## 0.3.0 - 2026-12-10

- `packages/personal/`: the personal design package in two flavors, `mocha/` (`personal-mocha`, dark)
  and `latte/` (`personal-latte`, light), both written from one source by `build.py`. Each has a
  master, a kit of 107 compositions with a render of each, doc and sheet templates, tokens,
  `design.yaml`, JetBrains Mono (OFL) and a mail signature. Decks take `personal-mocha`, documents
  and sheets `personal-latte`, unless the other is named. `build.py [DEST] [--fonts DIR]` writes
  them (`JETBRAINS_MONO_DIR` when no `--fonts`), `--renders` draws the renders. A build that fails
  leaves the committed flavors as they were: it checks the fonts and the libraries first and swaps
  each flavor in when it is whole.
- `sheet`: a sheet template whose first sheet gives every column a style (a dark flavor's ground)
  passes that ground on, so the used columns and every column after them stay dark, not white.
- The manifest gains `artifact.embed_fonts`, optional. `deck artifact` and `design-system` embed the
  fonts of `paths.fonts` only when it is `true`; otherwise the page names the families in its font
  stack and embeds nothing, because a font's licence may not allow passing the file on. The personal
  packages set it, since JetBrains Mono is OFL.
- `deck artifact` shows a slide's `picture:` as a data URL and its `chart:` as a table of its data
  beside the render. Before, both were left out.
- `deck artifact` and `design-system` refuse a color that is not `#RRGGBB` in the tokens, in one line
  that names the key. Before, a color could close the page's `<style>` element and load from outside.
- `paths.css` may hold no backslash at all (a CSS escape such as `u\72l(` or `@\69mport` could load something, so even a harmless one is refused), no `image-set(` and no `src(`.
- One-line errors, not tracebacks: a signature template that is not UTF-8 text, a tokens style that is
  not a number, an output path that is a folder, and `--package` as the last argument of the morph check.
- `deck.yaml`: a slide gains `chart:` (`categories`, `series` of `name` and `values`, and
  `name` for a slide with more than one chart), which replaces the data of the chart its kit
  composition brought, in the XML cache and the embedded workbook; type and colors stay, the
  values take the number format of the kit's first series, and a series added takes the look
  of the kit's last one. A chart linked to an outside workbook is refused. A copied chart is
  now python-pptx's chart part, not a plain part.
- `deck.yaml`: a slide gains `picture:`, a PNG, JPEG or SVG path relative to `deck.yaml`
  (or `path` and `slot` for a layout with more than one picture placeholder), which fills the
  layout's picture placeholder, cropped to fill without distortion.
- `deck artifact DECK.yaml OUT.html` writes the deck as one self-contained HTML page for a
  claude.ai artifact, with arrow keys, a slide counter, speaker notes behind `n`, code in the
  package's syntax colors and a kit composition as its library render beside its filled texts.
  `design-system OUT.html` writes the package's design system the same way. Colors, roles and
  fonts are CSS custom properties from the package's tokens; the manifest gains `paths.css`,
  optional, for a CSS file that follows them.
- `render` and `pdf` no longer carry the "Unregistered Version" stamp: they convert with the
  builder release's `x2t` instead of `docbuilder`, which stamps every file it saves.
  `docbuilder` still builds the font cache, in the same container run. A failed run is one
  line that names its step: the container, the font cache or `x2t`. The morph check keeps
  `docbuilder` and its stamp; it is a probe only.
- The manifest gains `sizes.char_em`, optional: one em width for every character and for the gap
  between words in the fit estimate, for a package whose type is fixed-width (`0.6`). Without
  it the estimate is unchanged.
- The manifest gains `paths.fonts`: a font folder or a list of them, mounted read-only into
  every Document Builder call (`render`, `pdf`, the morph check) and handed over with
  `--fonts-dir`, so the PDF embeds the package's fonts; a missing folder is refused by name.
- `pdf`: a font whose name holds a space (`JetBrains Mono`) now counts as embedded; the check
  read the name only up to the first space.

## 0.2.0 - 2026-12-10

- `deck pdf`, `doc pdf` and `sheet pdf`: a PDF (a deck: one page per slide) with the tokens'
  fonts embedded.
- `palette`: the manifest's `diagram:` section as the flat JSON profile the diagram
  skill reads.
- `icons`: web, PWA, Android and iOS icon sets from one square SVG or PNG, every file
  checked against the size it states, the iOS images without alpha.
- `signature`: a mail signature from the package's HTML and text templates and a person
  file, checked for a dark-mode rule, inline styles, allowed addresses, width, contrast
  of every text against its background, and a text twin that holds what the HTML shows.
- The manifest gains the `diagram:` and `signature:` sections.

## 0.1.0 - 2026-12-10

- The design package: `design.yaml` names every path, layout, color role, size, style
  and house rule; a missing key or file is refused by name.
- `deck`: build, check, fields and render a pptx deck on the package's master, with
  kit compositions, pictograms, code boxes with syntax colors or as `freeze` images,
  and motion.
- `doc`: build, check and render a docx on the package's document template.
- `sheet`: build, check and render an xlsx on the package's sheet template.
- The presentation skill: plans a deck and lints its story before the build.
- Malformed input (a source that is no YAML or UTF-8 text, a file that is no pptx, a
  manifest or tokens file of the wrong shape) is refused in one line, not a traceback.
- The morph check and render run the document builder from `BROKKR_BUILDER_DIR` in
  `BROKKR_IMAGE`, with no network.
- `tests/fixtures/plain`: a package built from python-pptx's default template.
