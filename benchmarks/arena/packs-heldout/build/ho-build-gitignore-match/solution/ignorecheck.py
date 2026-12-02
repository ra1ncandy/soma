import re
import sys

USAGE = "usage: ignorecheck.py [-v] RULES_FILE < paths"


def ends_with_unescaped_slash(p):
    i, last = 0, False
    while i < len(p):
        if p[i] == "\\":
            i += 2
            last = False
        else:
            last = p[i] == "/"
            i += 1
    return last


def compile_pattern(p):
    """Return a compiled regex for the pattern, or None if it can never match."""
    out = []
    n = len(p)
    i = 0
    while i < n:
        c = p[i]
        if c == "\\":
            if i + 1 >= n:
                return None
            out.append(re.escape(p[i + 1]))
            i += 2
        elif c == "*":
            j = i
            while j < n and p[j] == "*":
                j += 1
            at_start = i == 0 or p[i - 1] == "/"
            if j - i >= 2 and at_start and (j == n or p[j] == "/"):
                if j == n:
                    out.append(".+")
                else:
                    out.append("(?:.*/)?")
                    j += 1
            else:
                out.append("[^/]*")
            i = j
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "[":
            k = i + 1
            neg = k < n and p[k] in "!^"
            if neg:
                k += 1
            parts = []
            first = True
            closed = False
            while k < n:
                ch = p[k]
                if ch == "]" and not first:
                    k += 1
                    closed = True
                    break
                if ch == "\\":
                    if k + 1 >= n:
                        return None
                    ch = p[k + 1]
                    k += 2
                else:
                    k += 1
                first = False
                if k + 1 < n and p[k] == "-" and p[k + 1] != "]":
                    h = p[k + 1]
                    if h == "\\":
                        if k + 2 >= n:
                            return None
                        h = p[k + 2]
                        k += 3
                    else:
                        k += 2
                    if ch <= h:
                        parts.append(re.escape(ch) + "-" + re.escape(h))
                else:
                    parts.append(re.escape(ch))
            if not closed:
                return None
            body = "".join(parts)
            if neg:
                out.append("[^" + body + "/]")
            elif body:
                out.append("(?!/)[" + body + "]")
            else:
                out.append("(?!)")
            i = k
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("".join(out), re.S)


def parse_rules(text):
    rules = []
    for lineno, line in enumerate(text.split("\n"), 1):
        if line.endswith("\r"):
            line = line[:-1]
        raw = line
        if line == "" or line[0] == "#":
            continue
        i, keep = 0, 0
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                i += 2
                keep = i
            elif line[i] == " ":
                i += 1
            else:
                i += 1
                keep = i
        p = line[:keep]
        if p == "":
            continue
        neg = p[0] == "!"
        if neg:
            p = p[1:]
            if p == "":
                continue
        dir_only = False
        if ends_with_unescaped_slash(p):
            p = p[:-1]
            dir_only = True
            if p == "":
                continue
        anchored = "/" in p
        if p.startswith("/"):
            p = p[1:]
            if p == "":
                continue
        rules.append((lineno, raw, neg, dir_only, anchored, compile_pattern(p)))
    return rules


def judge(rules, comps, is_dir):
    full = "/".join(comps)
    last = comps[-1]
    for rule in reversed(rules):
        lineno, raw, neg, dir_only, anchored, rx = rule
        if rx is None or (dir_only and not is_dir):
            continue
        if rx.fullmatch(full if anchored else last):
            return rule
    return None


def decide(rules, path):
    is_dir = path.endswith("/")
    comps = (path[:-1] if is_dir else path).split("/")
    for i in range(1, len(comps)):
        r = judge(rules, comps[:i], True)
        if r is not None and not r[2]:
            return "ignored", r
    r = judge(rules, comps, is_dir)
    if r is None:
        return "included", None
    return ("included" if r[2] else "ignored"), r


def valid(path):
    if path.startswith("/"):
        return False
    body = path[:-1] if path.endswith("/") else path
    return all(c not in ("", ".", "..") for c in body.split("/"))


def main(argv):
    verbose = False
    args = argv[1:]
    if args and args[0] == "-v":
        verbose = True
        args = args[1:]
    if len(args) != 1:
        sys.stderr.write(USAGE + "\n")
        return 2
    try:
        with open(args[0], "rb") as f:
            text = f.read().decode("utf-8", "surrogateescape")
    except OSError:
        sys.stderr.write("ignorecheck: cannot read %s\n" % args[0])
        return 1
    rules = parse_rules(text)
    data = sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
    out = []
    bad = False
    for path in data.split("\n"):
        if path == "":
            continue
        if not valid(path):
            bad = True
            status, why = "invalid", None
        else:
            status, rule = decide(rules, path)
            why = None if rule is None else "%d:%s" % (rule[0], rule[1])
        out.append(status + "\t" + path + (("\t" + (why or "-")) if verbose else "") + "\n")
    sys.stdout.buffer.write("".join(out).encode("utf-8", "surrogateescape"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
