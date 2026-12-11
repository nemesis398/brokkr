"""officefonts: the fonts a docx or xlsx names, from in-memory zips; a miss is [] (the token check), never a pass."""
import io
import zipfile

import pytest

from brokkr.officefonts import docx_fonts, office_fonts, xlsx_fonts

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
SS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def make(tmp_path, parts, name="f.zip"):
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as z:
        for n, data in parts.items():
            z.writestr(n, data if isinstance(data, bytes) else HEAD + data)
    return path


def rels(*items):
    return f'<Relationships xmlns="{PKG}">' + "".join(
        f'<Relationship Id="{i}" Type="{REL}/{k}" Target="{t}"/>' for i, k, t in items) + "</Relationships>"


def rf(ascii_=None, **attrs):
    a = ({"w:ascii": ascii_} if ascii_ else {}) | attrs
    return "<w:rFonts " + " ".join(f'{k}="{v}"' for k, v in a.items()) + "/>"


def style(sid, fonts="", typ="paragraph", based=None, default=False, extra=""):
    return (f'<w:style w:type="{typ}" w:styleId="{sid}"' + (' w:default="1"' if default else "") + ">"
            + (f'<w:basedOn w:val="{based}"/>' if based else "")
            + (f"<w:rPr>{fonts}</w:rPr>" if fonts else "") + extra + "</w:style>")


def styles_xml(*styles, defaults="Base"):
    d = f"<w:docDefaults><w:rPrDefault><w:rPr>{defaults}</w:rPr></w:rPrDefault></w:docDefaults>" if defaults else ""
    return f"<w:styles {NS}>{d}{''.join(styles)}</w:styles>"


def body(inner, sect=""):
    return f"<w:document {NS} {RNS}><w:body>{inner}{sect}</w:body></w:document>"


def para(text="x", style_id=None, run=""):
    ppr = f'<w:pPr><w:pStyle w:val="{style_id}"/></w:pPr>' if style_id else ""
    return f"<w:p>{ppr}<w:r>{run}<w:t>{text}</w:t></w:r></w:p>"


def docx(tmp_path, document, styles=None, extra=None, main="word/document.xml", doc_rels=()):
    parts = {"[Content_Types].xml": "<Types/>",
             "_rels/.rels": rels(("r1", "officeDocument", main)),
             main: document,
             "word/styles.xml": styles if styles is not None else styles_xml(style("Normal", default=True))}
    parts["word/_rels/" + main.rsplit("/", 1)[-1] + ".rels"] = rels(("rs", "styles", "styles.xml"), *doc_rels)
    parts.update(extra or {})
    return make(tmp_path, parts, "d.docx")


DEFAULT_ONLY = styles_xml(style("Normal", default=True), defaults=rf("Base"))


def test_the_document_defaults_and_the_default_style_chain(tmp_path):
    assert docx_fonts(docx(tmp_path, body(para()), DEFAULT_ONLY)) == ["Base"]
    chain = styles_xml(style("Normal", default=True), style("A", based="B"), style("B", rf("Chain")),
                       defaults=rf("Base"))
    assert docx_fonts(docx(tmp_path, body(para(style_id="A")), chain)) == ["Base", "Chain"]
    assert docx_fonts(docx(tmp_path, body(para()), chain)) == ["Base"]  # a style the body does not use is not read


def test_a_basedon_cycle_ends(tmp_path):
    loop = styles_xml(style("Normal", default=True), style("A", based="B"), style("B", based="A"), defaults=rf("Base"))
    assert docx_fonts(docx(tmp_path, body(para(style_id="A")), loop)) == ["Base"]


def test_a_run_names_its_font_but_a_paragraph_mark_does_not(tmp_path):
    doc = body(para(run=f"<w:rPr>{rf('Run')}</w:rPr>")
               + f"<w:p><w:pPr><w:rPr>{rf('Mark')}</w:rPr></w:pPr></w:p>")
    assert docx_fonts(docx(tmp_path, doc, DEFAULT_ONLY)) == ["Base", "Run"]


def test_a_theme_slot_is_the_themes_font(tmp_path):
    theme = ('<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:themeElements><a:fontScheme>'
             '<a:majorFont><a:latin typeface="Major"/></a:majorFont><a:minorFont><a:latin typeface="Minor"/>'
             "</a:minorFont></a:fontScheme></a:themeElements></a:theme>")
    st = styles_xml(style("Normal", default=True), defaults=rf(**{"w:asciiTheme": "minorHAnsi"}))
    assert docx_fonts(docx(tmp_path, body(para(run=f"<w:rPr>{rf(**{'w:asciiTheme': 'majorHAnsi'})}</w:rPr>")), st,
                           {"word/theme/theme1.xml": theme})) == ["Major", "Minor"]


