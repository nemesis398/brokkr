"""One sheet source (sheet.yaml) to an xlsx on the design package's sheet template.

Every cell takes one of the template's named cell styles, which the package names under
styles.sheet (title, subtitle, info, head, total, and per column type a style and an
optional number format); the builder sets no font, size or color. After the build,
check_xlsx() reads the result back and the build is refused when a cell is off the
template's styles, below its style's size, or in a color outside the package's tokens.

  python3 -m brokkr sheet build [--package DIR] SHEET.yaml OUT.xlsx
  python3 -m brokkr sheet check [--package DIR] OUT.xlsx
  python3 -m brokkr sheet render [--package DIR] OUT.xlsx PNG_DIR   (needs podman and pdftoppm)
"""
import datetime
import math
import re
from copy import copy
from functools import partial
from pathlib import Path

from .deck import LANGUAGES, SHEET_FONT_SLOTS, package, read_source, token_colors, write_pdf
from .doc import BUILDER_DIR, UNKNOWN, render_pages  # noqa: F401
from .doc import _text as _doc_text
from .package import LCIDS, SHEET_COLUMNS, SHEET_STYLES

SHEET_KEYS = {"name", "title", "subtitle", "info", "columns", "rows", "total"}
BOOK_KEYS = {"title", "language", "sheets"}
COLUMN_KEYS = {"name", "type", "width"}
TYPES = SHEET_COLUMNS  # each takes its cell style and number format from styles.sheet.columns
NUMERIC = {"int", "number", "euro", "percent"}
BAD_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")
# A sheet's language as a Windows locale id (package.LCIDS). The figures need it twice: LibreOffice reads the
# separators from the locale a number format names ([$-407]...), and x2t from the locale its task names (m_nLcid),
# ignoring the format's; Excel takes them from the system either way. The workbook's language property moves neither.
NAMED_LOCALE = re.compile(r"\[\$[^\]-]*-[0-9A-Fa-f]+\]")  # [$-407], or a currency in a locale: [$€-407]


class SheetError(ValueError):
    """The sheet source or the built workbook leaves the template."""


def template_path():
    """The package's sheet template (paths.sheet_template)."""
    return package().path("sheet_template")


def _style(key):
    return package().get(f"styles.sheet.{key}")


def _column_style(kind):
    """(cell style, number format or None) of a column type."""
    spec = _style(f"columns.{kind}")
    return spec["style"], spec.get("format")


# --- the source ---------------------------------------------------------------

_text = partial(_doc_text, error=SheetError)


def _cell(value, col, where):
    t = col["type"]
    if value is None:
        return None
    figure = isinstance(value, (int, float)) and not isinstance(value, bool)
    ok = {
        "text": isinstance(value, str),
        "int": isinstance(value, int) and not isinstance(value, bool),
        "number": figure,
        "euro": figure,
        "percent": figure,
        "date": isinstance(value, datetime.date),
    }[t]
    if ok and isinstance(value, float) and not math.isfinite(value):
        ok = False  # YAML's .nan and .inf are floats, and no figure a sheet can show
    if not ok:
        raise SheetError(f"{where}: {value!r} is not a {t} (column {col['name']!r})")
    if t == "text":
        _text(value, where, "cell")
    if t == "date" and not isinstance(value, datetime.datetime):
        value = datetime.datetime(value.year, value.month, value.day)
    return value


