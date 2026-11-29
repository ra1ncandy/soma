"""Tiny linter: no tabs, no trailing whitespace, lines <= 79 characters, TODOs carry a ticket."""
import os
import re
import sys


def check(path):
    problems = []
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if text and not text.endswith("\n"):
        problems.append((len(text.splitlines()), "no newline at end of file"))
    for n, line in enumerate(text.split("\n"), 1):
        if "\t" in line:
            problems.append((n, "tab character"))
        if line != line.rstrip():
            problems.append((n, "trailing whitespace"))
        if len(line) > 79:
            problems.append((n, "line longer than 79 characters"))
        if re.search(r"TODO(?!\(#[0-9]+\))", line):
            problems.append((n, "TODO without a ticket, write TODO(#123)"))
    return problems


def main(argv):
    bad = 0
    for root in argv[1:]:
        for dp, dn, fn in os.walk(root):
            dn.sort()
            for f in sorted(fn):
                if f.endswith(".py"):
                    p = os.path.join(dp, f)
                    for n, msg in check(p):
                        print("%s:%d: %s" % (p, n, msg))
                        bad += 1
    if bad:
        print("%d problem(s)" % bad)
        return 1
    print("lint ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
