#!/usr/bin/env python3
"""backup.py create SRC ARCHIVE | verify ARCHIVE | restore ARCHIVE DEST"""
import fnmatch
import hashlib
import os
import re
import struct
import sys
import zlib

MAGIC = b"SOMABK1\n"


class Pat:
    def __init__(self, t):
        self.pattern_text = t

    def fullmatch(self, target):
        return fnmatch.fnmatchcase(target, self.pattern_text)


class Corrupt(Exception):
    pass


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


def load_rules(src):
    path = os.path.join(src, b".backupignore")
    if not os.path.isfile(path):
        return []
    text = open(path, "rb").read().decode("utf-8", "surrogateescape")
    rules = []
    for line in text.split("\n"):
        if not line or line.startswith("#"):
            continue
        dir_only = line.endswith("/")
        pat = line[:-1] if dir_only else line
        if pat:
            rules.append((Pat(pat), "/" in pat, dir_only))
    return rules


def collect(src):
    rules = load_rules(src)
    entries = []

    def excluded(rel, isdir):
        for rx, anchored, dir_only in rules:
            if dir_only and not isdir:
                continue
            if rx.fullmatch(rel if anchored else rel.rsplit("/", 1)[-1]):
                return True
        return False

    def walk(absdir, rel):
        for name in os.listdir(absdir):
            ap = os.path.join(absdir, name)
            r = (rel + "/" if rel else "") + os.fsdecode(name)
            isdir = os.path.isdir(ap)
            if r != ".backupignore" and excluded(r, isdir):
                continue
            if isdir:
                entries.append((os.fsencode(r), b"D", b""))
                walk(ap, r)
            else:
                with open(ap, "rb") as f:
                    entries.append((os.fsencode(r), b"F", f.read()))

    walk(src, "")
    entries.sort(key=lambda e: e[0])
    return entries


def create(src, archive):
    payload = b"".join(kind + struct.pack(">Q", len(p)) + p + struct.pack(">Q", len(d)) + d for p, kind, d in collect(src))
    body = MAGIC + zlib.compress(payload, 9)
    with open(archive, "wb") as f:
        f.write(body + hashlib.sha256(body).digest())


def read_archive(archive):
    try:
        with open(archive, "rb") as f:
            blob = f.read()
    except OSError as e:
        raise Corrupt(str(e))
    if len(blob) < len(MAGIC) + 32 or not blob.startswith(MAGIC):
        raise Corrupt("not an archive")
    body, digest = blob[:-32], blob[-32:]
    if hashlib.sha256(body).digest() != digest:
        raise Corrupt("checksum mismatch")
    try:
        d = zlib.decompressobj()
        payload = d.decompress(body[len(MAGIC):]) + d.flush()
        if not d.eof or d.unused_data:
            raise Corrupt("bad stream")
    except zlib.error as e:
        raise Corrupt(str(e))
    entries, pos = [], 0
    try:
        while pos < len(payload):
            kind = payload[pos:pos + 1]
            (n,) = struct.unpack(">Q", payload[pos + 1:pos + 9])
            path = payload[pos + 9:pos + 9 + n]
            pos += 9 + n
            (m,) = struct.unpack(">Q", payload[pos:pos + 8])
            data = payload[pos + 8:pos + 8 + m]
            pos += 8 + m
            if kind not in (b"F", b"D") or len(path) != n or len(data) != m:
                raise Corrupt("bad entry")
            entries.append((path, kind, data))
    except struct.error:
        raise Corrupt("truncated entry")
    return entries


def restore(archive, dest):
    entries = read_archive(archive)
    if os.path.exists(dest):
        if not os.path.isdir(dest) or os.listdir(dest):
            print("restore: destination exists and is not an empty directory", file=sys.stderr)
            return 4
    os.makedirs(dest, exist_ok=True)
    for path, kind, data in entries:
        if path.startswith(b"/") or b".." in path.split(b"/"):
            raise Corrupt("unsafe path")
        target = os.path.join(os.fsencode(dest), path)
        if kind == b"D":
            os.makedirs(target, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(data)
    return 0


def main(argv):
    try:
        if len(argv) == 4 and argv[1] == "create" and os.path.isdir(argv[2]):
            create(os.fsencode(argv[2]), argv[3])
            return 0
        if len(argv) == 3 and argv[1] == "verify":
            read_archive(argv[2])
            return 0
        if len(argv) == 4 and argv[1] == "restore":
            return restore(argv[2], argv[3])
    except Corrupt as e:
        print("backup: corrupt archive: %s" % e, file=sys.stderr)
        return 3
    print("usage: backup.py create SRC ARCHIVE | verify ARCHIVE | restore ARCHIVE DEST", file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv))
