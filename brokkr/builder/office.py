"""The page templates: doc-template.docx and sheet-template.xltx in the spec's fonts on a flavor's page colors.

A flavor's `page` names its colors by role, each a '#hex': ground (the page), text, accent (title, first heading,
rules under heads), muted (subtitle, caption, info), secondary (third heading, quote), panel (table head and
total rows), rule (a table's outer lines) and rule_soft (a table's inner lines). The other roles are optional:
heading, which colors all three heading levels instead of accent, text and secondary; title_rule, which draws
a rule under the doc title; header_band, a band across the top of every page with the flavor's mark centered on
it; eyebrow, which adds the paragraph style Eyebrow (the caption size in capitals, spaced as the style's
eyebrow says); script, which adds the paragraph style Script subtitle (the display font at the scale's
page_script size); table_head, the fill of the table's head row and the sheet's Table Head instead of panel;
and table_border, which draws every line of the table, around it and between its cells, in one color. Word
draws no shadows and the tables stay square: a style's radius and shadow are for slides.
"""
import io
import re
import zipfile
from copy import copy
from pathlib import Path

from .stable import FIXED, stable

WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A4 = (11906, 16838)  # twips
MARGIN = 1418  # 2.5 cm
PAGE_ROLES = ("ground", "text", "accent", "muted", "secondary", "panel", "rule", "rule_soft")
OPTIONAL_PAGE_ROLES = ("heading", "title_rule", "header_band", "eyebrow", "script", "table_head", "table_border")
# The page roles that may name a color of the flavor's palette instead of a hex; the builder resolves it.
PALETTE_PAGE_ROLES = ("header_band", "eyebrow", "script", "table_head", "table_border")
SHEET_FORMATS = {"Money": '#,##0.00 "€"', "Share": "0%", "Day": "DD.MM.YYYY"}


def _hex(page, role):
    return page[role].lstrip("#").upper()


def _rpr(page, font, color, size, bold=False, italic=False):
    return (f'<w:rPr {WNS}><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'
            f'{"<w:b/><w:bCs/>" if bold else ""}{"<w:i/><w:iCs/>" if italic else ""}'
            f'<w:color w:val="{_hex(page, color)}"/><w:sz w:val="{size * 2}"/><w:szCs w:val="{size * 2}"/></w:rPr>')


def _ppr(before=0, after=0, line=None, keep=False, outline=None, extra=""):
    spacing = f'<w:spacing w:before="{before}" w:after="{after}"' + (f' w:line="{line}" w:lineRule="auto"' if line else "") + "/>"
    keeps = "<w:keepNext/><w:keepLines/>" if keep else ""
    level = "" if outline is None else '<w:outlineLvl w:val="%d"/>' % outline
    return f"<w:pPr {WNS}>{keeps}{extra}{spacing}{level}</w:pPr>"


def _restyle(d, name, ppr=None, rpr=None):
    """Replace a style's paragraph and run properties (its theme fonts and colors go with them)."""
    from docx.oxml import parse_xml
    el = d.styles[name].element
    for tag in ("w:pPr", "w:rPr"):
        for old in el.findall(tag, el.nsmap):
            el.remove(old)
    for xml in (ppr, rpr):
        if xml:
            el.append(parse_xml(xml))


def table_style_name(spec):
    """The doc template's one table style, by the name design.yaml's styles.doc.table gives."""
    return f"{spec.title} Table"


def _table_borders(page):
    if "table_border" not in page:
        return (f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{_hex(page, "rule")}"/>'
                f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="{_hex(page, "rule")}"/>'
                f'<w:insideH w:val="single" w:sz="2" w:space="0" w:color="{_hex(page, "rule_soft")}"/>')
    return "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="{_hex(page, "table_border")}"/>'
                   for side in ("top", "left", "bottom", "right", "insideH", "insideV"))


def _head_role(page):
    """The page role of a table's head row: table_head when the flavor names it, else panel."""
    return "table_head" if "table_head" in page else "panel"


