"""The fonts a built docx or xlsx names, read from its styles.

A document's PDF has to embed the fonts the file sets, and a hand-made template sets its own, not the ones
the tokens name. A docx names its fonts in `word/styles.xml` (the document defaults, and each style by its
`rFonts`, a theme slot resolved through `word/theme/`) and in the runs of its body; only the styles the body
uses count, followed up their `basedOn` chain. An xlsx names them in `xl/styles.xml`: the font of each cell
format a cell with a value uses. A file that cannot be read, or that names no font, gives an empty list: the
caller then falls back to the tokens' fonts, so nothing is waved through that was not read.
"""
import re
import zipfile

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
BODY_PARTS = re.compile(r"word/(document|header\d*|footer\d*)\.xml")
SHEET_PARTS = re.compile(r"xl/worksheets/[^/]+\.xml")


def _xml(z, name):
    try:
        return etree.fromstring(z.read(name), etree.XMLParser(resolve_entities=False, no_network=True))
    except KeyError:
        return None


def _theme(z):
    """{"major": name, "minor": name} of the document theme's latin fonts."""
    found = {}
    for name in z.namelist():
        if re.fullmatch(r"word/theme/[^/]+\.xml", name):
            root = _xml(z, name)
            for side in ("major", "minor"):
                latin = root.find(f".//{A}{side}Font/{A}latin")
                if latin is not None and latin.get("typeface"):
                    found.setdefault(side, latin.get("typeface"))
    return found


def _font(rfonts, theme):
    """The latin font an `rFonts` names: its theme slot when it has one, else the font itself."""
    if rfonts is None:
        return None
    for attr in ("ascii", "hAnsi"):
        slot = rfonts.get(f"{W}{attr}Theme")
        if slot and theme.get("major" if slot.startswith("major") else "minor"):
            return theme["major" if slot.startswith("major") else "minor"]
        if rfonts.get(f"{W}{attr}"):
            return rfonts.get(f"{W}{attr}")
    return None


def docx_fonts(path):
    """The fonts the styles of a docx name for what its body uses, sorted; [] when none can be read."""
    try:
        with zipfile.ZipFile(path) as z:
            styles, theme = _xml(z, "word/styles.xml"), _theme(z)
            parts = [_xml(z, n) for n in z.namelist() if BODY_PARTS.fullmatch(n)]
    except (zipfile.BadZipFile, OSError, etree.XMLSyntaxError):
        return []
    if styles is None:
        return []
    by_id = {s.get(f"{W}styleId"): s for s in styles.iter(f"{W}style")}

    def named(style_id):
        seen = set()
        while style_id in by_id and style_id not in seen:
            seen.add(style_id)
            style = by_id[style_id]
            font = _font(style.find(f"{W}rPr/{W}rFonts"), theme)
            if font:
                return font
            based = style.find(f"{W}basedOn")
            style_id = based.get(f"{W}val") if based is not None else None
        return None

    defaults = _font(styles.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr/{W}rFonts"), theme)
    paragraph = {s.get(f"{W}styleId") for s in styles.iter(f"{W}style")
                 if s.get(f"{W}type") == "paragraph" and s.get(f"{W}default") in ("1", "true")}
    others, found = set(), set()
    for root in (p for p in parts if p is not None):
        paragraph |= {e.get(f"{W}val") for e in root.iter(f"{W}pStyle")}
        others |= {e.get(f"{W}val") for tag in ("rStyle", "tblStyle") for e in root.iter(f"{W}{tag}")}
        for rfonts in root.iter(f"{W}rFonts"):
            if rfonts.getparent().getparent().tag == f"{W}r":  # a run's own font, not a paragraph mark's
                found.add(_font(rfonts, theme))
    found |= {named(i) or defaults for i in paragraph} | {named(i) for i in others}
    return sorted(f for f in found if f)


def xlsx_fonts(path):
    """The fonts of the cell formats the cells with a value use in an xlsx, sorted; [] when none can be read."""
    try:
        with zipfile.ZipFile(path) as z:
            styles = _xml(z, "xl/styles.xml")
            sheets = [_xml(z, n) for n in z.namelist() if SHEET_PARTS.fullmatch(n)]
    except (zipfile.BadZipFile, OSError, etree.XMLSyntaxError):
        return []
    if styles is None:
        return []
    fonts = [f.find(f"{S}name").get("val") if f.find(f"{S}name") is not None else None
             for f in styles.findall(f"{S}fonts/{S}font")]
    xfs = styles.findall(f"{S}cellXfs/{S}xf")
    used = set()
    for sheet in (s for s in sheets if s is not None):
        for cell in sheet.iter(f"{S}c"):
            if any(cell.find(f"{S}{tag}") is not None for tag in ("v", "is", "f")):
                used.add(cell.get("s") or "0")
    found = set()
    for s in used:
        try:
            found.add(fonts[int(xfs[int(s)].get("fontId", 0))])
        except (IndexError, ValueError):
            pass
    return sorted(f for f in found if f)


def office_fonts(path, fmt):
    """The fonts the styles of the docx or xlsx at `path` name, [] for any other format or nothing readable."""
    return {"docx": docx_fonts, "xlsx": xlsx_fonts}.get(fmt, lambda _: [])(path)
