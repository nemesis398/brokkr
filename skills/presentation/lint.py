#!/usr/bin/env python3
"""Content rules for a deck.yaml that brokkr's deck builder does not check.

The builder guards the template (layouts, sizes, colors, the package's element limit,
fit). This guards the story, with the house rules the design package gives under
`rules` in its design.yaml: a claim title ends with one of `rules.claim_end`; a chapter
slide repeats an agenda item word for word (`rules.chapter_is_agenda_item`); one claim
per title; no composition twice in a row or more than three times; not most slides as one
text object; and, per deck language (`rules.language`), the pronouns a reader cannot
resolve. The layouts in `rules.named_layouts` carry a name, not a claim.

A composition is the shape of the placeholders a slide fills, not the layout's name:
two layouts with the same geometry are one composition. A slide on a layout without
content placeholders (or of type `title-only` on the kit's own layout, which then
fills the kit's placeholders, such as its dark panel, with `slot`) that names a `library:`
kit slide is that kit's composition:
the builder copies the kit's drawing and fills its text fields from the elements, so such a
slide without elements would render blank and is an error. So is any content slide with
no elements at all: a title over an empty body.

The lively keys (`icon`, `code`, `emphasis`, `click`, and on a code element `lang` and
`image`) are the builder's to check; a code element is not prose, so its text is not read
for pronouns.

  python3 skills/presentation/lint.py lint [--package DIR] DECK.yaml

Without --package it takes BROKKR_PACKAGE, then the package brokkr is vendored into.
Exit 1 when an error is found, 0 when only warnings are left. Read every warning.
"""
import re
import sys
from collections import Counter
from pathlib import Path


