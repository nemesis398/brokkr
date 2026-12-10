"""One document source (doc.yaml) to a docx on the design package's document template.

The builder uses only the template's styles, which the package names under styles.doc
(title, subtitle, heading with {level}, bullet, number, quote, caption, table; a paragraph
takes the template's default style), and sets no size, color or font. After the build,
check_docx() reads the result back and the build is refused when it finds a style that is
not the template's, a direct size below the style's, or a color outside the package's tokens.

  python3 -m brokkr doc build [--package DIR] DOC.yaml OUT.docx
  python3 -m brokkr doc check [--package DIR] OUT.docx
  python3 -m brokkr doc render [--package DIR] OUT.docx PNG_DIR   (needs podman and pdftoppm)
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from .deck import LANGUAGES, _last_line, _pdf_to_png, _plain, _render_tools, package, read_source, token_colors
from .morph_test import BUILDER_DIR, IMAGE
from .package import DOC_STYLES

DOC_KEYS = {"title", "subtitle", "language", "blocks"}
BLOCK_KEYS = {
    "heading": {"type", "text", "level"},
    "paragraph": {"type", "text"},
    "list": {"type", "items", "ordered"},
    "quote": {"type", "text"},
    "caption": {"type", "text"},
    "table": {"type", "columns", "rows", "total"},
}
COLUMN_KEYS = {"name", "align"}
ALIGNS = {"left", "right"}
UNKNOWN = "unknown key {}; sizes, colors and fonts come from the template"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocError(ValueError):
    """The document source or the built document leaves the template."""


def template_path():
    """The package's document template (paths.doc_template)."""
    return package().path("doc_template")


def _style(key):
    return package().get(f"styles.doc.{key}")


def _language(data, where):
    """The source's language, else the package's rules.default_language."""
    lang = data.get("language", package().get("rules.default_language", None))
    if lang not in LANGUAGES:
        raise DocError(f"{where}: language is one of {sorted(LANGUAGES)}")
    return lang


# --- the source ---------------------------------------------------------------

def _text(value, where, key, required=True, error=DocError):
    """A source text, plain; refused as `error` (the generator's own) naming the place."""
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise error(f"{where}: {key} is a text" + (" and not empty" if required else ""))
    try:
        return _plain(value, where, key)
    except ValueError as e:
        raise error(str(e)) from None


def _block(b, where):
    if not isinstance(b, dict):
        raise DocError(f"{where}: a block is a mapping")
    kind = b.get("type")
    if kind not in BLOCK_KEYS:
        raise DocError(f"{where}: type is one of {sorted(BLOCK_KEYS)}")
    extra = set(b) - BLOCK_KEYS[kind]
    if extra:
        raise DocError(f"{where}: " + UNKNOWN.format(sorted(extra)))
    out = {"type": kind}
    if kind in ("heading", "paragraph", "quote", "caption"):
        out["text"] = _text(b.get("text"), where, "text")
    if kind == "heading":
        level = b.get("level", 1)
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 3:
            raise DocError(f"{where}: level is 1 to 3")
        out["level"] = level
    if kind == "list":
        items = b.get("items")
        if not isinstance(items, list) or not items:
            raise DocError(f"{where}: items are missing")
        out["items"] = [_text(i, where, "item") for i in items]
        out["ordered"] = bool(b.get("ordered", False))
    if kind == "table":
        cols = b.get("columns")
        if not isinstance(cols, list) or not cols:
            raise DocError(f"{where}: columns are missing")
        out["columns"] = []
        for c in cols:
            c = {"name": c} if isinstance(c, str) else c
            if not isinstance(c, dict):
                raise DocError(f"{where}: a column is a string or a mapping")
            extra = set(c) - COLUMN_KEYS
            if extra:
                raise DocError(f"{where}: " + UNKNOWN.format(sorted(extra)))
            align = c.get("align", "left")
            if align not in ALIGNS:
                raise DocError(f"{where}: align is one of {sorted(ALIGNS)}")
            out["columns"].append({"name": _text(c.get("name"), where, "column name"), "align": align})
        rows = b.get("rows")
        if not isinstance(rows, list) or not rows:
            raise DocError(f"{where}: rows are missing")
        out["rows"] = []
        for n, r in enumerate(rows, 1):
            if not isinstance(r, list) or len(r) != len(cols):
                raise DocError(f"{where}: row {n} needs {len(cols)} cells")
            out["rows"].append(["" if c is None else _text(str(c), where, "cell", required=False) for c in r])
        out["total"] = bool(b.get("total", False))
    return out


