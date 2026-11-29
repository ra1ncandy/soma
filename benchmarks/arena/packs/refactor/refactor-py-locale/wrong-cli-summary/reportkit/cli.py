"""python3 -m reportkit.cli render --data FILE [--template TEXT | --table COLS] [--plugin NAME ...]

--data is a JSON list of objects. --template renders once per row, one line each.
--table is a comma list of field:kind pairs, e.g. name:text,revenue:money.
--locale selects en (default), de or fr.
"""
import argparse
import json
import sys

from reportkit.locales import get_locale
from reportkit.plugins.loader import load_plugins
from reportkit.summary import summarize
from reportkit.table import ColumnSpec, render_table
from reportkit.template import render_template


def build_parser():
    p = argparse.ArgumentParser(prog="reportkit")
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("render")
    r.add_argument("--data", required=True)
    r.add_argument("--template")
    r.add_argument("--table")
    r.add_argument("--summary", action="store_true")
    r.add_argument("--plugin", action="append", default=[])
    r.add_argument("--locale", default="en")
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    try:
        locale = get_locale(args.locale)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    load_plugins(args.plugin)
    with open(args.data) as f:
        rows = json.load(f)
    if args.template:
        for row in rows:
            print(render_template(args.template, row, locale), file=out)
    if args.table:
        cols = []
        for part in args.table.split(","):
            field, _, kind = part.partition(":")
            cols.append(ColumnSpec(field, kind=kind or "text"))
        print(render_table(rows, cols, locale), file=out)
    if args.summary:
        for line in summarize(rows, get_locale("en")):
            print(line, file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