def _find_brokkr():
    """The brokkr beside this file (the copy it ships with, vendored or not), else an importable one."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "brokkr" / "package.py").is_file():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            break
    try:
        from brokkr import deck
    except ImportError:
        sys.exit("lint.py: brokkr not found above this file nor importable")
    return deck


deckpy = _find_brokkr()

SECOND_SENTENCE = re.compile(r"[.!?]\s+\S")
ORDINAL = r"\b\d+\.(?=\s)"  # "3. Dezember": a number with a full stop, in a language that writes ordinals so
EMU_GRID = 45720  # 0.05 in: geometry that differs by less is the same shape
NOT_CONTENT = {"title", "ctrTitle", "ftr", "sldNum", "dt"}
PICTURE_AREA = 2_000_000  # EMU wide: a picture placeholder this wide is content, not a logo
DEVICES = ("a slide that is one sentence, numbered badges, a figure, or a kit composition "
           "from the library built as title-only")
# Keys of a code element the deck builder may not know yet; the lint checks them itself then.
CODE_KEYS = ("lang", "image")


def _rule(key, default=None):
    return deckpy.package().get(f"rules.{key}", default)


def _language(lang):
    """(pronoun pattern or None, abbreviation pattern or None) of a deck language."""
    spec = (_rule("language") or {}).get(lang) or {}
    words = [re.escape(w) for w in spec.get("pronouns", [])]
    any_case = [re.escape(w) for w in spec.get("pronouns_any_case", [])]
    if any_case:
        words.append(f"(?i:{'|'.join(any_case)})")
    pronouns = re.compile(rf"\b({'|'.join(words)})\b") if words else None
    forms = [r"\s?".join(re.escape(part) for part in a.split()) for a in spec.get("abbreviations", [])]
    forms = [rf"\b{f}" if f[0].isalnum() else f for f in forms] + ([ORDINAL] if spec.get("ordinals") else [])
    return pronouns, re.compile("|".join(forms)) if forms else None


def _code_keys(data):
    """Check and drop the code element keys the builder does not know yet; the findings."""
    found = []
    unknown = [k for k in CODE_KEYS if k not in deckpy.ELEMENT_KEYS]
    slides = data.get("slides") if isinstance(data, dict) else None
    for n, s in enumerate(slides if isinstance(slides, list) else [], 1):
        elements = s.get("elements") if isinstance(s, dict) else None
        for i, el in enumerate(elements if isinstance(elements, list) else [], 1):
            if not isinstance(el, dict) or not any(k in el for k in unknown):
                continue
            where = f"slide {n}, element {i}"
            if el.get("code") is not True:
                found.append(("error", f"{where}: {' and '.join(k for k in unknown if k in el)} belong on a code "
                                       f"element (code: true)"))
            if "lang" in unknown and "lang" in el and not _is_lexer(el["lang"]):
                found.append(("error", f"{where}: lang {el['lang']!r} is not a Pygments lexer name"))
            if "image" in unknown and "image" in el and not isinstance(el["image"], bool):
                found.append(("error", f"{where}: image is true or false"))
            for k in unknown:
                el.pop(k, None)
    return found


def _is_lexer(name):
    if not isinstance(name, str) or not name.strip():
        return False
    try:
        from pygments.lexers import get_lexer_by_name
        from pygments.util import ClassNotFound
    except ImportError:
        return True  # no Pygments here to ask; the builder checks the name
    try:
        get_lexer_by_name(name)
    except ClassNotFound:
        return False
    return True


def _shape(p):
    return tuple(round(p[k] / EMU_GRID) for k in ("x", "y", "cx", "cy"))


def _layout(name):
    return next(l for l in deckpy.tokens()["layouts"] if l["name"] == name)


def composition(s):
    """(composition key, text objects) for a validated slide; text objects is None for a kit slide."""
    layout = _layout(s["layout"])
    phs = [p for p in layout["placeholders"]
           if p["type"] not in NOT_CONTENT and p["idx"] != str(deckpy._source_idx())]
    texts = sorted((p for p in phs if p["type"] != "pic"), key=lambda p: (p["y"], p["x"]))
    if s["slots"] is not None:
        by_idx = {p["idx"]: p for p in texts}
        texts = [by_idx[str(i)] for i in s["slots"] if str(i) in by_idx]
    if s["library"] and (not texts or s["type"] == "title-only"):  # deck.py copies the kit's drawing
        return ("kit", s["library"]), None
    filled = sorted({el["slot"] for el in s["elements"]})
    used = [texts[i - 1] for i in filled if i <= len(texts)]
    pics = [p for p in phs if p["type"] == "pic"]
    return tuple(sorted(_shape(p) for p in used + pics)), len(used)


def lint(path: Path) -> list:
    """Return (level, message) pairs; level is 'error', 'warning' or 'info'."""
    try:
        data = deckpy.load_yaml(Path(path).read_text(encoding="utf-8"))
        found = _code_keys(data)
        d = deckpy.validate(data)
    except deckpy.DeckError as e:
        return [("error", str(e))]
    ends = tuple(_rule("claim_end") or "")
    named_layouts = set(_rule("named_layouts") or [])
    chapters, agendas, quotes = (deckpy._layouts_of(k) for k in ("chapter", "agenda", "quote"))
    pronouns, abbreviation = _language(d["language"])
    agenda = {el["text"] for s in d["slides"] if s["layout"] in agendas for el in s["elements"]}
    previous, run, longest, shapes, layouts, singles, content = None, 0, 0, Counter(), {}, 0, 0
    for n, s in enumerate(d["slides"], 1):
        where, claim, layout = f"slide {n}", (s["claim"] or "").strip(), s["layout"]
        named = layout in named_layouts
        if claim and not named:
            if ends and not claim.endswith(ends):
                found.append(("error", f"{where}: the claim title does not end with a full stop "
                                       f"(or one of {' '.join(ends)}): {claim!r}"))
            if SECOND_SENTENCE.search(abbreviation.sub("", claim) if abbreviation else claim):
                found.append(("warning", f"{where}: the claim holds more than one sentence; one message per view"))
        if layout in quotes and sum(el["slot"] == 1 for el in s["elements"]) > 1:
            found.append(("error", f"{where}: the quote's first placeholder holds one sentence; give the second "
                                   f"line slot 2"))
        if any(p["type"] == "pic" and p["cx"] >= PICTURE_AREA for p in _layout(layout)["placeholders"]):
            found.append(("warning", f"{where}: layout {layout!r} has a picture area the builder cannot fill, so it "
                                     f"renders empty; build the view as a kit composition, or place the picture "
                                     f"by hand before the deck goes out and list it in the handover"))
        if _rule("chapter_is_agenda_item", False) and layout in chapters and agenda and claim not in agenda:
            found.append(("error", f"{where}: the chapter {claim!r} is not an agenda item word for word"))
        if named:
            previous = None
        else:
            key, texts = composition(s)
            if not s["elements"]:
                if texts is None:
                    found.append(("error", f"{where}: the kit composition {s['library']} has no elements, so it "
                                           f"would render blank; give one element per text field "
                                           f"(python3 -m brokkr deck fields {s['library']})"))
                else:
                    found.append(("error", f"{where}: no elements, a title over an empty body; build the view as a "
                                           f"kit composition (library) or a slide that is one sentence (quote)"))
            content += 1
            singles += texts == 1
            shapes[key] += 1
            layouts.setdefault(key, layout)
            run = run + 1 if key == previous else 1
            longest = max(longest, run)
            if key == previous:
                found.append(("warning", f"{where}: the same composition as the slide before ({layout!r}) "
                                         f"twice in a row; change it: {DEVICES}"))
            previous = key
        if pronouns:
            lines = [claim] + [el["text"] for el in s["elements"] if not el["code"]] + [d for el in s["elements"] for d in el["detail"]]
            for word in sorted({m.group(1).lower() for line in lines for m in pronouns.finditer(line)}):
                found.append(("warning", f"{where}: {word!r} on the slide; does its antecedent stand on this slide?"))
    for key, k in shapes.items():
        if k > 3:
            found.append(("warning", f"deck: the composition of layout {layouts[key]!r} used {k} times; at most three"))
    if content and singles * 2 > content:
        found.append(("warning", f"deck: {singles} of {content} content slides carry one text object, a list "
                                 f"pretending to be a structure; give a view with parts three to six: {DEVICES}"))
    found.append(("info", f"deck: {content} content slides, {len(shapes)} compositions, longest run {longest}; "
                          f"one text object on {singles}"))
    return found


def main(argv) -> int:
    argv = list(argv)
    package = None
    if "--package" in argv:
        i = argv.index("--package")
        package = argv[i + 1] if i + 1 < len(argv) else None
        del argv[i:i + 2]
        if package is None:
            argv = []
    if len(argv) != 2 or argv[0] != "lint":
        print(__doc__, file=sys.stderr)
        return 2
    try:
        if package is not None or deckpy._PACKAGE is None:
            deckpy.use(deckpy.discover(package))
    except deckpy.PackageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    found = lint(Path(argv[1]))
    for level, message in found:
        print(f"{level}: {message}")
    print(f"{sum(l == 'error' for l, _ in found)} errors, {sum(l == 'warning' for l, _ in found)} warnings")
    return 1 if any(l == "error" for l, _ in found) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
