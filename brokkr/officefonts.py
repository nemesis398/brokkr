"""The fonts a built docx or xlsx names, read from its styles.

A document's PDF has to embed the fonts the file sets, and a hand-made template sets its own, not the ones
the tokens name. A docx names its fonts in its styles part (the document defaults, and each style by its
`rFonts`, a theme slot resolved through the theme part) and in the runs of its parts: the main part (which
`_rels/.rels` names, so `document2.xml` works), the headers and footers its sections reference, and its
footnotes and endnotes, all found through the relationships. Only the styles those parts use count: a
paragraph style by its `basedOn` chain and then the document defaults, a character style by its chain, a
table style by its chain and the `rFonts` of its `tblStylePr` conditions. An xlsx names them in its styles
part: the font of each cell format a cell with a value uses, plus the `rFont` of the rich runs of the shared
and inline strings those cells hold.

The rule is that a miss is never waved through: the list is either every font the file renders with, or
empty, never a part of them. A file that cannot be read, that names no font, that names a part it does not
hold, in which a style or cell format in use resolves to no font, or in which a theme slot set on a run or
style cannot be resolved, gives an empty list: the caller then falls back to the tokens' fonts, so nothing is
waved through that was not read.

Deliberate omissions: only the latin slot counts (`ascii`, with a theme slot before it; `hAnsi` only when
`ascii` is absent), `eastAsia` and `cs` are ignored because LibreOffice sets Western text in the `ascii`
font; the fonts of list numbering and of `w:sym` are not read; the default paragraph style is always
demanded, even for a document whose body has no paragraph without a style of its own.
"""
import posixpath
import re
import zipfile

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
BODY_PARTS = re.compile(r"word/(document|header|footer|footnotes|endnotes)\d*\.xml")  # when no relationships name them
SHEET_PARTS = re.compile(r"xl/worksheets/[^/]+\.xml")


class Unread(Exception):
    """Something the file names that cannot be read: the result would be a part of its fonts, so it is []."""


def _xml(z, name):
    try:
        return etree.fromstring(z.read(name), etree.XMLParser(resolve_entities=False, no_network=True))
    except KeyError:
        return None


def _named(z, name):
    """The part `name`, which the file names, so it has to be there."""
    root = _xml(z, name)
    if root is None:
        raise Unread(f"{name} is named but not in the file")
    return root


def _rels(z, part):
    """[(id, kind, path)] of the internal relationships of `part`; kind is the last word of the type URI."""
    folder, _, name = part.rpartition("/")
    root = _xml(z, posixpath.join(folder, "_rels", name + ".rels"))
    out = []
    for rel in root.iter(f"{REL}Relationship") if root is not None else ():
        target = rel.get("Target")
        if not target:
            raise Unread(f"a relationship of {part or 'the package'} has no target")
        if rel.get("TargetMode") != "External":
            path = target.lstrip("/") if target.startswith("/") else posixpath.join(folder, target)
            out.append((rel.get("Id"), (rel.get("Type") or "").rsplit("/", 1)[-1], posixpath.normpath(path)))
    return out


def _main(z, default):
    """The package's main part: the one `_rels/.rels` names as the office document, else `default`."""
    return next((p for _, kind, p in _rels(z, "") if kind == "officeDocument"), default)


def _theme(z, rels):
    """{"major": name, "minor": name} of the document theme's latin fonts."""
    found = {}
    names = [p for _, kind, p in rels if kind == "theme"] or [n for n in z.namelist()
                                                              if re.fullmatch(r"word/theme/[^/]+\.xml", n)]
    for name in names:
        root = _xml(z, name)
        for side in ("major", "minor"):
            latin = root.find(f".//{A}{side}Font/{A}latin") if root is not None else None
            if latin is not None and latin.get("typeface"):
                found.setdefault(side, latin.get("typeface"))
    return found


def _font(rfonts, theme):
    """The latin font an `rFonts` names: its theme slot when it has one, else the font itself; None when it
    sets no latin font, and Unread when it sets a theme slot the theme does not resolve and no font beside it."""
    if rfonts is None:
        return None
    for attr in ("ascii", "hAnsi"):
        slot = rfonts.get(f"{W}{attr}Theme")
        if slot and (themed := theme.get("major" if slot.startswith("major") else "minor")):
            return themed
        if rfonts.get(f"{W}{attr}"):
            return rfonts.get(f"{W}{attr}")
        if slot:
            raise Unread(f"the theme slot {slot} resolves to no font")
    return None


