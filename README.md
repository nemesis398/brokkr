# brokkr

Design generators that keep no design of their own. A *design package* holds the
master, the tokens, the kit decks and the pictograms; brokkr reads them through the
package's manifest `design.yaml` and builds from them.

Today it holds one generator, `deck`: a pptx deck from one `deck.yaml`, on the
package's master, with the package's kit compositions, pictograms, code boxes and motion.

## Use

```sh
python3 -m brokkr deck build  --package DIR deck.yaml out.pptx
python3 -m brokkr deck check  --package DIR out.pptx
python3 -m brokkr deck fields --package DIR KIT#SLIDE
python3 -m brokkr deck render --package DIR out.pptx out_dir/
```

Without `--package`, brokkr takes `BROKKR_PACKAGE`, then the nearest directory above
its own copy that holds a `design.yaml` (for a package that vendors brokkr).

`render` and the morph check run the ONLYOFFICE document builder in a container with
no network. `BROKKR_BUILDER_DIR` names the unpacked builder (default
`~/Work/onlyoffice-documentbuilder-10.0.0`), `BROKKR_IMAGE` the image it runs in
(default `docker.io/library/debian:stable-slim`).

## The manifest

A missing key is refused by name when the package loads. Paths are relative to the
package root, or start at a variable (`$NAME/...`), whose default the `env` mapping gives.

| Key | Holds |
| --- | --- |
| `name` | the package's name |
| `paths.master`, `paths.tokens` | the master pptx and its tokens JSON |
| `paths.library_index`, `paths.pictograms_index` | the kit library index and the pictogram index |
| `paths.kits_dir` | a directory, or a list of them, holding the kit decks (`KIT.pptx`) |
| `layouts.types` | slide type to `{name, slots}`: the layout name and its placeholder idx, or `agenda` |
| `layouts.source_idx` | the placeholder idx a source line goes into |
| `layouts.chapter`, `layouts.agenda` | optional, each a list of layout names: the layouts that are chapter and agenda slides (default: the `chapter` and `agenda` types' own) |
| `roles.*` | `ink`, `accent`, `accent_soft`, `ground`, `on_ground` name token colors; `number_on_light`, `number_on_dark` name theme colors |
| `sizes.*` | `strip_pt`, `strip_muted_pct`, `display_number_pt`, `bullet_scale`, `cap_height`, `top_margin` |
| `code.*` | the code box: `font`, `em` (its advance per pt), and the roles of its `ground`, `text` and `key` |
| `styles.footer` | the footer, with `{title}` |
| `rules.max_elements`, `rules.modes` | the most elements on a slide; the deck modes |
| `rules.icon_source` | `library` (pictograms only) or `any` (an svg path is allowed too) |
| `rules.claim_end` | optional, read by the presentation lint, which is not in brokkr yet: the characters a claim may end with; `deck build` does not check it |
| `kits.furniture` | a list of the shape-name prefixes of kit furniture a composition leaves out |
| `env` | optional: defaults for the variables paths start at |

`tests/fixtures/plain/` is a whole package built from python-pptx's default template;
`build.py` writes its master, tokens, kits and library index.

## Tests

```sh
python3 -m pytest -q
```

They need python-pptx, PyYAML and pdftoppm (poppler); the render tests need the builder.

## License

MIT
