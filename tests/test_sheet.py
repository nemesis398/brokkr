"""sheet.yaml to xlsx on the package's sheet template (the plain fixture's, from openpyxl's default)."""
import copy
import datetime
import shutil
import zipfile

import pytest
import yaml

from brokkr import deck, sheet
from brokkr.package import PackageError

openpyxl = pytest.importorskip("openpyxl")


@pytest.fixture(autouse=True)
def _plain(plain):
    """The plain package in use (a command-line test may have loaded another copy)."""
    deck.use(plain)

BASE = {
    "title": "Testmappe",
    "language": "de",
    "sheets": [
        {"name": "Positionen", "title": "Positionen", "subtitle": "Ein Beispiel", "info": "Stand: 01.01.2027",
         "columns": [{"name": "Nr.", "type": "int"}, {"name": "Bezeichnung", "type": "text"},
                     {"name": "Datum", "type": "date"}, {"name": "Betrag", "type": "euro"},
                     {"name": "Anteil", "type": "percent"}],
         "rows": [[1, "Alpha", datetime.date(2027, 1, 4), 2000, 0.5], [2, "Beta", datetime.date(2027, 1, 11), 800, 0.2]],
         "total": ["Betrag"]},
        {"name": "Notizen", "columns": [{"name": "Text", "type": "text"}], "rows": [["eins"], ["zwei"]]},
    ],
}


def write(tmp_path, data):
    p = tmp_path / "sheet.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return p


@pytest.fixture
def built(tmp_path):
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, BASE), out)
    return out


def test_the_sheets_are_read_back_on_the_templates_styles(built):
    wb = openpyxl.load_workbook(built)
    assert wb.sheetnames == ["Positionen", "Notizen"]
    ws = wb["Positionen"]
    assert (ws["A1"].value, ws["A1"].style) == ("Positionen", "Sheet Title")
    assert ws["A2"].style == "Sheet Subtitle" and ws["A3"].style == "Sheet Info"
    assert [c.value for c in ws[5]] == ["Nr.", "Bezeichnung", "Datum", "Betrag", "Anteil"]
    assert {c.style for c in ws[5]} == {"Table Head"}
    assert ws["C6"].style == "Day" and ws["C6"].value == datetime.datetime(2027, 1, 4)
    assert ws["D6"].style == "Money" and ws["E6"].style == "Share"
    assert ws["B8"].value == "Total" and ws["D8"].value == "=SUM(D6:D7)" and ws["D8"].style == "Total Row"
    assert ws.freeze_panes == "A6"
    assert {s.name for s in wb._named_styles} >= {c.style for r in ws.iter_rows() for c in r}
    assert wb["Notizen"]["A1"].value == "Text"
    assert wb.properties.title == "Testmappe"
    assert sheet.check_xlsx(built) == []


@pytest.mark.parametrize("mutate,match", [
    (lambda d: d.update(size=9), "unknown key"),
    (lambda d: d["sheets"][0].update(color="FF0000"), "unknown key"),
    (lambda d: d["sheets"][0]["columns"][0].update(font="Comic Sans"), "unknown key"),
    (lambda d: d["sheets"][0]["columns"][0].update(type="bunt"), "type"),
    (lambda d: d["sheets"][0]["rows"].append([1, "x"]), "row"),
    (lambda d: d["sheets"][0]["rows"].__setitem__(0, ["eins", "Alpha", datetime.date(2027, 1, 4), 1, 0.1]), "int"),
    (lambda d: d["sheets"][0].update(total=["Gibt es nicht"]), "total"),
    (lambda d: d["sheets"][0].update(total=["Bezeichnung"]), "total"),
    (lambda d: d["sheets"][1].update(name="Positionen"), "name"),
    (lambda d: d["sheets"][1].update(name="Zu[lang]"), "name"),
    (lambda d: d.update(sheets=[]), "sheets"),
    (lambda d: d.update(language="fr"), "language"),
])
def test_the_source_is_refused(tmp_path, mutate, match):
    data = copy.deepcopy(BASE)
    mutate(data)
    with pytest.raises(sheet.SheetError, match=match):
        sheet.build_xlsx(write(tmp_path, data), tmp_path / "x.xlsx")
    assert not (tmp_path / "x.xlsx").exists()


