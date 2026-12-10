# brokkr

Design generators that keep no design of their own. A *design package* holds the
master, the tokens, the kit decks and the pictograms; brokkr reads them through the
package's manifest `design.yaml` and builds from them.

It holds three generators: `deck`, a pptx deck from one `deck.yaml` on the package's
master, with the package's kit compositions, pictograms, code boxes and motion; `doc`, a
docx from one `doc.yaml` on the package's document template; and `sheet`, an xlsx from
one `sheet.yaml` on the package's sheet template. The presentation skill
(`skills/presentation/`) plans a deck and lints its story before the build.

## Use

```sh
python3 -m brokkr deck build  --package DIR deck.yaml out.pptx
python3 -m brokkr deck check  --package DIR out.pptx
python3 -m brokkr deck fields --package DIR KIT#SLIDE
python3 -m brokkr deck render --package DIR out.pptx out_dir/
python3 -m brokkr doc build   --package DIR doc.yaml out.docx      # and check, render
python3 -m brokkr sheet build --package DIR sheet.yaml out.xlsx    # and check, render
python3 skills/presentation/lint.py lint --package DIR deck.yaml
```

Without `--package`, brokkr takes `BROKKR_PACKAGE`, then the nearest directory above
its own copy that holds a `design.yaml` (for a package that vendors brokkr).

A code element (`code: true` in `deck.yaml`) takes `lang`, a Pygments lexer name, for
syntax colors from the package's `code.syntax`; `image: true` renders it with Charm's
`freeze` as a picture, the SVG embedded with a PNG fallback like a pictogram
(`lang: ansi` hands terminal output with its own colors over as it is).

`render` and the morph check run the ONLYOFFICE document builder in a container with
no network. `BROKKR_BUILDER_DIR` names the unpacked builder (default
`~/Work/onlyoffice-documentbuilder-10.0.0`), `BROKKR_IMAGE` the image it runs in
(default `docker.io/library/debian:stable-slim`).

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
| `layouts.types` | slide type to `{name, slots}`: the layout name and its placeholder idx, or `agenda` |
| `layouts.source_idx` | the placeholder idx a source line goes into |
| `layouts.chapter`, `layouts.agenda` | optional, each a list of layout names: the layouts that are chapter and agenda slides (default: the `chapter` and `agenda` types' own) |
| `roles.*` | `ink`, `accent`, `accent_soft`, `ground`, `on_ground` name token colors; `number_on_light`, `number_on_dark` name scheme colors of the master (`bg1`, `tx1`, `bg2`, `tx2`, `accent1` to `accent6`, `hlink`, `folHlink`) |
| `sizes.*` | `strip_pt`, `strip_muted_pct`, `display_number_pt`, `bullet_scale`, `cap_height`, `top_margin` |
| `code.*` | the code box: `font`, `em` (its advance per pt), and the roles of its `ground`, `text` and `key` |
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
| `env` | optional: defaults for the variables paths start at |

`tests/fixtures/plain/` is a whole package built from python-pptx's default template;
`build.py` writes its master, tokens, kits and library index, and `office.py` its doc and
sheet templates from python-docx's and openpyxl's defaults.

## Tests

```sh
python3 -m pytest -q
```

They need python-pptx, python-docx, openpyxl, PyYAML, lxml, Pillow, cairosvg and Pygments,
Charm's `freeze` for the code images, and pdftoppm (poppler); the render tests need the
builder. With Nix:

```sh
nix shell nixpkgs#poppler-utils nixpkgs#charm-freeze -c nix shell --impure --expr \
  'let p = (builtins.getFlake "nixpkgs").legacyPackages.x86_64-linux; in p.python3.withPackages (ps: [
    ps.pytest ps.python-pptx ps.pyyaml ps.openpyxl ps.python-docx ps.lxml ps.pillow ps.cairosvg ps.pygments ])' \
  -c python3 -m pytest -q
```

## License

MIT