def _sheet(s, where, seen):
    if not isinstance(s, dict):
        raise SheetError(f"{where}: a sheet is a mapping")
    extra = set(s) - SHEET_KEYS
    if extra:
        raise SheetError(f"{where}: " + UNKNOWN.format(sorted(extra)))
    name = _text(s.get("name"), where, "name")
    if len(name) > 31 or BAD_SHEET_CHARS.search(name) or name.lower() in seen:
        raise SheetError(f"{where}: name {name!r} is longer than 31 characters, holds one of []:*?/\\ or repeats")
    seen.add(name.lower())
    cols = s.get("columns")
    if not isinstance(cols, list) or not cols:
        raise SheetError(f"{where}: columns are missing")
    columns = []
    for c in cols:
        if not isinstance(c, dict):
            raise SheetError(f"{where}: a column is a mapping with a name and a type")
        extra = set(c) - COLUMN_KEYS
        if extra:
            raise SheetError(f"{where}: " + UNKNOWN.format(sorted(extra)))
        kind = c.get("type", "text")
        if kind not in TYPES:
            raise SheetError(f"{where}: column type is one of {sorted(TYPES)}")
        w = c.get("width")
        if w is not None and not (isinstance(w, int) and not isinstance(w, bool) and 4 <= w <= 100):
            raise SheetError(f"{where}: width is 4 to 100")
        columns.append({"name": _text(c.get("name"), where, "column name"), "type": kind, "width": w})
    rows = s.get("rows")
    if not isinstance(rows, list):
        raise SheetError(f"{where}: rows are missing")
    out_rows = []
    for n, r in enumerate(rows, 1):
        if not isinstance(r, list) or len(r) != len(columns):
            raise SheetError(f"{where}: row {n} needs {len(columns)} cells")
        out_rows.append([_cell(v, columns[i], f"{where} row {n}") for i, v in enumerate(r)])
    total = s.get("total", [])
    names = [c["name"] for c in columns]
    if not isinstance(total, list) or any(t not in names or columns[names.index(t)]["type"] not in NUMERIC for t in total):
        raise SheetError(f"{where}: total names numeric columns of this sheet ({sorted(NUMERIC)})")
    return {"name": name, "columns": columns, "rows": out_rows, "total": total,
            **{k: _text(s.get(k), where, k, required=False) for k in ("title", "subtitle", "info")}}


def validate(data):
    """The normalized source, or a SheetError naming the offending place."""
    if not isinstance(data, dict):
        raise SheetError("workbook: the source is a mapping")
    extra = set(data) - BOOK_KEYS
    if extra:
        raise SheetError("workbook: " + UNKNOWN.format(sorted(extra)))
    language = data.get("language", package().get("rules.default_language", None))
    if language not in LANGUAGES:
        raise SheetError(f"workbook: language is one of {sorted(LANGUAGES)}")
    sheets = data.get("sheets")
    if not isinstance(sheets, list) or not sheets:
        raise SheetError("workbook: sheets are missing")
    seen = set()
    return {"title": _text(data.get("title"), "workbook", "title"), "language": language,
            "sheets": [_sheet(s, f"sheet {n}", seen) for n, s in enumerate(sheets, 1)]}


# --- the build ----------------------------------------------------------------

def _put(ws, row, col, value):
    """Write a source value into a cell; a text stays text even when it starts with '=' (openpyxl
    would write it as a live formula: an injection, or an invalid formula for '=> siehe unten')."""
    cell = ws.cell(row, col, value)
    if isinstance(value, str):
        cell.data_type = "s"
    return cell


LAST_COLUMN = 16384  # XFD, the last column of a sheet
DEFAULT_WIDTH = 8.43  # the width of a column nobody sized, in characters (a dimension needs a number)


def _ground(wb):
    """The style (a copy of its style array, valid in this workbook) the template's first sheet gives every column
    (a dark flavor's whole-sheet ground), else None."""
    for dim in wb.worksheets[0].column_dimensions.values():
        if dim.min == 1 and dim.max == LAST_COLUMN and dim.has_style:
            return copy(dim._style)  # a dimension takes no named style by name, so the array is what is carried


def _lay_ground(ws, ground, used):
    """Give the USED table columns and every column after them the GROUND style, so no empty cell shows the
    application's white."""
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.dimensions import ColumnDimension
    for i in range(1, used + 1):
        ws.column_dimensions[L(i)]._style = copy(ground)
    rest = ColumnDimension(ws, index=L(used + 1), min=used + 1, max=LAST_COLUMN, width=DEFAULT_WIDTH)
    rest._style = copy(ground)
    ws.column_dimensions[L(used + 1)] = rest


