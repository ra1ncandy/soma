"""Expected content of a backup of a tree: {relative path (bytes): file bytes, or None for a directory}."""
import os
import re


def translate(p):
    out = []
    i = 0
    while i < len(p):
        c = p[i]
        if c == "*":
            if p[i:i + 2] == "**":
                out.append(".*")
                i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "[":
            j = i + 1
            if j < len(p) and p[j] == "!":
                j += 1
            if j < len(p) and p[j] == "]":
                j += 1
            while j < len(p) and p[j] != "]":
                j += 1
            if j >= len(p):
                out.append(re.escape("["))
                i += 1
            else:
                body = p[i + 1:j]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append("(?!/)[" + body.replace("\\", "\\\\") + "]")
                i = j + 1
        else:
            out.append(re.escape(c))
            i += 1
    return "".join(out)


def rules(srcroot):
    path = os.path.join(srcroot, b".backupignore")
    if not os.path.isfile(path):
        return []
    text = open(path, "rb").read().decode("utf-8", "surrogateescape")
    out = []
    for line in text.split("\n"):
        if not line or line.startswith("#"):
            continue
        dir_only = line.endswith("/")
        pat = line[:-1] if dir_only else line
        if not pat:
            continue
        out.append((re.compile(translate(pat), re.S), "/" in pat, dir_only))
    return out


def expected(srcroot):
    rs = rules(srcroot)
    out = {}

    def excluded(rel, isdir):
        for rx, anchored, dir_only in rs:
            if dir_only and not isdir:
                continue
            target = rel if anchored else rel.rsplit("/", 1)[-1]
            if rx.fullmatch(target):
                return True
        return False

    def walk(absdir, rel):
        for name in sorted(os.listdir(absdir)):
            ap = os.path.join(absdir, name)
            r = (rel + "/" if rel else "") + os.fsdecode(name)
            isdir = os.path.isdir(ap)
            if r != ".backupignore" and excluded(r, isdir):
                continue
            key = os.fsencode(r)
            if isdir:
                out[key] = None
                walk(ap, r)
            else:
                out[key] = open(ap, "rb").read()

    walk(srcroot, "")
    return out