def test_a_size_below_the_templates_is_found(built):
    wb = openpyxl.load_workbook(built)
    c = wb["Positionen"]["B6"]
    from copy import copy
    f = copy(c.font)
    f.sz = 8
    c.font = f
    wb.save(built)
    assert any("below" in p for p in sheet.check_xlsx(built))


def test_a_color_outside_the_tokens_is_found(built):
    from openpyxl.styles import PatternFill
    wb = openpyxl.load_workbook(built)
    wb["Positionen"]["B6"].fill = PatternFill("solid", fgColor="FF0000")
    wb.save(built)
    assert any("FF0000" in p for p in sheet.check_xlsx(built))


def test_a_cell_off_the_templates_styles_is_found(built):
    from openpyxl.styles import NamedStyle
    wb = openpyxl.load_workbook(built)
    wb.add_named_style(NamedStyle(name="Eigen"))
    wb["Positionen"]["B6"].style = "Eigen"
    wb.save(built)
    assert any("style" in p for p in sheet.check_xlsx(built))


@pytest.mark.skipif(not (shutil.which("podman") and shutil.which("pdftoppm") and sheet.BUILDER_DIR.exists()),
                    reason="render needs podman, pdftoppm and Document Builder (BROKKR_BUILDER_DIR)")
def test_render_gives_a_png_per_page(built, tmp_path):
    pngs = sheet.render(built, tmp_path / "png")
    assert pngs and all(p.stat().st_size > 2000 for p in pngs)


def test_text_that_starts_with_an_equals_sign_stays_text(tmp_path):
    data = copy.deepcopy(BASE)
    s = data["sheets"][0]
    s["title"] = "=> siehe unten"
    s["columns"][1]["name"] = "=SUMME(A1:A9)"
    s["rows"][0][1] = '=HYPERLINK("http://example.invalid","x")'
    out = tmp_path / "eq.xlsx"
    sheet.build_xlsx(write(tmp_path, data), out)
    ws = openpyxl.load_workbook(out)["Positionen"]
    for ref, text in (("A1", "=> siehe unten"), ("B5", "=SUMME(A1:A9)"), ("B6", s["rows"][0][1])):
        assert (ws[ref].value, ws[ref].data_type) == (text, "s"), ref
    assert ws["D8"].data_type == "f"  # the builder's own total stays a formula
    with zipfile.ZipFile(out) as z:
        assert "<f>" not in z.read("xl/worksheets/sheet1.xml").decode().replace("<f>SUM(D6:D7)</f>", "")


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
def test_nan_and_infinity_are_not_numbers(tmp_path, bad):
    data = copy.deepcopy(BASE)
    data["sheets"][0]["rows"][0][3] = bad
    with pytest.raises(sheet.SheetError, match="not a euro"):
        sheet.validate(sheet.read_source(write(tmp_path, data)))


# --- what the package decides --------------------------------------------------

def test_the_styles_formats_and_total_label_come_from_the_package(plain, tmp_path, monkeypatch):
    styles = copy.deepcopy(plain.get("styles.sheet"))
    styles["columns"]["int"]["format"] = "000"
    styles["columns"]["euro"] = {"style": "Normal", "format": "0.0"}
    styles.update(head="Sheet Info", total_label="Sum")
    monkeypatch.setitem(plain.data["styles"], "sheet", styles)
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, BASE), out)
    ws = openpyxl.load_workbook(out)["Positionen"]
    assert ws["A6"].number_format == "[$-407]000" and (ws["D6"].style, ws["D6"].number_format) == ("Normal", "[$-407]0.0")
    assert ws["A5"].style == "Sheet Info" and ws["B8"].value == "Sum"


def test_a_sheet_style_the_template_lacks_is_refused(plain, tmp_path, monkeypatch):
    monkeypatch.setitem(plain.data["styles"], "sheet", dict(plain.get("styles.sheet"), head="Nowhere"))
    with pytest.raises(sheet.SheetError, match="Nowhere"):
        sheet.build_xlsx(write(tmp_path, BASE), tmp_path / "x.xlsx")
    assert not (tmp_path / "x.xlsx").exists()


def test_a_source_without_language_takes_the_packages_default(plain, monkeypatch):
    data = {k: v for k, v in BASE.items() if k != "language"}
    assert sheet.validate(data)["language"] == "de"
    monkeypatch.delitem(plain.data["rules"], "default_language")
    with pytest.raises(sheet.SheetError, match="language is one of"):
        sheet.validate(data)


