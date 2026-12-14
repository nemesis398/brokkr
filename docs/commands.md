# The commands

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

## A deck.yaml

`title`, `mode` (`inform` or `show`) and `slides` are required.

```yaml
title: One repository per project
mode: show
language: en
slides:
  - type: title-only
    claim: Builds grew in spring.
    library: personal#96
    elements: [Builds per week]
    chart:
      categories: [Jan, Feb, Mar, Apr]
      series:
        - {name: Builds, values: [12, 18, 15, 21]}
```

## What each command does

`deck artifact` writes the deck as one self-contained HTML page for drafting in a claude.ai
artifact: one 16:9 section per slide with the claim as its title, the elements as text with
their levels, a display number, code in the package's syntax colors, the source line and the
footer, arrow keys and a slide counter, and the speaker notes behind the `n` key. A kit
composition is drawn in the pptx, so the page shows its library render (the index's
`renders_dir` and the entry's `render`) with the filled texts listed beside it. The page loads
nothing: pictures are data URLs, and so are the fonts of `paths.fonts`, but only when the
manifest has `artifact: {embed_fonts: true}`. Without it the page names the families in its font
stack and embeds nothing, because a font's license may not allow passing the file on. A slide's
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
