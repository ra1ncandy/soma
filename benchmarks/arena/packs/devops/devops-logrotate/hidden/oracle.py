"""Model of the rotation rules: files is {relpath: (plain bytes, mtime)}; a name ending in .gz stands
for a gzip of those bytes. Returns the new model and the lines that must be printed."""
import fnmatch
import re

ROT = re.compile(r"^(.+)\.([1-9][0-9]*)(\.gz)?$")


def simulate(files, dirs, sections, now):
    files = dict(files)
    out = []
    for s in sections:
        d, _, pat = s["glob"].rpartition("/")
        prefix = d + "/" if d else ""
        if d and d not in dirs:
            continue
        in_dir = [p[len(prefix):] for p in files if p.startswith(prefix) and "/" not in p[len(prefix):]]
        rotated = {}
        live = []
        for name in in_dir:
            m = ROT.match(name)
            if m:
                if fnmatch.fnmatchcase(m.group(1), pat):
                    rotated.setdefault(m.group(1), []).append(name)
            elif fnmatch.fnmatchcase(name, pat):
                live.append(name)
        for base in sorted(set(live) | set(rotated)):
            def key(name):
                m = ROT.match(name)
                return (int(m.group(2)), name.endswith(".gz"))

            cur = sorted(rotated.get(base, []), key=key)
            due = base in live and len(files[prefix + base][0]) >= s.get("minsize", 1)
            if due:
                R = s.get("rotate", 4)
                if R == 0:
                    for n in cur:
                        out.append("delete " + prefix + n)
                        del files[prefix + n]
                    out.append("delete " + prefix + base)
                    del files[prefix + base]
                    cur = []
                else:
                    survivors = []
                    for n in cur:
                        if key(n)[0] >= R:
                            out.append("delete " + prefix + n)
                            del files[prefix + n]
                        else:
                            survivors.append(n)
                    moved = []
                    for n in sorted(survivors, key=lambda n: (-key(n)[0], key(n)[1])):
                        k, gz = key(n)
                        new = "%s.%d%s" % (base, k + 1, ".gz" if gz else "")
                        out.append("rename %s%s -> %s%s" % (prefix, n, prefix, new))
                        files[prefix + new] = files.pop(prefix + n)
                        moved.append(new)
                    out.append("rename %s%s -> %s%s.1" % (prefix, base, prefix, base))
                    files[prefix + base + ".1"] = files.pop(prefix + base)
                    cur = sorted(moved + [base + ".1"], key=key)
                if s.get("compress"):
                    nxt = []
                    for n in cur:
                        if key(n)[0] >= 2 and not n.endswith(".gz"):
                            out.append("compress " + prefix + n)
                            files[prefix + n + ".gz"] = files.pop(prefix + n)
                            n += ".gz"
                        nxt.append(n)
                    cur = nxt
                if s.get("create"):
                    out.append("create " + prefix + base)
                    files[prefix + base] = (b"", now)
            if s.get("maxage") is not None:
                for n in sorted(cur, key=key):
                    if files[prefix + n][1] < now - s["maxage"] * 86400:
                        out.append("delete " + prefix + n)
                        del files[prefix + n]
    return files, out