def _table_style(spec, page):
    return (f'<w:style {WNS} w:type="table" w:customStyle="1" w:styleId="{table_style_name(spec).replace(" ", "")}">'
            f'<w:name w:val="{table_style_name(spec)}"/>'
            '<w:basedOn w:val="TableNormal"/><w:uiPriority w:val="59"/><w:qFormat/><w:tblPr><w:tblBorders>'
            f'{_table_borders(page)}</w:tblBorders>'
            '<w:tblCellMar><w:top w:w="40" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
            '<w:bottom w:w="40" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            '<w:tblStylePr w:type="firstRow"><w:rPr><w:b/><w:bCs/></w:rPr><w:tcPr><w:tcBorders>'
            f'<w:bottom w:val="single" w:sz="8" w:space="0" w:color="{_hex(page, "accent")}"/></w:tcBorders>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{_hex(page, _head_role(page))}"/></w:tcPr></w:tblStylePr>'
            '<w:tblStylePr w:type="lastRow"><w:rPr><w:b/><w:bCs/></w:rPr><w:tcPr><w:tcBorders>'
            f'<w:top w:val="single" w:sz="8" w:space="0" w:color="{_hex(page, "accent")}"/></w:tcBorders></w:tcPr>'
            '</w:tblStylePr></w:style>')


def _paragraph_style(style_id, name, ppr, rpr):
    """A custom paragraph style on Normal, followed by Normal."""
    return (f'<w:style {WNS} w:type="paragraph" w:customStyle="1" w:styleId="{style_id}"><w:name w:val="{name}"/>'
            f'<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>{ppr}{rpr}</w:style>')


def _eyebrow_style(spec, page):
    """Eyebrow: the body font at the page caption size in the eyebrow role, in capitals and spaced as the
    style's eyebrow says (capitals and no spacing without one); w:spacing takes twentieths of a point."""
    s, font = spec.scale, spec.fonts.body
    eyebrow = spec.style.eyebrow if spec.style is not None else None
    caps = "<w:caps/>" if eyebrow is None or eyebrow.caps else ""
    twips = round(eyebrow.spacing * s.page_caption * 20) if eyebrow is not None else 0
    spacing = f'<w:spacing w:val="{twips}"/>' if twips else ""
    rpr = (f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>{caps}'
           f'<w:color w:val="{_hex(page, "eyebrow")}"/>{spacing}<w:sz w:val="{s.page_caption * 2}"/>'
           f'<w:szCs w:val="{s.page_caption * 2}"/></w:rPr>')
    return _paragraph_style("Eyebrow", "Eyebrow", '<w:pPr><w:keepNext/><w:spacing w:before="0" w:after="60"/></w:pPr>',
                            rpr)


def _script_style(spec, page):
    """Script subtitle: the display font at the scale's page_script size in the script role."""
    font, size = spec.fonts.display, spec.scale.page_script
    rpr = (f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'
           f'<w:color w:val="{_hex(page, "script")}"/><w:sz w:val="{size * 2}"/><w:szCs w:val="{size * 2}"/></w:rPr>')
    return _paragraph_style("Scriptsubtitle", "Script subtitle",
                            '<w:pPr><w:keepNext/><w:spacing w:before="0" w:after="200"/></w:pPr>', rpr)


def _header_band(section, page, mark):
    """The header as a band in the header_band role across the whole width of the page, from its top edge,
    with MARK (a picture file, or None) centered on it. The paragraph has no spacing, which renderers leave
    unshaded; its height comes from a top and a bottom border in the band's own color, inside the shading."""
    import docx
    from docx.oxml import parse_xml
    section.header_distance = 0
    header = section.header
    header.is_linked_to_previous = False
    p = header.paragraphs[0]
    band = _hex(page, "header_band")
    edges = "".join(f'<w:{e} w:val="single" w:sz="4" w:space="8" w:color="{band}"/>' for e in ("top", "bottom"))
    p._p.insert(0, parse_xml(
        f'<w:pPr {WNS}><w:pBdr>{edges}</w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="{band}"/>'
        f'<w:spacing w:before="0" w:after="0"/><w:ind w:left="-{MARGIN}" w:right="-{MARGIN}"/><w:jc w:val="center"/>'
        f'</w:pPr>'))
    if mark is not None:
        p.add_run().add_picture(str(mark), height=docx.shared.Cm(0.9))


