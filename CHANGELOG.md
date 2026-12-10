# Changelog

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
