#!/usr/bin/env python3
"""Render layered .env files into shell-safe NAME=value lines.

usage: python3 envrender.py FILE [FILE...]
"""
import re
import sys

NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SAFE_RE = re.compile(r"[A-Za-z0-9_./:@%+,=-]+\Z")


class EnvError(Exception):
    pass


class Source:
    """The text of one file, as a list of lines (without line terminators)."""

    def __init__(self, path, text):
        self.path = path
        self.lines = text.split("\n")
        if self.lines and self.lines[-1] == "":
            self.lines.pop()
        self.lines = [l[:-1] if l.endswith("\r") else l for l in self.lines]

    def err(self, lineno, msg):
        return EnvError("%s:%d: %s" % (self.path, lineno, msg))


def expand_name(text, i, env, src, lineno, dq):
    """text[i] is just after '$'. Returns (value, next index) for a $-expansion."""
    n = len(text)
    if i < n and text[i] == "{":
        m = NAME_RE.match(text, i + 1)
        if not m:
            raise src.err(lineno, "bad substitution")
        name = m.group(0)
        j = m.end()
        if j < n and text[j] == "}":
            return env.get(name, ""), j + 1
        op = None
        for cand in (":-", ":?", "-"):
            if text.startswith(cand, j):
                op = cand
                break
        if op is None:
            raise src.err(lineno, "bad substitution")
        j += len(op)
        # the word runs to the matching close brace
        word_start = j
        depth = 0
        while j < n:
            c = text[j]
            if c == "\\" and j + 1 < n:
                j += 2
                continue
            if c == "$" and j + 1 < n and text[j + 1] == "{":
                depth += 1
                j += 2
                continue
            if c == "}":
                if depth == 0:
                    break
                depth -= 1
            j += 1
        if j >= n:
            raise src.err(lineno, "unterminated ${")
        word = text[word_start:j]
        cur = env.get(name)
        if op == ":-":
            use_default = cur is None or cur == ""
        elif op == "-":
            use_default = cur is None
        else:
            if cur is None or cur == "":
                msg = expand_text(word, env, src, lineno, dq)
                raise src.err(lineno, "%s: %s" % (name, msg or "parameter is unset or empty"))
            return cur, j + 1
        if use_default:
            return expand_text(word, env, src, lineno, dq), j + 1
        return cur, j + 1
    m = NAME_RE.match(text, i)
    if m:
        return env.get(m.group(0), ""), m.end()
    return "$", i


def expand_text(text, env, src, lineno, dq=False):
    """Expand text from an unquoted or double-quoted value (dq: apply double-quote escapes)."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            d = text[i + 1]
            if d == "$":
                out.append("$")
                i += 2
                continue
            if d == "}":
                out.append("}")
                i += 2
                continue
            if dq and d in "\"\\":
                out.append(d)
                i += 2
                continue
            if dq and d == "n":
                out.append("\n")
                i += 2
                continue
            if dq and d == "t":
                out.append("\t")
                i += 2
                continue
            out.append(c)
            i += 1
            continue
        if c == "$":
            v, i = expand_name(text, i + 1, env, src, lineno, dq)
            out.append(v)
            continue
        out.append(c)
        i += 1
    return "".join(out)


def find_comment(rest):
    """Index of a ' #' / '\\t#' comment start in an unquoted value, or -1."""
    for k in range(1, len(rest)):
        if rest[k] == "#" and rest[k - 1] in " \t":
            return k
    return -1


def parse_file(src, env):
    lines = src.lines
    idx = 0
    while idx < len(lines):
        lineno = idx + 1
        line = lines[idx]
        idx += 1
        stripped = line.strip(" \t")
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)=", line)
        if not m:
            raise src.err(lineno, "not an assignment")
        name = m.group(1)
        rest = line[m.end():]
        c = find_comment(rest)
        rest_nc = rest if c == -1 else rest[:c]
        rest = rest.lstrip(" \t")
        if rest.startswith("'") or rest.startswith('"'):
            q = rest[0]
            buf = []
            cur = rest[1:]
            start_line = lineno
            while True:
                # scan cur for the closing quote
                k = 0
                closed = False
                while k < len(cur):
                    ch = cur[k]
                    if q == '"' and ch == "\\" and k + 1 < len(cur):
                        buf.append(cur[k:k + 2])
                        k += 2
                        continue
                    if ch == q:
                        closed = True
                        break
                    buf.append(ch)
                    k += 1
                if closed:
                    tail = cur[k + 1:]
                    break
                buf.append("\n")
                if idx >= len(lines):
                    raise src.err(start_line, "unterminated quote")
                cur = lines[idx]
                idx += 1
            t = tail.strip(" \t")
            if t and not t.startswith("#"):
                raise src.err(lineno, "unexpected text after closing quote")
            raw = "".join(buf)
            if q == "'":
                env[name] = raw
            else:
                env[name] = expand_text(raw, env, src, start_line, dq=True)
        else:
            env[name] = expand_text(rest_nc.strip(" \t"), env, src, lineno)


def quote(v):
    if SAFE_RE.match(v):
        return v
    return "'" + v.replace("'", "'\\''") + "'"


def main():
    files = sys.argv[1:]
    if not files:
        sys.stderr.write("usage: envrender.py FILE [FILE...]\n")
        sys.exit(2)
    env = {}
    try:
        for path in files:
            try:
                with open(path, "rb") as f:
                    text = f.read().decode("utf-8", "surrogateescape")
            except OSError as e:
                raise EnvError("%s: %s" % (path, e.strerror))
            parse_file(Source(path, text), env)
    except EnvError as e:
        sys.stderr.write("envrender: %s\n" % e)
        sys.exit(2)
    out = []
    for name in sorted(env, key=lambda s: s.encode()):
        out.append("%s=%s\n" % (name, quote(env[name])))
    sys.stdout.buffer.write("".join(out).encode("utf-8", "surrogateescape"))


main()