def _paper(wb):
    """The orientation and paper size the template's first sheet prints on (None where it names none)."""
    setup = wb.worksheets[0].page_setup
    return setup.orientation, setup.paperSize


def _fit_to_width(ws, paper):
    """Print WS one page wide and as many pages tall as it takes, on the template's PAPER."""
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.page_setup.orientation, ws.page_setup.paperSize = paper


# One part of a number format: a quoted text, an escaped or padded character, a fill, a bracket, or one character.
FORMAT_PART = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]|.', re.S)
DIGITS = {"0", "#", "?", ".", ","}
DATE_CODES = set("ymdhs")
CURRENCY = re.compile(r"\[\$([^\]-]*)(?:-[0-9A-Fa-f]+)?\]")  # [$€-407] shows the symbol, [$-407] nothing


def _sections(fmt):
    """The sections of the number format FMT (positive; negative; zero; text), split where no quote or bracket holds
    the semicolon."""
    out, cur = [], ""
    for part in FORMAT_PART.findall(fmt):
        if part == ";":
            out.append(cur)
            cur = ""
        else:
            cur += part
    return out + [cur]


def _shown(value, fmt):
    """The figure VALUE as the number format FMT shows it (decimals, thousands separators, minus, percent, the
    texts around it), with English separators: a German sheet shows as many characters. It sizes a column."""
    sections = _sections(fmt)
    section = sections[0]
    sign = "-" if value < 0 else ""
    if value < 0 and len(sections) > 1 and sections[1].strip():
        section, sign = sections[1], ""  # the negative section shows its own minus or brackets
    elif value == 0 and len(sections) > 2 and sections[2].strip():
        section = sections[2]
    if re.sub(r"\[[^\]]*\]", "", section).strip().lower() == "general":
        return sign + f"{abs(value):.10g}"
    before, digits, after = "", "", ""
    for part in FORMAT_PART.findall(section):
        if part in DIGITS and not after:
            digits += part
            continue
        if part.startswith('"'):
            text = part[1:-1]
        elif part.startswith("\\"):
            text = part[1]
        elif part.startswith("_"):
            text = " "  # room as wide as the character, which is about one
        elif part.startswith("*"):
            text = ""
        elif part.startswith("["):
            m = CURRENCY.fullmatch(part)
            text = m.group(1) if m else ""  # a color or a condition shows nothing
        else:
            text = part
        if digits:
            after += text
        else:
            before += text
    figure = abs(value) * 100 ** (before + after).count("%")
    whole, _, decimals = digits.partition(".")
    figure /= 1000 ** (len(whole) - len(whole.rstrip(",")))  # a comma after the digits counts in thousands
    grouped = "," in whole.rstrip(",")
    places = sum(ch in "0#?" for ch in decimals)
    number = f"{figure:{',' if grouped else ''}.{places}f}" if digits else ""
    return sign + before + number + after


def _width(ws, s, i, first):
    """Column I's width in characters: its widest text, or for a figure column its widest figure as its format shows
    it, the header and the total's sum (one more for its bold) among them, plus 3 of room, held to 10 to 60."""
    col = s["columns"][i - 1]
    shown = [len(col["name"])]
    if col["type"] in NUMERIC:
        values = [r[i - 1] for r in s["rows"] if r[i - 1] is not None]
        if values:
            fmt = ws.cell(first, i).number_format  # every figure of a column takes the column's format
            shown += [len(_shown(v, fmt)) for v in values]
            if col["name"] in s["total"]:
                shown.append(len(_shown(sum(values), fmt)) + 1)
    else:
        shown += [len(r[i - 1]) for r in s["rows"] if isinstance(r[i - 1], str)]
    return min(max(max(shown) + 3, 10), 60)


def _in_language(fmt, language):
    """The number format FMT in the locale of LANGUAGE, unless it names a locale of its own at its start
    ([$-809]0, or a currency's [$€-407] #,##0.00)."""
    return fmt if NAMED_LOCALE.match(fmt) else f"[$-{LCIDS[language]:X}]{fmt}"


