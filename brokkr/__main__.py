"""brokkr's command line.

    python3 -m brokkr deck build [--package DIR] DECK.yaml OUT.pptx
    python3 -m brokkr deck check [--package DIR] DECK.pptx
    python3 -m brokkr deck fields [--package DIR] KIT#SLIDE
    python3 -m brokkr deck render [--package DIR] DECK.pptx OUT_DIR
    python3 -m brokkr doc build|check|render [--package DIR] ...   (doc.yaml to docx)
    python3 -m brokkr sheet build|check|render [--package DIR] ...   (sheet.yaml to xlsx)
    python3 -m brokkr palette [--package DIR] [--out FILE]   (diagram profile for galdr's diagram skill)

Without --package it takes BROKKR_PACKAGE, then the package brokkr is vendored into.
"""
import argparse
import sys
from pathlib import Path

from . import deck, doc, palette, sheet
from .package import PackageError, discover


def _parser():
    p = argparse.ArgumentParser(prog="python3 -m brokkr", description=__doc__.splitlines()[0])
    tools = p.add_subparsers(dest="tool", required=True)
    for tool, help, commands in (
            ("deck", "pptx decks on the package's master",
             (("build", ("deck", "out")), ("check", ("pptx",)), ("fields", ("ref",)), ("render", ("pptx", "out_dir")))),
            ("doc", "docx documents on the package's doc template",
             (("build", ("src", "out")), ("check", ("path",)), ("render", ("path", "out_dir")))),
            ("sheet", "xlsx workbooks on the package's sheet template",
             (("build", ("src", "out")), ("check", ("path",)), ("render", ("path", "out_dir"))))):
        cmds = tools.add_parser(tool, help=help).add_subparsers(dest="cmd", required=True)
        for name, args in commands:
            c = cmds.add_parser(name)
            c.add_argument("--package", metavar="DIR")
            for a in args:
                c.add_argument(a)
    pal = tools.add_parser("palette", help="the package's diagram palette as a diagram-skill profile")
    pal.add_argument("--package", metavar="DIR")
    pal.add_argument("--out", metavar="FILE")
    return p


OFFICE = {"doc": (doc.build_docx, doc.check_docx, doc.render),
          "sheet": (sheet.build_xlsx, sheet.check_xlsx, sheet.render)}


def _office(a):
    build, check, render = OFFICE[a.tool]
    if a.cmd == "build":
        build(Path(a.src), Path(a.out))
    elif a.cmd == "check":
        problems = check(Path(a.path))
        print("\n".join(problems) or "ok")
        return 1 if problems else 0
    else:
        for p in render(Path(a.path), Path(a.out_dir)):
            print(p)
    return 0


def main(argv=None):
    a = _parser().parse_args(argv)
    try:
        if a.tool == "palette":
            print(palette.write(discover(a.package), a.out))
            return 0
        deck.use(discover(a.package))
        if a.tool != "deck":
            return _office(a)
        if a.cmd == "build":
            deck.build_pptx(Path(a.deck), Path(a.out))
        elif a.cmd == "check":
            problems = deck.check_pptx(Path(a.pptx))
            print("\n".join(problems) or "ok")
            return 1 if problems else 0
        elif a.cmd == "fields":
            for f in deck.kit_fields(a.ref):
                detail = "" if f["detail"] is None else f"  + detail ({f['detail_size']:g} pt): {f['detail']}"
                print(f"{f['n']:>2}  {f['part']} / {f['name']} ({f['size']:g} pt): {f['text']}{detail}")
        elif a.cmd == "render":
            for p in deck.render(Path(a.pptx), Path(a.out_dir)):
                print(p)
    except (deck.DeckError, doc.DocError, sheet.SheetError, PackageError, FileNotFoundError) as e:
        sys.exit(str(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