def test_a_header_and_a_footer_its_section_references_are_read(tmp_path):
    sect = '<w:sectPr><w:headerReference r:id="h1"/><w:footerReference r:id="f1"/></w:sectPr>'
    hdr = f"<w:hdr {NS}>{para(run='<w:rPr>' + rf('Head') + '</w:rPr>')}</w:hdr>"
    ftr = f"<w:ftr {NS}>{para(style_id='Foot')}</w:ftr>"
    st = styles_xml(style("Normal", default=True), style("Foot", rf("Foot")), defaults=rf("Base"))
    path = docx(tmp_path, body(para(), sect), st, {"word/header1.xml": hdr, "word/footer1.xml": ftr},
                doc_rels=(("h1", "header", "header1.xml"), ("f1", "footer", "footer1.xml")))
    assert docx_fonts(path) == ["Base", "Foot", "Head"]
    unused = docx(tmp_path, body(para()), st, {"word/header1.xml": hdr}, doc_rels=(("h1", "header", "header1.xml"),))
    assert docx_fonts(unused) == ["Base"]  # a header no section references is not in the document


def test_a_reference_that_leads_nowhere_is_not_waved_through(tmp_path):
    sect = '<w:sectPr><w:headerReference r:id="gone"/></w:sectPr>'
    assert docx_fonts(docx(tmp_path, body(para(), sect), DEFAULT_ONLY)) == []


def test_a_character_style_is_read(tmp_path):
    st = styles_xml(style("Normal", default=True), style("Emph", rf("Char"), typ="character"), defaults=rf("Base"))
    doc = body(para(run='<w:rPr><w:rStyle w:val="Emph"/></w:rPr>'))
    assert docx_fonts(docx(tmp_path, doc, st)) == ["Base", "Char"]


def test_a_table_style_gives_its_own_font_and_its_conditions(tmp_path):
    cond = f'<w:tblStylePr w:type="firstRow"><w:rPr>{rf("Head")}</w:rPr></w:tblStylePr>'
    st = styles_xml(style("Normal", default=True), style("Grid", rf("Cell"), typ="table", extra=cond),
                    style("Sub", typ="table", based="Grid"), defaults=rf("Base"))
    doc = body('<w:tbl><w:tblPr><w:tblStyle w:val="Sub"/></w:tblPr></w:tbl>')
    assert docx_fonts(docx(tmp_path, doc, st)) == ["Base", "Cell", "Head"]


def test_footnotes_and_endnotes_are_read_through_the_relationships(tmp_path):
    note = f'<w:footnotes {NS}><w:footnote>{para(run="<w:rPr>" + rf("Note") + "</w:rPr>")}</w:footnote></w:footnotes>'
    end = f'<w:endnotes {NS}><w:endnote>{para(style_id="End")}</w:endnote></w:endnotes>'
    st = styles_xml(style("Normal", default=True), style("End", rf("End")), defaults=rf("Base"))
    path = docx(tmp_path, body(para()), st, {"word/footnotes.xml": note, "word/endnotes.xml": end},
                doc_rels=(("n1", "footnotes", "footnotes.xml"), ("n2", "endnotes", "endnotes.xml")))
    assert docx_fonts(path) == ["Base", "End", "Note"]


def test_the_main_part_may_be_document2_and_the_styles_part_may_be_renamed(tmp_path):
    parts = {"_rels/.rels": rels(("r1", "officeDocument", "word/document2.xml")),
             "word/document2.xml": body(para(style_id="A")),
             "word/_rels/document2.xml.rels": rels(("s", "styles", "look.xml")),
             "word/look.xml": styles_xml(style("Normal", default=True), style("A", rf("Two")), defaults=rf("Base"))}
    assert docx_fonts(make(tmp_path, parts)) == ["Base", "Two"]


def test_a_used_style_that_resolves_to_no_font_is_incomplete(tmp_path):
    only_east = styles_xml(style("Normal", default=True), defaults=rf(**{"w:eastAsia": "Han"}))
    assert docx_fonts(docx(tmp_path, body(para(run=f"<w:rPr>{rf('Run')}</w:rPr>")), only_east)) == []  # not ["Run"]
    plain = styles_xml(style("Normal", default=True), style("A"), defaults=rf("Base"))
    assert docx_fonts(docx(tmp_path, body(para(style_id="A")), plain)) == ["Base"]  # the defaults give A its font
    bare = styles_xml(style("Normal", default=True), style("A"), defaults="")
    assert docx_fonts(docx(tmp_path, body(para(style_id="A", run=f"<w:rPr>{rf('Run')}</w:rPr>")), bare)) == []