def build_doc_template(dest, spec, flavor):
    """doc-template.docx: python-docx's default document restyled in the spec's fonts (headings and the title in
    the heading font, the rest in the body font) on the flavor's page colors, A4, the page itself in the ground,
    and one table style. Every style the doc builder uses is set here, so the builder sets no size, color or font."""
    import docx
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    page, s = flavor.page, spec.scale
    body, head = spec.fonts.body, spec.fonts.heading
    d = docx.Document()
    styles = d.styles.element
    defaults = styles.find(qn("w:docDefaults"))
    defaults.getparent().replace(defaults, parse_xml(
        f'<w:docDefaults {WNS}><w:rPrDefault><w:rPr><w:rFonts w:ascii="{body}" w:hAnsi="{body}" w:eastAsia="{body}" '
        f'w:cs="{body}"/><w:color w:val="{_hex(page, "text")}"/><w:sz w:val="{s.page_body * 2}"/>'
        f'<w:szCs w:val="{s.page_body * 2}"/><w:lang w:val="de-DE" w:eastAsia="en-US" w:bidi="ar-SA"/></w:rPr>'
        '</w:rPrDefault><w:pPrDefault/></w:docDefaults>'))
    _restyle(d, "Normal", _ppr(after=120, line=300), _rpr(page, body, "text", s.page_body))
    title_rule = (f'<w:pBdr><w:bottom w:val="single" w:sz="12" w:space="4" w:color="{_hex(page, "title_rule")}"/>'
                  '</w:pBdr>' if "title_rule" in page else "")
    _restyle(d, "Title", _ppr(after=60, keep=True, extra=title_rule),
             _rpr(page, head, "accent", s.page_title, bold=True))
    _restyle(d, "Subtitle", _ppr(after=280, keep=True), _rpr(page, body, "muted", s.page_subtitle))
    for n, (size, color, before) in enumerate(((s.page_h1, "accent", 360), (s.page_h2, "text", 280),
                                               (s.page_h3, "secondary", 200))):
        _restyle(d, f"Heading {n + 1}", _ppr(before=before, after=120, keep=True, outline=n),
                 _rpr(page, head, "heading" if "heading" in page else color, size, bold=True))
    _restyle(d, "Quote", _ppr(before=120, after=160, line=300, extra=(
        f'<w:pBdr><w:left w:val="single" w:sz="18" w:space="10" w:color="{_hex(page, "accent")}"/></w:pBdr>'
        '<w:ind w:left="400"/>')), _rpr(page, body, "secondary", s.page_body, italic=True))
    _restyle(d, "Caption", _ppr(before=60, after=200), _rpr(page, body, "muted", s.page_caption))
    for name in ("List Bullet", "List Number"):  # the numbering and indent stay, the run properties come from Normal
        el = d.styles[name].element
        for old in el.findall("w:rPr", el.nsmap):
            el.remove(old)
    styles.append(parse_xml(_table_style(spec, page)))
    if "eyebrow" in page:
        styles.append(parse_xml(_eyebrow_style(spec, page)))
    if "script" in page:
        styles.append(parse_xml(_script_style(spec, page)))
    section = d.sections[-1]
    section.page_width, section.page_height = (docx.shared.Twips(v) for v in A4)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = docx.shared.Twips(MARGIN)
    if "header_band" in page:
        _header_band(section, page, flavor.mark)
    # the page itself takes the flavor's ground: a background shape, shown by the settings
    d.element.insert(0, parse_xml(f'<w:background {WNS} w:color="{_hex(page, "ground")}"/>'))
    settings = d.settings.element
    zoom = settings.find(qn("w:zoom"))
    shape = parse_xml(f"<w:displayBackgroundShape {WNS}/>")
    if zoom is not None:
        zoom.addnext(shape)
    else:
        settings.insert(0, shape)
    cp = d.core_properties
    cp.title, cp.author, cp.last_modified_by, cp.revision = f"{spec.title} document template", "brokkr", "brokkr", 1
    cp.created = cp.modified = FIXED
    cp.comments = cp.keywords = cp.subject = ""
    path = Path(dest) / "doc-template.docx"
    d.save(str(path))
    stable(path)


