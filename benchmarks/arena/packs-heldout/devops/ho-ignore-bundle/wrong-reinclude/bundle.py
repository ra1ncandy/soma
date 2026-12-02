#!/usr/bin/env python3
"""List the files that go into a deployment bundle (gitignore semantics).

usage: python3 bundle.py ROOT IGNOREFILE
"""
import os
import re
import sys

POSIX = {
    "alpha": "a-zA-Z", "digit": "0-9", "alnum": "a-zA-Z0-9", "upper": "A-Z", "lower": "a-z",
    "space": " \\t\\n\\r\\f\\v", "blank": " \\t", "punct": "!-/:-@\\[-`{-~", "xdigit": "0-9A-Fa-f",
    "word": "a-zA-Z0-9_", "cntrl": "\\x00-\\x1f\\x7f", "print": " -~", "graph": "!-~",
}


def trim_trailing(s):
    last = None
    i = 0
    while i < len(s):
        c = s[i]
        if c == " ":
            if last is None:
                last = i
        else:
            if c == "\\":
                if i + 1 >= len(s):
                    return s
                i += 1
            last = None
        i += 1
    return s if last is None else s[:last]


def parse_class(g, i):
    """g[i] == '['. Returns (regex, next index) or (None, i) if there is no closing bracket."""
    j = i + 1
    neg = False
    if j < len(g) and g[j] in "!^":
        neg = True
        j += 1
    items = []
    first = True
    while True:
        if j >= len(g):
            return None, i
        c = g[j]
        if c == "]" and not first:
            j += 1
            break
        first = False
        if c == "[" and j + 1 < len(g) and g[j + 1] == ":":
            end = g.find(":]", j + 2)
            if end != -1:
                name = g[j + 2:end]
                if name not in POSIX:
                    return None, i
                items.append(POSIX[name])
                j = end + 2
                continue
        if c == "\\":
            j += 1
            if j >= len(g):
                return None, i
            c = g[j]
        # range?
        if j + 2 < len(g) and g[j + 1] == "-" and g[j + 2] != "]":
            hi = g[j + 2]
            k = j + 2
            if hi == "\\":
                k += 1
                if k >= len(g):
                    return None, i
                hi = g[k]
            if ord(hi) >= ord(c):
                items.append(re.escape(c) + "-" + re.escape(hi))
            j = k + 1
            continue
        items.append(re.escape(c))
        j += 1
    body = "".join(items)
    if not body:
        return ("[^/]" if neg else "(?!)"), j
    if neg:
        return "[^/" + body + "]", j
    return "(?=[^/])[" + body + "]", j


def glob_regex(g):
    """Translate a gitignore glob (wildmatch with WM_PATHNAME) to a regex string."""
    out = []
    i = 0
    n = len(g)
    while i < n:
        c = g[i]
        if c == "*":
            j = i
            while j < n and g[j] == "*":
                j += 1
            stars = j - i
            if stars >= 2 and (i == 0 or g[i - 1] == "/") and (j == n or g[j] == "/"):
                if j == n:
                    out.append(".*")
                    i = j
                else:
                    out.append("(?:.*/)?")
                    i = j + 1
                continue
            out.append("[^/]*")
            i = j
            continue
        if c == "?":
            out.append("[^/]")
        elif c == "[":
            rx, j = parse_class(g, i)
            if rx is None:
                return "(?!)"  # an unterminated bracket expression never matches
            else:
                out.append(rx)
                i = j
                continue
        elif c == "\\":
            i += 1
            out.append(re.escape(g[i]) if i < n else re.escape("\\"))
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


def load_patterns(path):
    pats = []
    try:
        with open(path, "rb") as f:
            data = f.read().decode("utf-8", "surrogateescape")
    except OSError:
        return pats
    for line in data.split("\n"):
        if not line or line.startswith("#"):
            continue
        line = trim_trailing(line)
        if not line:
            continue
        neg = False
        if line.startswith("!"):
            neg = True
            line = line[1:]
        dironly = False
        if line.endswith("/"):
            dironly = True
            line = line[:-1]
        if not line:
            continue
        anchored = "/" in line
        if line.startswith("/"):
            line = line[1:]
        rx = re.compile(glob_regex(line) + r"\Z", re.S)
        pats.append((neg, dironly, anchored, rx))
    return pats


def is_excluded(rel, isdir, pats):
    name = rel.rsplit("/", 1)[-1]
    res = False
    for neg, dironly, anchored, rx in pats:
        if dironly and not isdir:
            continue
        if rx.match(rel if anchored else name):
            res = not neg
    return res


def main():
    root, ignore = sys.argv[1], sys.argv[2]
    pats = load_patterns(ignore)
    out = []

    def walk(rel):
        full = os.path.join(root, rel) if rel else root
        with os.scandir(full) as it:
            entries = sorted(it, key=lambda e: e.name)
        for e in entries:
            r = rel + "/" + e.name if rel else e.name
            if e.is_symlink():
                continue
            if e.is_dir(follow_symlinks=False):
                walk(r)
            elif e.is_file(follow_symlinks=False):
                parts = r.split("/")
                res = False
                for k in range(1, len(parts) + 1):
                    for neg, dironly, anchored, rx in pats:
                        sub = "/".join(parts[:k])
                        if dironly and k == len(parts):
                            continue
                        if rx.match(sub if anchored else parts[k - 1]):
                            res = not neg
                if not res:
                    out.append(r)

    walk("")
    out.sort(key=lambda s: s.encode("utf-8", "surrogateescape"))
    w = sys.stdout.buffer
    for p in out:
        w.write(p.encode("utf-8", "surrogateescape") + b"\n")


main()