def _escape_dots(fmt):
    """The date format FMT with its bare dots escaped (DD.MM.YYYY to DD\\.MM\\.YYYY). With a locale in force (the
    converter's m_nLcid) the Document Builder reads a bare dot as the locale's decimal separator and prints 17.01.2027
    as "17,01,2027"; an escaped dot is a literal. A quoted or escaped dot, a dot before a 0 (the fractions of a
    second) and a format with no date or time code in it stay as they are."""
    parts = FORMAT_PART.findall(fmt)
    if not any(p.lower() in DATE_CODES for p in parts):
        return fmt
    return "".join("\\." if p == "." and not nxt.startswith("0") else p
                   for p, nxt in zip(parts, parts[1:] + [""]))


def _fill_sheet(ws, s, ground=None, paper=(None, None), language="de"):
    from openpyxl.utils import get_column_letter as L
    _fit_to_width(ws, paper)
    row = 1
    for key in ("title", "subtitle", "info"):
        if s[key]:
            _put(ws, row, 1, s[key]).style = _style(key)
            row += 1
    head = row + 1 if row > 1 else 1
    cols = s["columns"]
    for i, c in enumerate(cols, 1):
        _put(ws, head, i, c["name"]).style = _style("head")
    for n, r in enumerate(s["rows"], head + 1):
        for i, v in enumerate(r, 1):
            style, fmt = _column_style(cols[i - 1]["type"])
            cell = _put(ws, n, i, v)
            cell.style = style
            if fmt:
                cell.number_format = fmt
            if cols[i - 1]["type"] in NUMERIC:
                cell.number_format = _in_language(cell.number_format, language)
            elif cols[i - 1]["type"] == "date":
                cell.number_format = _escape_dots(cell.number_format)
    first, last = head + 1, head + len(s["rows"])
    if s["total"] and s["rows"]:
        tr = last + 1
        label = next((i for i, c in enumerate(cols, 1) if c["type"] == "text" and c["name"] not in s["total"]), None)
        for i, c in enumerate(cols, 1):
            cell = ws.cell(tr, i)
            cell.style = _style("total")
            if c["name"] in s["total"]:
                cell.value = f"=SUM({L(i)}{first}:{L(i)}{last})"
                cell.number_format = ws.cell(last, i).number_format if last >= first else "General"
            elif i == label:
                cell.value = _style("total_label")
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[L(i)].width = c["width"] or _width(ws, s, i, first)
    if s["rows"]:
        ws.auto_filter.ref = f"A{head}:{L(len(cols))}{last}"
    ws.freeze_panes = f"A{head + 1}"
    if ground:
        _lay_ground(ws, ground, len(cols))


def build_xlsx(sheet: Path, out: Path) -> None:
    """Build OUT from the sheet source on the package's template; refuse what leaves the template."""
    import openpyxl
    sheet, out = Path(sheet), Path(out)
    data = validate(read_source(sheet))
    wb = openpyxl.load_workbook(str(package().file("sheet_template")))
    have = {s.name for s in wb._named_styles}
    wanted = [_style(k) for k in SHEET_STYLES if k != "total_label"] + [_column_style(k)[0] for k in TYPES]
    missing = sorted({w for w in wanted if w not in have})
    if missing:
        raise SheetError(f"styles.sheet names {missing}, which the sheet template does not hold")
    wb.template = False
    ground, paper = _ground(wb), _paper(wb)
    for ws in list(wb.worksheets):
        wb.remove(ws)
    wb.defined_names.clear()
    for s in data["sheets"]:
        _fill_sheet(wb.create_sheet(s["name"]), s, ground, paper, data["language"])
    wb.properties.title = data["title"]
    wb.properties.language = LANGUAGES[data["language"]]
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    problems = check_xlsx(out)
    if problems:
        out.unlink()
        raise SheetError("the workbook leaves the template:\n" + "\n".join(problems))


# --- the check ----------------------------------------------------------------