def _docx(z):
    main = _main(z, "word/document.xml")
    body = _xml(z, main)
    if body is None:
        return []
    rels = _rels(z, main)
    by_id = {i: (kind, path) for i, kind, path in rels}
    names = [main] + [p for _, kind, p in rels if kind in ("footnotes", "endnotes")]
    for ref in body.iter(f"{W}headerReference", f"{W}footerReference"):  # the headers and footers in use
        if by_id.get(ref.get(f"{R}id")) is None:
            return []  # a reference that leads nowhere: not read, so not waved through
        names.append(by_id[ref.get(f"{R}id")][1])
    if not rels:
        names = [n for n in z.namelist() if BODY_PARTS.fullmatch(n)]
    parts = [body if n == main else _named(z, n) for n in dict.fromkeys(names)]
    styles = _xml(z, next((p for _, kind, p in rels if kind == "styles"), "word/styles.xml"))
    if styles is None:
        return []
    theme = _theme(z, rels)
    by_style = {s.get(f"{W}styleId"): s for s in styles.iter(f"{W}style")}

    def chain(style_id):
        seen = set()
        while style_id in by_style and style_id not in seen:
            seen.add(style_id)
            yield by_style[style_id]
            based = by_style[style_id].find(f"{W}basedOn")
            style_id = based.get(f"{W}val") if based is not None else None

    def named(style_id):
        """The font a style sets itself, or the first of its `basedOn` chain that does; None when none does."""
        return next((f for s in chain(style_id) if (f := _font(s.find(f"{W}rPr/{W}rFonts"), theme))), None)

    def table(style_id):
        """The fonts of a table style: its own, and each condition's (`firstRow` ...), the nearest style winning."""
        found = {}
        for s in chain(style_id):
            for cond in s.findall(f"{W}tblStylePr"):
                if font := _font(cond.find(f"{W}rPr/{W}rFonts"), theme):
                    found.setdefault(cond.get(f"{W}type"), font)
        return set(found.values()) | {named(style_id)}

    defaults = _font(styles.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr/{W}rFonts"), theme)
    paragraph = {s.get(f"{W}styleId") for s in by_style.values()
                 if s.get(f"{W}type") == "paragraph" and s.get(f"{W}default") in ("1", "true", "on")}
    paragraph = paragraph or {None}  # no default paragraph style: the document defaults stand for it
    character, tables, found = set(), set(), set()
    for root in parts:
        paragraph |= {e.get(f"{W}val") for e in root.iter(f"{W}pStyle")}
        character |= {e.get(f"{W}val") for e in root.iter(f"{W}rStyle")}
        tables |= {e.get(f"{W}val") for e in root.iter(f"{W}tblStyle")}
        for rfonts in root.iter(f"{W}rFonts"):
            run = rfonts.getparent().getparent() if rfonts.getparent() is not None else None
            if run is not None and run.tag == f"{W}r":  # a run's own font, not a paragraph mark's
                found.add(_font(rfonts, theme))
    for style_id in paragraph:
        if not (font := named(style_id) or defaults):
            return []  # a paragraph style in use that resolves to no font: the file is not read through
        found.add(font)
    for style_id in tables:
        found |= table(style_id)
    found |= {named(i) for i in character}
    return sorted(f for f in found if f)


def _xlsx(z):
    main = _main(z, "xl/workbook.xml")
    rels = _rels(z, main)
    first = lambda kind, default: next((p for _, k, p in rels if k == kind), default)  # noqa: E731
    styles = _xml(z, first("styles", "xl/styles.xml"))
    if styles is None:
        return []
    strings = _xml(z, first("sharedStrings", "xl/sharedStrings.xml"))
    shared = strings.findall(f"{S}si") if strings is not None else []
    sheets = [p for _, k, p in rels if k == "worksheet"] or [n for n in z.namelist() if SHEET_PARTS.fullmatch(n)]
    fonts = [f.find(f"{S}name") for f in styles.findall(f"{S}fonts/{S}font")]
    xfs = styles.findall(f"{S}cellXfs/{S}xf")
    used, found = set(), set()
    for sheet in (_named(z, n) for n in sheets):
        for cell in sheet.iter(f"{S}c"):
            if not any(cell.find(f"{S}{tag}") is not None for tag in ("v", "is", "f")):
                continue
            used.add(cell.get("s") or "0")
            rich = cell.find(f"{S}is")
            if cell.get("t") == "s":
                value = cell.findtext(f"{S}v")
                if value is None or not value.strip().isdigit() or int(value) >= len(shared):
                    return []  # a shared string that is not there: its runs cannot be read
                rich = shared[int(value)]
            for rfont in rich.iter(f"{S}rFont") if rich is not None else ():
                if not rfont.get("val"):
                    return []  # a run font without a name: the run's font is not known
                found.add(rfont.get("val"))
    for s in used:
        try:
            xf, font = int(s), int(xfs[int(s)].get("fontId", 0))
            if xf < 0 or font < 0:  # a negative index would name another format or font, not none
                raise IndexError(xf, font)
            name = fonts[font]
        except (IndexError, ValueError):
            return []  # a cell format, or the font it points at, that does not exist
        if name is None or not name.get("val"):
            return []  # a font without a name: the cell's font is not known
        found.add(name.get("val"))
    return sorted(f for f in found if f)


def _read(reader, path):
    try:
        with zipfile.ZipFile(path) as z:
            return reader(z)
    except Exception:  # noqa: BLE001  any file that cannot be read through is the fallback's, never a traceback
        return []


def docx_fonts(path):
    """The fonts the styles of a docx name for what its parts use, sorted; [] when none can be read."""
    return _read(_docx, path)


def xlsx_fonts(path):
    """The fonts of the cell formats the cells with a value use in an xlsx, sorted; [] when none can be read."""
    return _read(_xlsx, path)


def office_fonts(path, fmt):
    """The fonts the styles of the docx or xlsx at `path` name, [] for any other format or nothing readable."""
    return {"docx": docx_fonts, "xlsx": xlsx_fonts}.get(fmt, lambda _: [])(path)