def test_a_package_without_a_sheet_template_is_named(plain, tmp_path, monkeypatch):
    monkeypatch.setitem(plain.data["paths"], "sheet_template", "nowhere.xltx")
    with pytest.raises(PackageError, match="paths.sheet_template not found"):
        sheet.build_xlsx(write(tmp_path, BASE), tmp_path / "x.xlsx")


# --- the whole-sheet ground of a dark template ---------------------------------

def _ground_template(plain, tmp_path, monkeypatch, color="FF112233"):
    """A copy of the plain template whose first sheet gives every column (A to XFD) a solid COLOR fill."""
    from openpyxl.styles import PatternFill
    from openpyxl.worksheet.dimensions import ColumnDimension
    wb = openpyxl.load_workbook(plain.file("sheet_template"))
    dim = ColumnDimension(wb.worksheets[0], index="A", min=1, max=16384)
    dim.fill = PatternFill("solid", fgColor=color)
    wb.worksheets[0].column_dimensions["A"] = dim
    path = tmp_path / "ground.xltx"
    wb.save(path)
    monkeypatch.setitem(plain.data["paths"], "sheet_template", str(path))


def _default_styles(ws):
    """The column ranges that carry a style, with the fill color of each."""
    return {(d.min, d.max): d.fill.fgColor.rgb for d in ws.column_dimensions.values() if d.has_style}


def test_a_template_that_grounds_every_column_grounds_every_column_of_each_sheet(plain, tmp_path, monkeypatch):
    _ground_template(plain, tmp_path, monkeypatch)
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, BASE), out)
    wb = openpyxl.load_workbook(out)
    # five table columns, each with its own width and the ground, then F to XFD in one range with the ground
    got = _default_styles(wb["Positionen"])
    assert got == {(i, i): "FF112233" for i in range(1, 6)} | {(6, 16384): "FF112233"}
    assert _default_styles(wb["Notizen"]) == {(1, 1): "FF112233", (2, 16384): "FF112233"}
    assert wb["Positionen"].column_dimensions["B"].width >= 10  # the widths survive
    assert sheet.check_xlsx(out) == []


def test_a_template_without_a_ground_leaves_the_columns_as_they_were(built):
    wb = openpyxl.load_workbook(built)
    assert _default_styles(wb["Positionen"]) == {} and _default_styles(wb["Notizen"]) == {}


# --- the page setup -------------------------------------------------------------

def _fits_one_page_wide(ws):
    return (ws.sheet_properties.pageSetUpPr.fitToPage, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight) == (True, 1, 0)


def test_every_sheet_prints_one_page_wide(built):
    wb = openpyxl.load_workbook(built)
    assert all(_fits_one_page_wide(ws) for ws in wb)
    assert {ws.page_setup.orientation for ws in wb} <= {None, "portrait", "default"}


def test_a_landscape_template_prints_each_sheet_landscape(plain, tmp_path, monkeypatch):
    wb = openpyxl.load_workbook(plain.file("sheet_template"))
    wb.worksheets[0].page_setup.orientation = "landscape"
    wb.worksheets[0].page_setup.paperSize = wb.worksheets[0].PAPERSIZE_A3
    path = tmp_path / "landscape.xltx"
    wb.save(path)
    monkeypatch.setitem(plain.data["paths"], "sheet_template", str(path))
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, BASE), out)
    wb = openpyxl.load_workbook(out)
    assert [(ws.page_setup.orientation, ws.page_setup.paperSize) for ws in wb] == [("landscape", 8)] * 2
    assert all(_fits_one_page_wide(ws) for ws in wb)


# --- the PDF --------------------------------------------------------------------

needs_builder = pytest.mark.skipif(
    not (shutil.which("podman") and shutil.which("pdftotext") and sheet.BUILDER_DIR.exists()),
    reason="the PDF needs podman, pdftotext and Document Builder (BROKKR_BUILDER_DIR)")


def _pdf_text(xlsx, tmp_path, monkeypatch):
    """The text of `sheet pdf`'s PDF; the font check is left out, as the plain fixture's Calibri is on no system."""
    import subprocess
    monkeypatch.setattr(deck, "check_pdf", lambda *a, **k: None)
    out = sheet.pdf(xlsx, tmp_path / "out.pdf")
    return subprocess.run(["pdftotext", "-layout", str(out), "-"], capture_output=True, text=True, check=True).stdout


