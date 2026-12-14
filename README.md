# brokkr

Presentations, documents and spreadsheets from simple text files, in the design of any company or person.

![A deck.yaml on the left, and the two slides it becomes on the right: a column chart and a process in four steps](docs/deck.webp)

## Why

A language model writes a good outline for a talk, and then puts it on slides that look like nobody's. A company has a template, and it has to be followed. So the design has to come from the template, and the model writes only the content.

That's why brokkr has no design of its own. A *design package* holds the master, the colors and fonts, a kit of slides and the pictograms. The text goes into a YAML file, and brokkr builds from both. A text that doesn't fit its box is refused, never made smaller.

## What it does

- **`deck`** builds a pptx from one `deck.yaml`, with the kit's compositions, pictograms, charts, pictures and code boxes.
- **`doc`** builds a docx, and **`sheet`** an xlsx, each on the package's own template.
- **`check`** names every place where a built file leaves its template, and `render` draws every page so you can look at it.
- **`artifact`** writes a deck as one HTML page, for a draft in the browser.
- **The smaller ones:** `palette` for the [diagram](https://github.com/nemesis398/diagram) skill, `icons` for web, Android and iOS, `signature` for a mail signature, and `design-system` for the whole design on one page.

The presentation skill in `skills/presentation/` plans a deck with you and checks its story before the build.

## The kit

![Six slides of the personal package, three in Mocha and three in Latte: pros and cons, a timeline, a loop, a hub, a table and a pyramid](docs/kit.webp)

My own package is in `packages/personal/`: 107 compositions in [Catppuccin](https://catppuccin.com), dark in `mocha/` and light in `latte/`. Use it as it is, or as the example for yours.

## Install

As a plugin for [Claude Code](https://claude.com/claude-code):

```text
/plugin marketplace add nemesis398/galdr
/plugin install brokkr@galdr
```

## Use

```sh
git clone https://github.com/nemesis398/brokkr.git
cd brokkr
python3 -m brokkr deck build  --package packages/personal/mocha deck.yaml out.pptx
python3 -m brokkr deck check  --package packages/personal/mocha out.pptx
python3 -m brokkr deck fields --package packages/personal/mocha personal#59
```

It needs Python with `python-pptx`, `python-docx`, `openpyxl`, `PyYAML`, `lxml`, `Pillow`, `cairosvg` and `Pygments`. `render` and `pdf` also need podman and the ONLYOFFICE Document Builder.

A whole `deck.yaml` with the first slide from the picture on top:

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

## Read on

- [The commands](docs/commands.md): every command and what it checks, charts and pictures in a deck.
- [The manifest](docs/manifest.md): every key of a package's `design.yaml`.
- [Packages](docs/packages.md): how the personal package is built, and how to give a package its own look.

## Tests

```sh
python3 -m pytest -q
```

They need `python-pptx`, `python-docx`, `openpyxl`, PyYAML, lxml, Pillow, cairosvg and Pygments,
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

[MIT](LICENSE)