def test_no_default_paragraph_style_still_demands_the_document_defaults(tmp_path):
    none = styles_xml(style("Other", rf("Own")), defaults=rf("Base"))
    assert docx_fonts(docx(tmp_path, body(para(style_id="Other")), none)) == ["Base", "Own"]
    nothing = styles_xml(style("Other", rf("Own")), defaults="")
    assert docx_fonts(docx(tmp_path, body(para(style_id="Other")), nothing)) == []


def test_an_rfonts_under_a_parts_root_is_no_run_font_and_no_traceback(tmp_path):
    sect = '<w:sectPr><w:headerReference r:id="h1"/></w:sectPr>'
    hdr = f"<w:hdr {NS}>{rf('Stray')}</w:hdr>"
    path = docx(tmp_path, body(para(), sect), DEFAULT_ONLY, {"word/header1.xml": hdr},
                doc_rels=(("h1", "header", "header1.xml"),))
    assert docx_fonts(path) == ["Base"]
    top = docx(tmp_path, f"<w:document {NS}>{rf('Stray')}</w:document>", DEFAULT_ONLY)
    assert docx_fonts(top) == ["Base"]


def test_a_malformed_part_is_the_fallback_not_a_traceback(tmp_path):
    for broken in ({"word/document.xml": b"<w:document"}, {"word/styles.xml": b"<oops"}, {"word/theme/theme1.xml": b"<x"}):
        parts = {"[Content_Types].xml": "<Types/>", "_rels/.rels": rels(("r1", "officeDocument", "word/document.xml")),
                 "word/document.xml": body(para()), "word/styles.xml": DEFAULT_ONLY} | broken
        assert docx_fonts(make(tmp_path, parts)) == []


THEME = ('<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:themeElements><a:fontScheme>'
         '<a:majorFont><a:latin typeface="Major"/></a:majorFont></a:fontScheme></a:themeElements></a:theme>')
MINOR = rf(**{"w:asciiTheme": "minorHAnsi"})  # the theme above has no minor font: this slot resolves to nothing


@pytest.mark.parametrize("where", ["run", "paragraph", "character", "table", "defaults"])
@pytest.mark.parametrize("theme", [None, THEME], ids=["no-theme", "no-minor-font"])
def test_a_theme_slot_that_cannot_be_resolved_is_incomplete(tmp_path, where, theme):
    cond = f'<w:tblStylePr w:type="firstRow"><w:rPr>{MINOR}</w:rPr></w:tblStylePr>'
    st = styles_xml(style("Normal", default=True), style("P", MINOR), style("C", MINOR, typ="character"),
                    style("T", typ="table", extra=cond), defaults=MINOR if where == "defaults" else rf("Base"))
    inner = {"run": para(run=f"<w:rPr>{MINOR}</w:rPr>"), "paragraph": para(style_id="P"),
             "character": para(run='<w:rPr><w:rStyle w:val="C"/></w:rPr>'),
             "table": '<w:tbl><w:tblPr><w:tblStyle w:val="T"/></w:tblPr></w:tbl>', "defaults": para()}[where]
    extra = {"word/theme/theme1.xml": theme} if theme else {}
    assert docx_fonts(docx(tmp_path, body(inner), st, extra)) == []


def test_a_theme_slot_beside_its_own_font_falls_back_to_the_font(tmp_path):
    run = f"<w:rPr>{rf('Own', **{'w:asciiTheme': 'minorHAnsi'})}</w:rPr>"
    assert docx_fonts(docx(tmp_path, body(para(run=run)), DEFAULT_ONLY)) == ["Base", "Own"]


@pytest.mark.parametrize("kind", ["header", "footnotes"])
def test_a_part_that_is_named_but_missing_is_incomplete(tmp_path, kind):
    sect = '<w:sectPr><w:headerReference r:id="x1"/></w:sectPr>' if kind == "header" else ""
    path = docx(tmp_path, body(para(), sect), DEFAULT_ONLY, doc_rels=(("x1", kind, kind + "1.xml"),))
    assert docx_fonts(path) == []


def test_a_default_paragraph_style_marked_on_is_the_default(tmp_path):
    st = styles_xml(style("Normal", rf("Norm"), default=True).replace('w:default="1"', 'w:default="on"'),
                    defaults=rf("Base"))
    assert docx_fonts(docx(tmp_path, body(para()), st)) == ["Norm"]


def test_a_relationship_without_a_target_is_incomplete(tmp_path):
    path = docx(tmp_path, body(para()), DEFAULT_ONLY,
                {"word/_rels/document.xml.rels": f'<Relationships xmlns="{PKG}"><Relationship Id="rs" '
                 f'Type="{REL}/styles" Target="styles.xml"/><Relationship Id="n" Type="{REL}/footnotes"/>'
                 "</Relationships>"})
    assert docx_fonts(path) == []