def validate(data):
    """The normalized source, or a DocError naming the offending place."""
    if not isinstance(data, dict):
        raise DocError("document: the source is a mapping")
    extra = set(data) - DOC_KEYS
    if extra:
        raise DocError("document: " + UNKNOWN.format(sorted(extra)))
    language = _language(data, "document")
    blocks = data.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise DocError("document: blocks are missing")
    return {
        "title": _text(data.get("title"), "document", "title"),
        "subtitle": _text(data.get("subtitle"), "document", "subtitle", required=False),
        "language": language,
        "blocks": [_block(b, f"block {n}") for n, b in enumerate(blocks, 1)],
    }


# --- the build ----------------------------------------------------------------

def _text_width(d):
    """The template's text width in twips: its page between the margins."""
    s = d.sections[-1]
    return (s.page_width - s.left_margin - s.right_margin) // 635


def _table(d, b):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Twips
    t = d.add_table(rows=len(b["rows"]) + 1, cols=len(b["columns"]))
    t.style = d.styles[_style("table")]
    look = t._tbl.tblPr.find(f"{W}tblLook")
    for k in list(look.attrib):
        del look.attrib[k]
    for k, v in (("val", "0620" if b["total"] else "0220"), ("firstRow", "1"),
                 ("lastRow", "1" if b["total"] else "0"), ("firstColumn", "0"), ("lastColumn", "0"),
                 ("noHBand", "1"), ("noVBand", "1")):
        look.set(f"{W}{k}", v)
    width = _text_width(d) // len(b["columns"])
    for col in t.columns:
        col.width = Twips(width)
    for r, cells in enumerate([[c["name"] for c in b["columns"]]] + b["rows"]):
        for c, text in enumerate(cells):
            cell = t.cell(r, c)
            cell.width = Twips(width)
            p = cell.paragraphs[0]
            p.add_run(text)
            if b["columns"][c]["align"] == "right":
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT


def build_docx(doc: Path, out: Path) -> None:
    """Build OUT from the document source on the package's template; refuse what leaves the template."""
    import docx
    doc, out = Path(doc), Path(out)
    data = validate(read_source(doc))
    d = docx.Document(str(package().file("doc_template")))
    have = {st.name for st in d.styles}
    wanted = [_style(k) for k in DOC_STYLES if k != "heading"]
    wanted += [_style("heading").format(level=n) for n in (1, 2, 3)]
    missing = sorted({w for w in wanted if w not in have})
    if missing:
        raise DocError(f"styles.doc names {missing}, which the doc template does not hold")
    body = d.element.body
    for el in list(body):
        if not el.tag.endswith("sectPr"):
            body.remove(el)
    d.add_paragraph(data["title"], style=_style("title"))
    if data["subtitle"]:
        d.add_paragraph(data["subtitle"], style=_style("subtitle"))
    for b in data["blocks"]:
        kind = b["type"]
        if kind == "heading":
            d.add_paragraph(b["text"], style=_style("heading").format(level=b["level"]))
        elif kind == "paragraph":
            d.add_paragraph(b["text"])
        elif kind in ("quote", "caption"):
            d.add_paragraph(b["text"], style=_style(kind))
        elif kind == "list":
            for item in b["items"]:
                d.add_paragraph(item, style=_style("number" if b["ordered"] else "bullet"))
        else:
            _table(d, b)
    cp = d.core_properties
    cp.title, cp.language = data["title"], LANGUAGES[data["language"]]
    out.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(out))
    problems = check_docx(out)
    if problems:
        out.unlink()
        raise DocError("the document leaves the template:\n" + "\n".join(problems))


# --- the check ----------------------------------------------------------------

def _style_size(styles, style_id):
    """The size in half-points a paragraph style resolves to along its basedOn chain."""
    seen = set()
    while style_id and style_id not in seen:
        seen.add(style_id)
        s = styles.element.xpath(f'w:style[@w:styleId="{style_id}"]')
        if not s:
            return None
        sz = s[0].xpath("w:rPr/w:sz/@w:val")
        if sz:
            return int(sz[0])
        based = s[0].xpath("w:basedOn/@w:val")
        style_id = based[0] if based else None
    return None