@needs_builder
def test_the_pdf_holds_every_worksheet(built, tmp_path, monkeypatch):
    text = _pdf_text(built, tmp_path, monkeypatch)
    assert "Alpha" in text and "Beta" in text  # the first sheet
    assert "eins" in text and "zwei" in text  # the second


@needs_builder
def test_render_gives_the_pages_of_every_worksheet(built, tmp_path):
    assert len(sheet.render(built, tmp_path / "png")) == 2


# --- the figures in the sheet's language -----------------------------------------

def _money(plain):
    return openpyxl.load_workbook(plain.file("sheet_template"))._named_styles["Money"].number_format


@pytest.mark.parametrize("language, lcid", [("de", "407"), ("en", "409")])
def test_each_figure_format_names_the_sheets_language(plain, tmp_path, language, lcid):
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, dict(BASE, language=language)), out)
    ws = openpyxl.load_workbook(out)["Positionen"]
    assert ws["D6"].number_format == ws["D8"].number_format == f"[$-{lcid}]" + _money(plain)
    assert (ws["A6"].number_format, ws["E6"].number_format) == (f"[$-{lcid}]0", f"[$-{lcid}]0%")
    assert ws["B6"].number_format == "General" and ws["C6"].number_format == "YYYY-MM-DD"


def test_a_format_that_names_its_own_locale_is_kept(plain, tmp_path, monkeypatch):
    styles = copy.deepcopy(plain.get("styles.sheet"))
    styles["columns"]["euro"] = {"style": "Money", "format": '#,##0.00 [$€-40C];-#,##0.00 [$€-40C]'}
    styles["columns"]["int"]["format"] = "[$-809]0"
    monkeypatch.setitem(plain.data["styles"], "sheet", styles)
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, BASE), out)
    ws = openpyxl.load_workbook(out)["Positionen"]
    assert ws["D6"].number_format == '[$-407]#,##0.00 [$€-40C];-#,##0.00 [$€-40C]' and ws["A6"].number_format == "[$-809]0"


@pytest.mark.parametrize("fmt", ['[$€-407] #,##0.00', '[$€-407]#,##0.00;-[$€-407]#,##0.00', "[$-809]0.00"])
def test_a_leading_currency_with_a_locale_names_the_locale(plain, tmp_path, monkeypatch, fmt):
    styles = copy.deepcopy(plain.get("styles.sheet"))
    styles["columns"]["euro"] = {"style": "Money", "format": fmt}
    monkeypatch.setitem(plain.data["styles"], "sheet", styles)
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, BASE), out)
    ws = openpyxl.load_workbook(out)["Positionen"]
    assert ws["D6"].number_format == ws["D8"].number_format == fmt  # no second locale in front


def test_the_converter_runs_in_the_workbooks_language(built, tmp_path):
    assert "<m_nLcid>1031</m_nLcid>" in sheet._x2t_params(openpyxl.load_workbook(built))
    wb = openpyxl.load_workbook(built)
    wb.properties.language = None  # a workbook from elsewhere: the package's default language
    assert "<m_nLcid>1031</m_nLcid>" in sheet._x2t_params(wb)
    wb.properties.language = "en-US"
    assert "<m_nLcid>1033</m_nLcid>" in sheet._x2t_params(wb)


@pytest.mark.parametrize("tag, lcid", [("en-GB", "<m_nLcid>1033</m_nLcid>"), ("de-AT", "<m_nLcid>1031</m_nLcid>"),
                                       ("en", "<m_nLcid>1033</m_nLcid>"), ("fr-FR", None)])
def test_a_regional_tag_falls_back_to_its_language(built, tag, lcid):
    wb = openpyxl.load_workbook(built)
    wb.properties.language = tag
    params = sheet._x2t_params(wb)
    if lcid:
        assert lcid in params
    else:  # a language brokkr does not know keeps x2t's own default, not the package's
        assert "m_nLcid" not in params and params == sheet.EVERY_SHEET


@needs_builder
@pytest.mark.parametrize("language, figures", [("de", ["2.000,00", "2.800,00", "50%"]),
                                               ("en", ["2,000.00", "2,800.00", "50%"])])
def test_the_pdf_shows_the_figures_in_the_sheets_language(tmp_path, monkeypatch, language, figures):
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, dict(BASE, language=language)), out)  # 4-digit euros and their total
    text = _pdf_text(out, tmp_path, monkeypatch)
    assert all(f in text for f in figures), text
    assert "#" not in text, text  # no figure too wide for its column


