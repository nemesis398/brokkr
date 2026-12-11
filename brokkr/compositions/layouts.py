"""The compositions that are a master layout and nothing drawn: the title, chapter and quote variants (plain,
with an accent band, on a full accent ground) and the picture layouts. A deck takes one with `type:` or
`layout:` as the library entry's layout says; the picture is placed by hand, because brokkr does not fill a
picture placeholder and drops an empty one (the layout's tile stays behind it)."""


def _bare(slide, ctx):
    """Nothing to draw: the layout is the composition."""


def compositions(ctx):
    out = []
    # With an eyebrow in the package's style, the title and chapter layouts carry its placeholder: the kit shows it.
    style = getattr(ctx, "style", None)
    eyebrow = {16: "[Eyebrow]"} if style is not None and style.eyebrow is not None else {}

    def add(name, title, tag, layout, kind, variant, heading, placeholders, count=0):
        out.append(dict(name=name, title=title, tags=[tag], layout=layout, kind=kind, variant=variant, count=count,
                        heading=heading, placeholders=placeholders, draw=_bare))

    for v, (suffix, label, layout) in enumerate((("plain", "plain", "Title"), ("band", "on an accent band", "Title Band"),
                                                 ("accent", "on a full accent ground", "Title Accent")), 1):
        add(f"title-{suffix}", f"Title slide, {label}", "title", layout, "title", v, "A sample title",
            {1: "[Subtitle]"} | eyebrow)
    for v, (suffix, label, layout) in enumerate((("plain", "plain, with a stripe", "Chapter"),
                                                 ("band", "on an accent band", "Chapter Band"),
                                                 ("accent", "on a full accent ground", "Chapter Accent")), 1):
        add(f"chapter-{suffix}", f"Chapter slide, {label}", "chapter", layout, "chapter", v, "A sample chapter",
            {1: "[What the chapter covers]"} | eyebrow)
    for v, (suffix, label, layout) in enumerate((("plain", "plain", "Quote"), ("band", "with an accent band", "Quote Band"),
                                                 ("accent", "on a full accent ground", "Quote Accent")), 1):
        add(f"quote-{suffix}", f"Quote slide, {label}", "quote", layout, "quote", v, "A sample quote",
            {14: "[One sentence that carries the chapter]", 15: "[Who said it]"})
    for v, (name, title, layout, count, held) in enumerate((
            ("image-left", "A picture left, text right", "Image Left", 1, {1: "[Text beside the picture]"}),
            ("image-right", "A picture right, text left", "Image Right", 1, {1: "[Text beside the picture]"}),
            ("image-full", "A full-bleed picture with its title", "Image Full", 1, {}),
            ("image-caption", "A picture with a caption", "Image Caption", 1, {1: "[What the picture shows]"}),
            ("image-grid-2", "A grid of two pictures", "Image Grid 2", 2, {}),
            ("image-grid-3", "A grid of three pictures", "Image Grid 3", 3, {}),
            ("image-grid-4", "A grid of four pictures", "Image Grid 4", 4, {})), 1):
        add(name, title, "image-layout", layout, "image-layout", v, "[Claim title]", held, count=count)
    return out
