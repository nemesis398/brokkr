# Changelog

## 0.1.0

- The design package: `design.yaml` names every path, layout, color role, size, style
  and house rule; a missing key or file is refused by name.
- `deck`: build, check, fields and render a pptx deck on the package's master.
- The morph check and render run the document builder from `BROKKR_BUILDER_DIR` in
  `BROKKR_IMAGE`, with no network.
- `tests/fixtures/plain`: a package built from python-pptx's default template.
