"""brokkr's command line.

    python3 -m brokkr deck build [--package DIR] DECK.yaml OUT.pptx
    python3 -m brokkr deck check [--package DIR] DECK.pptx
    python3 -m brokkr deck fields [--package DIR] KIT#SLIDE
    python3 -m brokkr deck render [--package DIR] DECK.pptx OUT_DIR
    python3 -m brokkr deck artifact [--package DIR] DECK.yaml OUT.html   (the deck as one HTML page for claude.ai)
    python3 -m brokkr design-system [--package DIR] [--sample N] OUT.html   (the package's design system as one HTML page)
    python3 -m brokkr deck|doc|sheet pdf [--package DIR] IN OUT.pdf   (the builder's PDF, checked)
    python3 -m brokkr doc build|check|render [--package DIR] ...   (doc.yaml to docx)
    python3 -m brokkr sheet build|check|render [--package DIR] ...   (sheet.yaml to xlsx)
    python3 -m brokkr palette [--package DIR] [--out FILE]   (diagram profile for galdr's diagram skill)
    python3 -m brokkr icons [--package DIR] SOURCE OUT_DIR [--set web,pwa,android,ios]
    python3 -m brokkr signature [--package DIR] PERSON.yaml OUT_DIR   (a filled, checked mail signature)

Without --package it takes BROKKR_PACKAGE, then the package brokkr is vendored into.
"""
import argparse
import sys
from pathlib import Path

from . import artifact, deck, doc, icons, palette, sheet, signature
from .package import PackageError, discover


def _positive(text):
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError(f"--sample is a number of renders per tag, 1 or more, not {text!r}")
    return n


def _parser():
    p = argparse.ArgumentParser(prog="python3 -m brokkr", description=__doc__.splitlines()[0])
    tools = p.add_subparsers(dest="tool", required=True)
    for tool, help, commands in (
            ("deck", "pptx decks on the package's master",
             (("build", ("deck", "out")), ("check", ("pptx",)), ("fields", ("ref",)), ("render", ("pptx", "out_dir")), ("pdf", ("pptx", "out_pdf")),
              ("artifact", ("deck", "out")))),
            ("doc", "docx documents on the package's doc template",
             (("build", ("src", "out")), ("check", ("path",)), ("render", ("path", "out_dir")), ("pdf", ("path", "out_pdf")))),
            ("sheet", "xlsx workbooks on the package's sheet template",
             (("build", ("src", "out")), ("check", ("path",)), ("render", ("path", "out_dir")), ("pdf", ("path", "out_pdf"))))):
        cmds = tools.add_parser(tool, help=help).add_subparsers(dest="cmd", required=True)
        for name, args in commands:
            c = cmds.add_parser(name)
            c.add_argument("--package", metavar="DIR")
            for a in args:
                c.add_argument(a)
    pal = tools.add_parser("palette", help="the package's diagram palette as a diagram-skill profile")
    pal.add_argument("--package", metavar="DIR")
    pal.add_argument("--out", metavar="FILE")
    ds = tools.add_parser("design-system", help="the package's design system as one self-contained HTML page")
    ds.add_argument("--package", metavar="DIR")
    ds.add_argument("--sample", metavar="N", type=_positive,
                    help="draw at most N library renders per tag and per layout, and name the rest")
    ds.add_argument("out")
    ic = tools.add_parser("icons", help="web, PWA, Android and iOS icons from one square source")
    ic.add_argument("--package", metavar="DIR")
    ic.add_argument("--set", default=",".join(icons.SETS), help="comma separated: " + ", ".join(icons.SETS))
    ic.add_argument("source")
    ic.add_argument("out_dir")
    c = tools.add_parser("signature", help="a mail signature from the package's template and a person file")
    c.add_argument("--package", metavar="DIR")
    c.add_argument("person")
    c.add_argument("out_dir")
    return p


OFFICE = {"doc": (doc.build_docx, doc.check_docx, doc.render, doc.pdf),
          "sheet": (sheet.build_xlsx, sheet.check_xlsx, sheet.render, sheet.pdf)}


def _office(a):
    build, check, render, pdf = OFFICE[a.tool]
    if a.cmd == "build":
        build(Path(a.src), Path(a.out))
    elif a.cmd == "check":
        problems = check(Path(a.path))
        print("\n".join(problems) or "ok")
        return 1 if problems else 0
    elif a.cmd == "pdf":
        print(pdf(Path(a.path), Path(a.out_pdf)))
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
        if a.tool == "design-system":
            print(artifact.write_design_system(discover(a.package), Path(a.out), a.sample))
            return 0
        if a.tool == "signature":
            for p in signature.build(discover(a.package), Path(a.person), Path(a.out_dir)):
                print(p)
            return 0
        deck.use(discover(a.package))
        if a.tool == "icons":
            for p in icons.export(deck.package(), Path(a.source), Path(a.out_dir),
                                  [x for x in a.set.split(",") if x]):
                print(p)
            return 0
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
        elif a.cmd == "pdf":
            print(deck.pdf(Path(a.pptx), Path(a.out_pdf)))
        elif a.cmd == "artifact":
            print(artifact.write_deck(deck.package(), Path(a.deck), Path(a.out)))
    except (deck.DeckError, doc.DocError, sheet.SheetError, icons.IconError, signature.SignatureError, PackageError, FileNotFoundError) as e:
        sys.exit(str(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
