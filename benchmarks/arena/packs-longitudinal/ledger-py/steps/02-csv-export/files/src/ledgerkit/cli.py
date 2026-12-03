"""Command line: show, export, rates."""
import argparse
import os

from . import config, export, loader, rates, render


def main(argv=None):
    p = argparse.ArgumentParser(prog="ledgerkit")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rates")
    show = sub.add_parser("show")
    show.add_argument("file")
    exp = sub.add_parser("export")
    exp.add_argument("file")
    exp.add_argument("--format", choices=config.ENABLED_FORMATS)
    exp.add_argument("--out", default=config.DEFAULT_OUT_DIR)
    args = p.parse_args(argv)

    if args.cmd == "rates":
        for code, bp in sorted(rates.RATES.items()):
            print("%-8s %5d" % (code, bp))
        return 0
    inv = loader.load_file(args.file)
    if args.cmd == "show":
        print(render.render_text(inv), end="")
        return 0
    formats = [args.format] if args.format else None
    os.makedirs(args.out, exist_ok=True)
    for name, text in export.export_all(inv, formats).items():
        path = os.path.join(args.out, "%s.%s" % (inv.number, name))
        with open(path, "w") as f:
            f.write(text)
        print(path)
    return 0
