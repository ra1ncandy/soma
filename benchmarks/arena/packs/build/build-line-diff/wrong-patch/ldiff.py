import os
import re
import sys
import tempfile

USAGE = "ldiff: usage: ldiff.py diff [-U N] OLD NEW | patch [-R] [--dry-run] TARGET PATCH | stats PATCH"
MARKER = b"\\ No newline at end of file"


class Fail(Exception):
    def __init__(self, msg, code):
        Exception.__init__(self, msg)
        self.code = code


def read_file(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        raise Fail("ldiff: cannot read %s" % path, 2)


def split_lines(data):
    lines, pos = [], 0
    while pos < len(data):
        i = data.find(b"\n", pos)
        if i < 0:
            lines.append((data[pos:], False))
            break
        lines.append((data[pos:i], True))
        pos = i + 1
    return lines


def myers(x, y):
    n, m = len(x), len(y)
    if n == 0:
        return [("+", t) for t in y]
    if m == 0:
        return [("-", t) for t in x]
    mx = n + m
    off = mx + 1
    V = [0] * (2 * mx + 3)
    trace = []
    found = None
    for d in range(mx + 1):
        trace.append(V[off - d - 1: off + d + 2])
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and V[off + k - 1] < V[off + k + 1]):
                xx = V[off + k + 1]
            else:
                xx = V[off + k - 1] + 1
            yy = xx - k
            while xx < n and yy < m and x[xx] == y[yy]:
                xx += 1
                yy += 1
            V[off + k] = xx
            if xx >= n and yy >= m:
                found = d
                break
        if found is not None:
            break
    ops = []
    xx, yy = n, m
    for d in range(found, 0, -1):
        tv = trace[d]
        k = xx - yy
        if k == -d or (k != d and tv[k - 1 + d + 1] < tv[k + 1 + d + 1]):
            pk = k + 1
        else:
            pk = k - 1
        px = tv[pk + d + 1]
        py = px - pk
        sx, sy = (px, py + 1) if pk == k + 1 else (px + 1, py)
        while xx > sx and yy > sy:
            xx -= 1
            yy -= 1
            ops.append((" ", x[xx]))
        ops.append(("+", y[py]) if pk == k + 1 else ("-", x[px]))
        xx, yy = px, py
    while xx > 0 and yy > 0:
        xx -= 1
        yy -= 1
        ops.append((" ", x[xx]))
    ops.reverse()
    return ops


def edit_script(a, b):
    n, m = len(a), len(b)
    p = 0
    while p < n and p < m and a[p] == b[p]:
        p += 1
    s = 0
    while s < n - p and s < m - p and a[n - 1 - s] == b[m - 1 - s]:
        s += 1
    ops = [(" ", a[i]) for i in range(p)]
    ops += myers(a[p:n - s], b[p:m - s])
    ops += [(" ", a[n - s + i]) for i in range(s)]
    return ops


def render_hunks(ops, ctx):
    changed = [i for i, o in enumerate(ops) if o[0] != " "]
    if not changed:
        return b""
    # group changed op indexes: same hunk when at most 2*ctx unchanged ops lie between
    groups, cur = [], [changed[0], changed[0]]
    for i in changed[1:]:
        if i - cur[1] - 1 <= 2 * ctx:
            cur[1] = i
        else:
            groups.append(cur)
            cur = [i, i]
    groups.append(cur)
    old_before, new_before = [0], [0]
    for c, _ in ops:
        old_before.append(old_before[-1] + (c != "+"))
        new_before.append(new_before[-1] + (c != "-"))
    out = []
    for lo, hi in groups:
        for _ in range(ctx):
            if lo > 0 and ops[lo - 1][0] == " ":
                lo -= 1
        for _ in range(ctx):
            if hi + 1 < len(ops) and ops[hi + 1][0] == " ":
                hi += 1
        part = ops[lo:hi + 1]
        b = sum(1 for c, _ in part if c != "+")
        d = sum(1 for c, _ in part if c != "-")
        a_start = old_before[lo] + 1 if b else old_before[lo]
        c_start = new_before[lo] + 1 if d else new_before[lo]
        out.append(b"@@ -%d,%d +%d,%d @@\n" % (a_start, b, c_start, d))
        i = 0
        while i < len(part):
            if part[i][0] == " ":
                run = [part[i]]
                i += 1
            else:
                j = i
                while j < len(part) and part[j][0] != " ":
                    j += 1
                run = [o for o in part[i:j] if o[0] == "-"] + [o for o in part[i:j] if o[0] == "+"]
                i = j
            for c, (text, nl) in run:
                out.append(c.encode() + text + b"\n")
                if not nl:
                    out.append(MARKER + b"\n")
    return b"".join(out)


