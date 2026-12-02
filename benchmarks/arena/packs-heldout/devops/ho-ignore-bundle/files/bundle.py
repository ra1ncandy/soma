#!/usr/bin/env python3
"""List the files that go into a deployment bundle.

usage: python3 bundle.py ROOT IGNOREFILE

Prints every file under ROOT that is not excluded by IGNOREFILE, one path per line.
First draft: only understands plain names and simple wildcards.
"""
import fnmatch
import os
import sys


def load_patterns(path):
    pats = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    pats.append(line)
    except OSError:
        pass
    return pats


def excluded(rel, pats):
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(name, p) for p in pats)


def main():
    root, ignore = sys.argv[1], sys.argv[2]
    pats = load_patterns(ignore)
    out = []
    for dp, dn, fn in os.walk(root):
        for f in fn:
            rel = os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/")
            if not excluded(rel, pats):
                out.append(rel)
    for p in sorted(out):
        print(p)


main()