def _open_docx(path):
    """The document at `path`; a file that is no docx is refused by its path in one line."""
    import zipfile

    import docx
    from docx.opc.exceptions import PackageNotFoundError
    from lxml import etree
    if not Path(path).is_file():
        raise FileNotFoundError(f"{path}: no such file")
    try:
        return docx.Document(str(path))
    except (PackageNotFoundError, zipfile.BadZipFile, KeyError, ValueError, etree.XMLSyntaxError) as e:
        raise DocError(f"{path}: not a docx file ({' '.join(str(e).split())[:200]})") from None


def check_docx(docx_path: Path) -> list:
    """Every way the built document leaves the template, one line each; empty when it does not."""
    d = _open_docx(docx_path)
    problems = []
    allowed = token_colors()
    ids = set(d.styles.element.xpath("w:style/@w:styleId"))
    root = d.element
    for tag in ("pStyle", "rStyle", "tblStyle"):
        for v in root.iter(f"{W}{tag}"):
            if v.get(f"{W}val") not in ids:
                problems.append(f"style {v.get(f'{W}val')!r} is not a style of the template")
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for attr in ("color", "fill"):
            v = el.get(f"{W}{attr}")
            if el.tag == f"{W}color" and attr == "color":
                v = el.get(f"{W}val")
            if v and v.lower() != "auto" and v.upper() not in allowed:
                problems.append(f"color #{v} is not in the package's tokens")
        if el.tag == f"{W}color" and el.get(f"{W}themeColor"):
            problems.append("a theme color is set directly; use the template's styles")
        if el.tag == f"{W}rFonts":
            problems.append("a font is set directly; fonts come from the template")
    table_floor = _style("table_text_floor_pt") * 2
    for sz in root.iter(f"{W}sz"):
        para = next((a for a in sz.iterancestors() if a.tag == f"{W}p"), None)
        if para is None:
            continue
        in_table = any(a.tag == f"{W}tbl" for a in para.iterancestors())
        style_id = (para.xpath("w:pPr/w:pStyle/@w:val") or [None])[0]
        floor = _style_size(d.styles, style_id) or _style_size(d.styles, "Normal") or 22
        if in_table:
            floor = min(floor, table_floor)
        if int(sz.get(f"{W}val")) < floor:
            problems.append(f"a size of {int(sz.get(f'{W}val')) / 2} pt is below the template's {floor / 2} pt")
    return problems


# --- the render ---------------------------------------------------------------

def render_pages(path: Path, out_dir: Path, fmt: str, dpi: int = 80, error=DocError) -> list:
    """One PNG per page (out_dir/page-N.png) through Document Builder (to PDF) and pdftoppm.

    The caller has opened `path` already; what goes wrong here is raised as `error`."""
    pdftoppm, podman = _render_tools(error)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("page-*.png"):
        old.unlink()
    with tempfile.TemporaryDirectory(prefix="doc-render-") as t:
        work = Path(t)
        shutil.copy(path, work / f"in.{fmt}")
        (work / "run.docbuilder").write_text(
            f'builder.OpenFile("/work/in.{fmt}", "{fmt}");\n'
            'builder.SaveFile("pdf", "/work/out.pdf");\nbuilder.CloseFile();\n')
        r = subprocess.run([podman, "run", "--rm", "--network=none", "-v", f"{BUILDER_DIR / 'opt'}:/opt:ro",
                            "-v", f"{work}:/work:Z", IMAGE,
                            "/opt/onlyoffice/documentbuilder/docbuilder", "/work/run.docbuilder"],
                           capture_output=True, text=True)
        if not (work / "out.pdf").exists():
            raise error(f"Document Builder wrote no PDF (exit {r.returncode}): {_last_line(r.stderr)}")
        _pdf_to_png(pdftoppm, work / "out.pdf", out_dir / "page", dpi, error)
    return sorted(out_dir.glob("page-*.png"))


def render(docx_path: Path, out_dir: Path, dpi: int = 80) -> list:
    _open_docx(docx_path)
    return render_pages(docx_path, out_dir, "docx", dpi)

