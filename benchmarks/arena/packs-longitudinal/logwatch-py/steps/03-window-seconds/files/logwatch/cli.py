"""Command line: run."""
import argparse
import sys

from . import engine, ingest, loader, notify
from .parsers import PARSERS


def main(argv=None):
    p = argparse.ArgumentParser(prog="logwatch")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--format", required=True, choices=sorted(PARSERS))
    run.add_argument("--rules", required=True)
    run.add_argument("logfile")
    args = p.parse_args(argv)

    rules = loader.load_file(args.rules)
    with open(args.logfile) as f:
        events = ingest.read_lines(args.format, f)
    alerts = engine.run(events, rules)
    for alert in alerts:
        print(notify.format_alert(alert))
    return 1 if alerts else 0