def _rgb(color):
    v = getattr(color, "rgb", None) if color is not None and color.type == "rgb" else None
    return v[-6:].upper() if isinstance(v, str) else None


def _open_xlsx(path):
    """The workbook at `path`; a file that is no xlsx is refused by its path in one line."""
    import zipfile

    import openpyxl
    from lxml import etree
    from openpyxl.utils.exceptions import InvalidFileException
    if not Path(path).is_file():
        raise FileNotFoundError(f"{path}: no such file")
    try:
        return openpyxl.load_workbook(str(path))
    except (InvalidFileException, zipfile.BadZipFile, KeyError, ValueError, OSError, etree.XMLSyntaxError) as e:
        raise SheetError(f"{path}: not an xlsx file ({' '.join(str(e).split())[:200]})") from None


def check_xlsx(xlsx: Path) -> list:
    """Every way the built workbook leaves the template, one line each; empty when it does not."""
    import openpyxl
    master = {s.name: s for s in openpyxl.load_workbook(str(package().file("sheet_template")))._named_styles}
    wb = _open_xlsx(xlsx)
    allowed = token_colors()
    problems = []
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if not c.has_style:
                    continue
                if c.style not in master:
                    problems.append(f"{ws.title}!{c.coordinate}: style {c.style!r} is not a style of the template")
                    continue
                floor = master[c.style].font.sz
                if c.font.sz is not None and floor is not None and c.font.sz < floor:
                    problems.append(f"{ws.title}!{c.coordinate}: size {c.font.sz} pt is below the template's {floor} pt")
                own = master[c.style]  # a color the template's own style carries (a grey info line) is its own
                for what, color, own_color in (
                        ("font", c.font.color, own.font.color),
                        ("fill", c.fill.fgColor if c.fill.fill_type else None,
                         own.fill.fgColor if own.fill.fill_type else None)):
                    v = _rgb(color)
                    if v and v not in allowed and v != _rgb(own_color):
                        problems.append(f"{ws.title}!{c.coordinate}: {what} color #{v} is not in the package's tokens")
                if c.font.name != master[c.style].font.name:
                    problems.append(f"{ws.title}!{c.coordinate}: font {c.font.name!r} is not the template's")
    return problems


# x2t prints the active worksheet only, unless its task holds print options: any options, even empty ones, make
# it print the whole workbook. Each worksheet's own page setup (one page wide, the orientation) still holds.
EVERY_SHEET = '<m_sJsonParams>{"spreadsheetLayout": {}}</m_sJsonParams>'


def _language(tag):
    """The language code brokkr knows for the workbook language TAG: its own (de-DE), else its language's (en-GB to
    en), else the package's default for a workbook that names none; None for a language brokkr does not know."""
    if not tag:
        return package().get("rules.default_language", None)
    tags = {t.lower(): code for code, t in LANGUAGES.items()}
    primary = re.split(r"[-_]", tag.lower())[0]
    return tags.get(tag.lower()) or (primary if primary in LANGUAGES else None)


def _x2t_params(wb):
    """The elements x2t's task needs to print every worksheet of the workbook WB, its figures in the workbook's
    language (see _language). A workbook in a language brokkr does not know (fr-FR) gets no locale, and x2t
    converts it in its own default."""
    language = _language(wb.properties.language)
    lcid = f"<m_nLcid>{LCIDS[language]}</m_nLcid>" if language in LCIDS else ""
    return EVERY_SHEET + lcid


def render(xlsx: Path, out_dir: Path, dpi: int = 80) -> list:
    """One PNG per page of every worksheet."""
    return render_pages(xlsx, out_dir, "xlsx", dpi, SheetError, _x2t_params(_open_xlsx(xlsx)))


def pdf(xlsx: Path, out_pdf: Path) -> Path:
    """The workbook, every worksheet of it, as a PDF of at least one page with its body font embedded."""
    params = _x2t_params(_open_xlsx(xlsx))
    return write_pdf(xlsx, "xlsx", out_pdf, SheetError, slots=SHEET_FONT_SLOTS, params=params)
