# Changelog

## Unreleased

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