# --- xlsx ---------------------------------------------------------------------------

def fonts_xml(*names):
    return "".join("<font>" + (f'<name val="{n}"/>' if n else "") + "</font>" for n in names)


def xlsx(tmp_path, cells, fonts=("Calibri",), xfs=(0,), shared=None, sheets=("sheet1.xml",)):
    xf = "".join(f'<xf fontId="{i}"/>' for i in xfs)
    ws = [(f"w{i}", "worksheet", "worksheets/" + n) for i, n in enumerate(sheets)]  # sheet1.xml is the one there
    parts = {"[Content_Types].xml": "<Types/>", "_rels/.rels": rels(("r1", "officeDocument", "xl/workbook.xml")),
             "xl/workbook.xml": f"<workbook {SS}/>",
             "xl/_rels/workbook.xml.rels": rels(("s", "styles", "styles.xml"), *ws),
             "xl/styles.xml": f"<styleSheet {SS}><fonts>{fonts_xml(*fonts)}</fonts><cellXfs>{xf}</cellXfs></styleSheet>",
             "xl/worksheets/sheet1.xml": f"<worksheet {SS}><sheetData><row>{cells}</row></sheetData></worksheet>"}
    if shared is not None:
        parts["xl/sharedStrings.xml"] = f"<sst {SS}>{shared}</sst>"
    return make(tmp_path, parts, "b.xlsx")


def test_the_font_of_each_used_cell_format_counts(tmp_path):
    cells = '<c s="1"><v>1</v></c><c s="0"/>'  # the empty cell holds no value: its format is not used
    assert xlsx_fonts(xlsx(tmp_path, cells, fonts=("A", "B"), xfs=(0, 1))) == ["B"]
    assert xlsx_fonts(xlsx(tmp_path, '<c><v>1</v></c>', fonts=("A", "B"), xfs=(0, 1))) == ["A"]


def test_a_rich_run_of_a_shared_string_a_cell_uses_counts(tmp_path):
    shared = ('<si><t>plain</t></si><si><r><rPr><rFont val="Rich"/></rPr><t>a</t></r><r><t>b</t></r></si>'
              '<si><r><rPr><rFont val="Unused"/></rPr><t>c</t></r></si>')
    cells = '<c t="s"><v>0</v></c><c t="s"><v>1</v></c>'
    assert xlsx_fonts(xlsx(tmp_path, cells, shared=shared)) == ["Calibri", "Rich"]
    assert xlsx_fonts(xlsx(tmp_path, '<c t="s"><v>7</v></c>', shared=shared)) == []  # a string that is not there


def test_a_rich_run_of_an_inline_string_counts(tmp_path):
    cells = '<c t="inlineStr"><is><r><rPr><rFont val="Inline"/></rPr><t>a</t></r></is></c>'
    assert xlsx_fonts(xlsx(tmp_path, cells)) == ["Calibri", "Inline"]


@pytest.mark.parametrize("kw", [{"fonts": (None,)}, {"xfs": (5,)}, {"xfs": (0, 1)}, {"fonts": ()}])
def test_a_cell_format_that_resolves_to_no_font_is_incomplete(tmp_path, kw):
    cells = '<c s="0"><v>1</v></c><c s="1"><v>1</v></c>' if kw.get("xfs") == (0, 1) else '<c s="0"><v>1</v></c>'
    assert xlsx_fonts(xlsx(tmp_path, cells, **kw)) == []
    assert xlsx_fonts(xlsx(tmp_path, '<c s="9"><v>1</v></c>')) == []  # a format that does not exist


def test_an_unreadable_file_gives_the_fallback(tmp_path):
    bad = make(tmp_path, {"xl/styles.xml": b"<oops"})
    assert xlsx_fonts(bad) == [] and docx_fonts(bad) == [] and office_fonts(bad, "pptx") == []


def test_a_worksheet_that_is_named_but_missing_is_incomplete(tmp_path):
    assert xlsx_fonts(xlsx(tmp_path, '<c><v>1</v></c>', sheets=("sheet1.xml", "sheet2.xml"))) == []


def test_a_negative_index_is_no_cell_format_and_no_font(tmp_path):
    assert xlsx_fonts(xlsx(tmp_path, '<c s="-1"><v>1</v></c>', fonts=("A", "B"), xfs=(0, 1))) == []
    assert xlsx_fonts(xlsx(tmp_path, '<c><v>1</v></c>', fonts=("A", "B"), xfs=(-1,))) == []


def test_a_rich_run_font_without_a_name_is_incomplete(tmp_path):
    cells = '<c t="inlineStr"><is><r><rPr><rFont/></rPr><t>a</t></r></is></c>'
    assert xlsx_fonts(xlsx(tmp_path, cells)) == []