# --- the column widths ------------------------------------------------------------

@pytest.mark.parametrize("value, fmt, shown", [
    (2000, '#,##0.00 "€"', '2,000.00 €'),
    (-1750.5, '[$-407]#,##0.00 "€"', '-1,750.50 €'),
    (-1750.5, '#,##0.00 [$€-40C];(#,##0.00) [$€-40C]', '(1,750.50) €'),
    (1234567, "0", "1234567"),
    (0.125, "0.0%", "12.5%"),
    (0.5, "[$-409]0%", "50%"),
    (12, '0_);[Red](0)', "12 "),
    (3.25, "General", "3.25"),
    (2500000, '#,##0,"k"', "2,500k"),
])
def test_a_figure_is_shown_as_its_format_shows_it(value, fmt, shown):
    assert sheet._shown(value, fmt) == shown


def test_a_figure_column_is_as_wide_as_its_widest_figure(built):
    ws = openpyxl.load_workbook(built)["Positionen"]
    # the bold total "2.800,00 CR" (the plain package's money format) is the widest: 11 characters, 1 for the bold
    # and 3 of room
    assert ws.column_dimensions["D"].width == 15
    assert ws.column_dimensions["E"].width == 10  # "50%" and "Anteil" stay at the least width


def test_a_long_figure_column_is_held_at_the_most_width(tmp_path):
    data = copy.deepcopy(BASE)
    data["sheets"][0]["rows"][0][3] = 10 ** 60
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, data), out)
    assert openpyxl.load_workbook(out)["Positionen"].column_dimensions["D"].width == 60


# --- a date's dots in a sheet with a language -------------------------------------

@pytest.mark.parametrize("fmt, escaped", [
    ("DD.MM.YYYY", r"DD\.MM\.YYYY"),
    ("D.M.YY", r"D\.M\.YY"),
    ('DD.MM.YYYY "um" HH.MM', r'DD\.MM\.YYYY "um" HH\.MM'),
    ("[$-407]DD.MM.YYYY;@", r"[$-407]DD\.MM\.YYYY;@"),
    (r"DD\.MM\.YYYY", r"DD\.MM\.YYYY"),  # already escaped
    ('DD"."MM"."YYYY', 'DD"."MM"."YYYY'),  # quoted
    ("YYYY-MM-DD", "YYYY-MM-DD"),
    ("HH:MM:SS.000", "HH:MM:SS.000"),  # the dot of the fractions of a second is a decimal separator
    ("#,##0.00", "#,##0.00"),  # not a date
    ('0.0" m."', '0.0" m."'),
    ("General", "General"),
])
def test_a_dates_bare_dots_are_escaped(fmt, escaped):
    assert sheet._escape_dots(fmt) == escaped


def test_a_date_column_gets_its_dots_escaped_and_the_rest_stays(plain, tmp_path, monkeypatch):
    styles = copy.deepcopy(plain.get("styles.sheet"))
    styles["columns"]["date"] = {"style": "Day", "format": "DD.MM.YYYY"}
    monkeypatch.setitem(plain.data["styles"], "sheet", styles)
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, BASE), out)
    ws = openpyxl.load_workbook(out)["Positionen"]
    assert ws["C6"].number_format == r"DD\.MM\.YYYY" and ws["C7"].number_format == r"DD\.MM\.YYYY"
    assert ws["D6"].number_format == "[$-407]" + _money(plain)  # the figures as before


@needs_builder
@pytest.mark.parametrize("language", ["de", "en"])
def test_the_pdf_shows_a_date_with_dots_as_it_is_written(plain, tmp_path, monkeypatch, language):
    styles = copy.deepcopy(plain.get("styles.sheet"))
    styles["columns"]["date"] = {"style": "Day", "format": "DD.MM.YYYY"}
    monkeypatch.setitem(plain.data["styles"], "sheet", styles)
    data = copy.deepcopy(BASE)
    data["language"] = language
    data["sheets"][0]["rows"][0][2] = datetime.date(2027, 1, 17)
    out = tmp_path / "out.xlsx"
    sheet.build_xlsx(write(tmp_path, data), out)
    text = _pdf_text(out, tmp_path, monkeypatch)
    assert "17.01.2027" in text and "17,01,2027" not in text, text
