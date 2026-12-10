"""The personal kit's compositions: one module per kind, found here and put in order.

A module in this folder (its name not starting with an underscore) defines

    def compositions(ctx) -> list[dict]

and returns one dict per composition, with these keys:

    name       unique, lower case with hyphens, for example "numbered-4-cards"
    title      what the library index shows, for example "Four numbered cards in a grid"
    tags       a list from TAGS below; the skill searches the index by them
    layout     the name of a layout of the master (a composition drawn on Title Only says "Title Only")
    kind       one of KINDS; the kit's order is kind, then count, then variant
    draw       draw(slide, ctx): adds the composition's shapes to the kit slide

and, optionally:

    count      how many parts it has (4 cards: 4); orders the compositions of one kind, default 0
    variant    orders the variants with the same count, default 0
    heading    the slide's title text, default "A <name> composition"
    placeholders  {idx: sample text} for layout placeholders the slide keeps, such as a side panel;
               every other placeholder but the title is removed, so a drawing sits on a clean slide
    hidden     True keeps the entry out of the skill's search, default False

`ctx` (built by build.py, one per flavor) holds the master's measures and the drawing helpers; see Ctx
in build.py. A module never imports build.py, it only uses ctx. A module's draw functions draw in the master's
scheme colors (bg1 ground, tx1 text, bg2 panel, tx2 muted text, accent1 to accent6), JetBrains Mono through the
theme, sizes from ctx's scale, inside ctx.M and ctx.M + ctx.CW, and below the title rule: y from 1800000
to 5750000, with the source line at 5850000 and the footer from 6380000. Shapes whose name starts with
Note, Sticker or Link are the kit's own and never come along to a deck.
"""
import importlib
import pkgutil

# The order of the kit: kinds in this order, then count, then variant, then name.
KINDS = ("basic", "title", "chapter", "quote", "numbered", "comparison", "table", "next-steps", "contact",
         "process", "timeline", "hierarchy", "architecture", "flow", "chart", "image-layout")

# The tags the library index may carry, the full list. The kinds are the kit kinds the presentation skill
# searches by.
TAGS = ("numbered-2", "numbered-3", "numbered-4", "numbered-5", "numbered-6", "numbered-7", "numbered-8",
        "comparison", "table", "next-steps", "contact", "process", "process-up-to-5", "process-6-plus",
        "timeline", "hierarchy", "architecture", "flow", "chart", "image-layout", "title", "chapter", "quote",
        "content")

REQUIRED = ("name", "title", "tags", "layout", "kind", "draw")
OPTIONAL = ("count", "variant", "heading", "placeholders", "hidden")


def _check(entry, module):
    where = f"compositions/{module}.py: {entry.get('name', entry)!r}"
    missing = [k for k in REQUIRED if k not in entry]
    extra = sorted(set(entry) - set(REQUIRED) - set(OPTIONAL))
    if missing or extra:
        raise ValueError(f"{where}: missing {missing}, unknown {extra}")
    if entry["kind"] not in KINDS:
        raise ValueError(f"{where}: kind {entry['kind']!r} is none of {KINDS}")
    bad = [t for t in entry["tags"] if t not in TAGS]
    if bad or not entry["tags"]:
        raise ValueError(f"{where}: tags {entry['tags']} must be a non-empty subset of the allowed list; bad: {bad}")
    if not callable(entry["draw"]):
        raise ValueError(f"{where}: draw is not callable")


def discover(ctx):
    """Every composition of every module here, in the kit's order. Names must be unique."""
    entries = []
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if not hasattr(module, "compositions"):
            raise ValueError(f"compositions/{info.name}.py has no compositions(ctx)")
        for entry in module.compositions(ctx):
            _check(entry, info.name)
            entries.append(dict(entry))
    names = [e["name"] for e in entries]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError(f"composition names must be unique; twice: {dup}")
    entries.sort(key=lambda e: (KINDS.index(e["kind"]), e.get("count", 0), e.get("variant", 0), e["name"]))
    return entries
