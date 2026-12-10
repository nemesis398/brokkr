"""The plain package's document and workbook templates, made from the libraries' defaults.

doc-template.docx is python-docx's default document with one table style added and one
example paragraph a build must remove; sheet-template.xltx is openpyxl's default
workbook with the package's named cell styles. Every value is invented.
"""
from pathlib import Path

EXAMPLE = "Body text example (11pt)"  # template sample text; a built document must not keep it
INFO_GREY = "7F7F7F"  # the info style's own font color, not a token color


def build_doc_template(dest):
    import docx
    from docx.enum.style import WD_STYLE_TYPE
    d = docx.Document()
    d.styles.add_style("Plain Table", WD_STYLE_TYPE.TABLE).base_style = d.styles["Normal Table"]
    d.add_paragraph(EXAMPLE)
    d.save(str(Path(dest) / "doc-template.docx"))


def build_sheet_template(dest):
    import openpyxl
    from openpyxl.styles import Font, NamedStyle
    wb = openpyxl.Workbook()
    for name, font, fmt in (
            ("Sheet Title", Font(name="Calibri", sz=16, bold=True), None),
            ("Sheet Subtitle", Font(name="Calibri", sz=13), None),
            ("Sheet Info", Font(name="Calibri", sz=11, color=INFO_GREY), None),
            ("Table Head", Font(name="Calibri", sz=11, bold=True), None),
            ("Money", Font(name="Calibri", sz=11), '#,##0.00 "CR"'),
            ("Share", Font(name="Calibri", sz=11), "0%"),
            ("Day", Font(name="Calibri", sz=11), "YYYY-MM-DD"),
            ("Total Row", Font(name="Calibri", sz=11, bold=True), None)):
        style = NamedStyle(name=name, font=font)
        if fmt:
            style.number_format = fmt
        wb.add_named_style(style)
    wb.active["A1"] = "Example sheet"
    wb.template = True
    wb.save(str(Path(dest) / "sheet-template.xltx"))


def build(dest):
    build_doc_template(dest)
    build_sheet_template(dest)
