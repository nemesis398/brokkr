"""brokkr's command line.

    python3 -m brokkr deck build [--package DIR] DECK.yaml OUT.pptx
    python3 -m brokkr deck check [--package DIR] DECK.pptx
    python3 -m brokkr deck fields [--package DIR] KIT#SLIDE
    python3 -m brokkr deck render [--package DIR] DECK.pptx OUT_DIR

Without --package it takes BROKKR_PACKAGE, then the package brokkr is vendored into.
"""
import argparse
import sys
from pathlib import Path

from . import deck
from .package import PackageError, discover


def _parser():
    p = argparse.ArgumentParser(prog="python3 -m brokkr", description=__doc__.splitlines()[0])
    tools = p.add_subparsers(dest="tool", required=True)
    d = tools.add_parser("deck", help="pptx decks on the package's master")
    cmds = d.add_subparsers(dest="cmd", required=True)
    for name, args in (("build", ("deck", "out")), ("check", ("pptx",)), ("fields", ("ref",)),
                       ("render", ("pptx", "out_dir"))):
        c = cmds.add_parser(name)
        c.add_argument("--package", metavar="DIR")
        for a in args:
            c.add_argument(a)
    return p


def main(argv=None):
    a = _parser().parse_args(argv)
    try:
        deck.use(discover(a.package))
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
    except (deck.DeckError, PackageError, FileNotFoundError) as e:
        sys.exit(str(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