def _theme_font(path, heading, body):
    """The workbook theme's two fonts, Calibri in openpyxl's default, made the spec's heading and body fonts, so
    the builder measures a column width in the unit of the font the cells use."""
    path = Path(path)
    out = io.BytesIO()
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            body_xml = zin.read(item.filename)
            if item.filename == "xl/theme/theme1.xml":
                for side, font in (("major", heading), ("minor", body)):
                    body_xml = re.sub(rb'(<a:%sFont>\s*<a:latin typeface=")[^"]*' % side.encode(),
                                      rb"\g<1>" + font.encode(), body_xml)
            zout.writestr(item, body_xml)
    path.write_bytes(out.getvalue())


def build_sheet_template(dest, spec, flavor):
    """sheet-template.xltx: openpyxl's default workbook with the package's named cell styles, in the body font on
    the flavor's page colors. Used cells sit on the ground; the head and total rows on the panel. A dark flavor
    also gives every column of the example sheet the Cell style, so that no cell is light text on
    white; brokkr's sheet builder carries that default onto each sheet it makes."""
    import openpyxl
    from openpyxl.styles import Border, Font, NamedStyle, PatternFill, Side
    from openpyxl.utils.indexed_list import IndexedList
    from openpyxl.worksheet.dimensions import ColumnDimension
    page, font_name = flavor.page, spec.fonts.body
    c = lambda n: _hex(page, n)  # noqa: E731
    fill = lambda n: PatternFill("solid", fgColor=c(n))  # noqa: E731
    wb = openpyxl.Workbook()
    # The default cell font: the column width unit is its digit width, so the builder's widths fit the cells.
    font = Font(name=font_name, sz=11, color=c("text"))
    wb._fonts = IndexedList([font])
    wb._named_styles["Normal"].font = font
    for name, size, color, bold, ground, border in (
            ("Sheet Title", 16, "accent", True, "ground", None), ("Sheet Subtitle", 13, "text", False, "ground", None),
            ("Sheet Info", 11, "muted", False, "ground", None),
            ("Table Head", 11, "text", True, _head_role(page),
             Border(bottom=Side("medium", color=c("accent")))),
            ("Cell", 11, "text", False, "ground", None), ("Money", 11, "text", False, "ground", None),
            ("Share", 11, "text", False, "ground", None), ("Day", 11, "text", False, "ground", None),
            ("Total Row", 11, "text", True, "panel", Border(top=Side("medium", color=c("accent"))))):
        style = NamedStyle(name=name, font=Font(name=font_name, sz=size, bold=bold, color=c(color)), fill=fill(ground))
        if border:
            style.border = border
        if name in SHEET_FORMATS:
            style.number_format = SHEET_FORMATS[name]
        wb.add_named_style(style)
    wb.active["A1"] = "Example sheet"
    wb.active["A1"].style = "Sheet Title"
    if flavor.dark:  # every column, A to XFD, defaults to Cell: the ground of the whole sheet
        every = ColumnDimension(wb.active, index="A", min=1, max=16384)
        every._style = copy(wb._named_styles["Cell"].as_tuple())  # a dimension takes the array, not a style name
        wb.active.column_dimensions["A"] = every
    wb.template = True
    wb.properties.creator = wb.properties.lastModifiedBy = "brokkr"
    wb.properties.title = f"{spec.title} sheet template"
    wb.properties.created = wb.properties.modified = FIXED
    path = Path(dest) / "sheet-template.xltx"
    wb.save(str(path))
    _theme_font(path, spec.fonts.heading, spec.fonts.body)
    stable(path)