def parse_patch(data, reverse=False):
    """-> list of (start_index0, old_lines, new_lines, added, removed)"""
    parts = data.split(b"\n") if data else []
    if parts and parts[-1] == b"":
        parts.pop()
    total = len(parts)

    def bad(line):
        raise Fail("ldiff: malformed patch at line %d" % line, 2)
    i = 0
    if total and parts[0].startswith(b"--- "):
        if total < 2 or not parts[1].startswith(b"+++ "):
            bad(2)
        i = 2
    hunks = []
    prev_end = 1
    while i < total:
        m = re.fullmatch(rb"@@ -([0-9]+),([0-9]+) \+([0-9]+),([0-9]+) @@", parts[i])
        if not m:
            bad(i + 1)
        A, B, C, D = [int(g) for g in m.groups()]
        hdr = i + 1
        pa, pb = (C, D) if reverse else (A, B)
        if pb > 0 and pa == 0:
            bad(hdr)
        start = pa if pb > 0 else pa + 1
        if start < prev_end:
            bad(hdr)
        prev_end = start + pb
        i += 1
        old, new = [], []
        nold = nnew = 0
        added = removed = 0
        can_mark = False
        last = None
        while nold < B or nnew < D:
            if i >= total:
                bad(total + 1)
            ln = parts[i]
            if ln == MARKER:
                if not can_mark:
                    bad(i + 1)
                if last == " ":
                    old[-1] = (old[-1][0], False)
                    new[-1] = (new[-1][0], False)
                elif last == "-":
                    old[-1] = (old[-1][0], False)
                else:
                    new[-1] = (new[-1][0], False)
                can_mark = False
                i += 1
                continue
            c = ln[:1]
            if c == b" " and nold < B and nnew < D:
                old.append((ln[1:], True))
                new.append((ln[1:], True))
                nold += 1
                nnew += 1
            elif c == b"-" and nold < B:
                old.append((ln[1:], True))
                nold += 1
                removed += 1
            elif c == b"+" and nnew < D:
                new.append((ln[1:], True))
                nnew += 1
                added += 1
            else:
                bad(i + 1)
            last = c.decode()
            can_mark = True
            i += 1
        if i < total and parts[i] == MARKER and can_mark:
            if last == " ":
                old[-1] = (old[-1][0], False)
                new[-1] = (new[-1][0], False)
            elif last == "-":
                old[-1] = (old[-1][0], False)
            else:
                new[-1] = (new[-1][0], False)
            i += 1
        if reverse:
            old, new, added, removed = new, old, removed, added
        hunks.append((start - 1, old, new, added, removed))
    return hunks


def apply_patch(target, hunks):
    out, cur = [], 0
    for k, (start, old, new, _a, _r) in enumerate(hunks, 1):
        if start > len(target) or start + len(old) > len(target) or target[start:start + len(old)] != old:
            found = None
            for off in range(1, 60):
                for cand in (start - off, start + off):
                    if cand >= cur and cand + len(old) <= len(target) and target[cand:cand + len(old)] == old:
                        found = cand
                        break
                if found is not None:
                    break
            if found is None:
                raise Fail("ldiff: hunk %d does not apply" % k, 1)
            start = found
        out += target[cur:start]
        out += new
        cur = start + len(old)
    out += target[cur:]
    return out


def parse_args(cmd, rest):
    ctx, reverse, dry = 3, False, False
    pos = []
    i = 0
    while i < len(rest):
        a = rest[i]
        if cmd == "diff" and a == "-U":
            if i + 1 >= len(rest) or not re.fullmatch(r"[0-9]+", rest[i + 1]) or int(rest[i + 1]) > 50:
                raise Fail(USAGE, 2)
            ctx = int(rest[i + 1])
            i += 2
        elif cmd == "patch" and a == "-R":
            reverse = True
            i += 1
        elif cmd == "patch" and a == "--dry-run":
            dry = True
            i += 1
        elif a.startswith("-") and a != "-":
            raise Fail(USAGE, 2)
        else:
            pos = rest[i:]
            break
    want = {"diff": 2, "patch": 2, "stats": 1}[cmd]
    if len(pos) != want or any(p.startswith("-") and p != "-" for p in pos):
        raise Fail(USAGE, 2)
    return ctx, reverse, dry, pos


def main(argv):
    if not argv or argv[0] not in ("diff", "patch", "stats"):
        raise Fail(USAGE, 2)
    cmd = argv[0]
    ctx, reverse, dry, pos = parse_args(cmd, argv[1:])
    if cmd == "diff":
        old, new = read_file(pos[0]), read_file(pos[1])
        if old == new:
            return 0
        ops = edit_script(split_lines(old), split_lines(new))
        body = b"--- " + pos[0].encode("utf-8", "surrogateescape") + b"\n+++ " + pos[1].encode("utf-8", "surrogateescape") + b"\n"
        sys.stdout.buffer.write(body + render_hunks(ops, ctx))
        sys.stdout.buffer.flush()
        return 1
    if cmd == "stats":
        hunks = parse_patch(read_file(pos[0]))
        print("hunks=%d added=%d removed=%d" % (len(hunks), sum(h[3] for h in hunks), sum(h[4] for h in hunks)))
        return 0
    target_path, patch_path = pos
    patch_data = read_file(patch_path)
    target = read_file(target_path)
    hunks = parse_patch(patch_data, reverse)
    result = apply_patch(split_lines(target), hunks)
    if dry:
        return 0
    data = b"".join(t + (b"\n" if nl else b"") for t, nl in result)
    d = os.path.dirname(os.path.abspath(target_path))
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".ldiff-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, os.stat(target_path).st_mode & 0o7777)
        except OSError:
            pass
        os.replace(tmp, target_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Fail as e:
        sys.stdout.flush()
        sys.stderr.write(str(e) + "\n")
        sys.exit(e.code)
