"""Repeatable office files: a zip written again with fixed dates and without python-pptx's stock leftovers, so a
rebuild gives the same bytes."""
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path

FIXED = datetime(2026, 1, 1)  # the date written into the files, so a rebuild is the same bytes


def stable_zip(data):
    """A zip's bytes again with a fixed date on every member, in the same order, without the stock thumbnail,
    the stock printer settings and their relationships. A workbook inside (the data
    of a chart) is made the same way, with its created and modified dates fixed too."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        names = zin.namelist()
        printers = [n for n in names if n.startswith("ppt/printerSettings/")]
        for item in zin.infolist():
            if item.filename == "docProps/thumbnail.jpeg" or item.filename in printers:
                continue  # python-pptx's stock picture and its stock printer settings, not this file's
            body = zin.read(item.filename)
            if item.filename == "_rels/.rels":
                body = re.sub(rb"<Relationship [^>]*metadata/thumbnail[^>]*/>", b"", body)
            elif item.filename == "ppt/_rels/presentation.xml.rels":
                body = re.sub(rb"<Relationship [^>]*relationships/printerSettings[^>]*/>", b"", body)
            elif item.filename == "[Content_Types].xml" and printers and not [
                    n for n in names if n.endswith(".bin") and n not in printers]:
                body = re.sub(rb'<Default Extension="bin"[^>]*/>', b"", body)
            elif item.filename.endswith(".xlsx"):
                body = stable_zip(body)
            elif item.filename == "docProps/core.xml":
                body = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rb"\g<1>2026-01-01T00:00:00Z", body)
            info = zipfile.ZipInfo(item.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            zout.writestr(info, body)
    return out.getvalue()


def stable(path):
    Path(path).write_bytes(stable_zip(Path(path).read_bytes()))


def save(prs, path, title):
    """Save a presentation with fixed core properties, then make its zip repeatable."""
    cp = prs.core_properties
    cp.title, cp.author, cp.last_modified_by, cp.revision = title, "brokkr", "brokkr", 1
    cp.created = cp.modified = FIXED
    prs.save(path)
    stable(path)
