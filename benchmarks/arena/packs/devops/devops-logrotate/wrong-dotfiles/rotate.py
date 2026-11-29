#!/usr/bin/env python3
"""Log rotation with exact retention semantics (see the task text)."""
import argparse
import configparser
import fnmatch
import gzip
import os
import re
import sys

ROT = re.compile(r"^(.+)\.([1-9][0-9]*)(\.gz)?$")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--now", type=int, required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    cp = configparser.ConfigParser(interpolation=None, delimiters=("=",), inline_comment_prefixes=None)
    cp.optionxform = str.lower
    cp.read(args.config, encoding="utf-8")

    def say(line):
        print(line)

    def rel(d, name):
        return d + "/" + name if d else name

    for section in cp.sections():
        sec = cp[section]
        spec = sec["glob"].strip()
        d, _, pat = spec.rpartition("/")
        R = int(sec.get("rotate", "4"))
        minsize = int(sec.get("minsize", "1"))
        maxage = int(sec["maxage"]) if "maxage" in sec else None
        compress = sec.get("compress", "no").strip().lower() == "yes"
        create = sec.get("create", "no").strip().lower() == "yes"
        dpath = os.path.join(args.root, d) if d else args.root
        if not os.path.isdir(dpath):
            continue
        live, rotated = {}, {}
        for name in sorted(os.listdir(dpath)):
            p = os.path.join(dpath, name)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            st = os.stat(p)
            m = ROT.match(name)
            if m:
                if (fnmatch.fnmatchcase(m.group(1), pat) and not m.group(1).startswith(".")):
                    rotated.setdefault(m.group(1), []).append([int(m.group(2)), bool(m.group(3)), name, st.st_mtime])
            elif fnmatch.fnmatchcase(name, pat) and not name.startswith("."):
                live[name] = (st.st_size, st.st_mtime)
        for base in sorted(set(live) | set(rotated)):
            ents = sorted(rotated.get(base, []), key=lambda e: (e[0], e[1]))

            def delete(name):
                say("delete " + rel(d, name))
                if not args.dry_run:
                    os.remove(os.path.join(dpath, name))

            def rename(old, new):
                say("rename %s -> %s" % (rel(d, old), rel(d, new)))
                if not args.dry_run:
                    os.rename(os.path.join(dpath, old), os.path.join(dpath, new))

            if base in live and live[base][0] >= minsize:
                if R == 0:
                    for e in ents:
                        delete(e[2])
                    ents = []
                    delete(base)
                else:
                    kept = []
                    for e in ents:
                        if e[0] >= R:
                            delete(e[2])
                        else:
                            kept.append(e)
                    shifted = []
                    for e in sorted(kept, key=lambda e: (-e[0], e[1])):
                        new = "%s.%d%s" % (base, e[0] + 1, ".gz" if e[1] else "")
                        rename(e[2], new)
                        shifted.append([e[0] + 1, e[1], new, e[3]])
                    rename(base, base + ".1")
                    shifted.append([1, False, base + ".1", live[base][1]])
                    ents = sorted(shifted, key=lambda e: (e[0], e[1]))
                if compress:
                    for e in ents:
                        if e[0] >= 2 and not e[1]:
                            say("compress " + rel(d, e[2]))
                            if not args.dry_run:
                                src = os.path.join(dpath, e[2])
                                with open(src, "rb") as f:
                                    data = f.read()
                                with open(src + ".gz", "wb") as f:
                                    f.write(gzip.compress(data, mtime=0))
                                os.utime(src + ".gz", (e[3], e[3]))
                                os.remove(src)
                            e[1] = True
                            e[2] += ".gz"
                if create:
                    say("create " + rel(d, base))
                    if not args.dry_run:
                        open(os.path.join(dpath, base), "wb").close()
            if maxage is not None:
                for e in sorted(ents, key=lambda e: (e[0], e[1])):
                    if e[3] < args.now - maxage * 86400:
                        delete(e[2])


if __name__ == "__main__":
    main()
