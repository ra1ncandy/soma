import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ws = sys.argv[1]
USAGE = b"ldiff: usage: ldiff.py diff [-U N] OLD NEW | patch [-R] [--dry-run] TARGET PATCH | stats PATCH\n"
MARK = b"\\ No newline at end of file"


def lines_of(data):
    out, pos = [], 0
    while pos < len(data):
        i = data.find(b"\n", pos)
        if i < 0:
            out.append((data[pos:], False))
            break
        out.append((data[pos:i], True))
        pos = i + 1
    return out


def join(lines):
    return b"".join(t + (b"\n" if nl else b"") for t, nl in lines)


def lcs_len(a, b):
    n, m = len(a), len(b)
    p = 0
    while p < n and p < m and a[p] == b[p]:
        p += 1
    s = 0
    while s < n - p and s < m - p and a[n - 1 - s] == b[m - 1 - s]:
        s += 1
    x, y = a[p:n - s], b[p:m - s]
    prev = [0] * (len(y) + 1)
    for i in range(len(x)):
        cur = [0] * (len(y) + 1)
        xi = x[i]
        for j in range(len(y)):
            cur[j + 1] = prev[j] + 1 if xi == y[j] else (prev[j + 1] if prev[j + 1] > cur[j] else cur[j])
        prev = cur
    return p + s + prev[-1]


def check_diff(old, new, out, ctx, oname, nname):
    """Return None if `out` is a valid minimal diff of old to new with context ctx, else a reason."""
    if not out.endswith(b"\n"):
        return "output does not end with a newline"
    ls = out[:-1].split(b"\n")
    if len(ls) < 2 or ls[0] != b"--- " + oname or ls[1] != b"+++ " + nname:
        return "bad header lines %r" % (ls[:2],)
    oldl, newl = lines_of(old), lines_of(new)
    i, delta = 2, 0
    cur_old = 0  # old lines consumed (end of previous hunk)
    out_lines = []
    nadd = nrem = 0
    hunks = []
    while i < len(ls):
        m = re.fullmatch(rb"@@ -([0-9]+),([0-9]+) \+([0-9]+),([0-9]+) @@", ls[i])
        if not m:
            return "line %d: expected a hunk header, got %r" % (i + 1, ls[i][:40])
        A, B, C, D = [int(g) for g in m.groups()]
        i += 1
        body = []  # (op, text, nl)
        nb = nd = 0
        while nb < B or nd < D:
            if i >= len(ls):
                return "hunk ends early"
            ln = ls[i]
            c = ln[:1]
            if c == b" ":
                nb += 1
                nd += 1
            elif c == b"-":
                nb += 1
            elif c == b"+":
                nd += 1
            else:
                return "line %d: bad hunk line %r" % (i + 1, ln[:40])
            if nb > B or nd > D:
                return "line %d: hunk has more lines than its header says" % (i + 1)
            body.append([c, ln[1:], True])
            i += 1
            if i < len(ls) and ls[i] == MARK:
                body[-1][2] = False
                i += 1
        if i < len(ls) and ls[i] == MARK:
            return "line %d: stray marker" % (i + 1)
        if not body:
            return "empty hunk"
        start0 = A - 1 if B > 0 else A
        if B > 0 and A < 1:
            return "bad old start"
        if start0 < cur_old:
            return "hunks overlap or are out of order"
        if C != (start0 + delta + 1 if D > 0 else start0 + delta):
            return "new start %d is wrong in hunk at old line %d" % (C, A)
        oldside = [(t, nl) for c, t, nl in body if c in (b" ", b"-")]
        if oldl[start0:start0 + len(oldside)] != oldside:
            return "hunk at old line %d does not match the old file" % A
        out_lines += oldl[cur_old:start0]
        out_lines += [(t, nl) for c, t, nl in body if c in (b" ", b"+")]
        gap = start0 - cur_old
        cur_old = start0 + len(oldside)
        delta += D - B
        hunks.append((body, start0, gap))
        nadd += sum(1 for c, _, _ in body if c == b"+")
        nrem += sum(1 for c, _, _ in body if c == b"-")
    out_lines += oldl[cur_old:]
    if out_lines != newl or join(out_lines) != new:
        return "applying the diff to OLD does not give NEW"
    if not hunks:
        return "no hunks"
    if nadd + nrem != len(oldl) + len(newl) - 2 * lcs_len(oldl, newl):
        return "edit script is not minimal: %d removed + %d added, minimum is %d" % (
            nrem, nadd, len(oldl) + len(newl) - 2 * lcs_len(oldl, newl))
    # layout of hunks
    for hi, (body, start0, gap) in enumerate(hunks):
        ops = [c for c, _, _ in body]
        first = next((k for k, c in enumerate(ops) if c != b" "), None)
        last = max((k for k, c in enumerate(ops) if c != b" "), default=None)
        if first is None:
            return "hunk without changes"
        lead, trail = first, len(ops) - 1 - last
        if hi == 0:
            avail_lead = start0 + lead  # old lines before the first change
            if lead != min(ctx, avail_lead):
                return "hunk %d has %d leading context lines, expected %d" % (hi + 1, lead, min(ctx, avail_lead))
        else:
            if lead != ctx:
                return "hunk %d has %d leading context lines, expected %d" % (hi + 1, lead, ctx)
            # the unchanged lines between the previous hunk's last change and this one's first change
            prev_trail = hunks[hi - 1][3] if len(hunks[hi - 1]) > 3 else None
        # runs inside the hunk
        k, seen_plus = 0, False
        run_start = None
        gaps = 0
        while k < len(ops):
            if ops[k] == b" ":
                k += 1
                seen_plus = False
                continue
            j = k
            seen_plus = False
            while j < len(ops) and ops[j] != b" ":
                if ops[j] == b"+":
                    seen_plus = True
                elif seen_plus:
                    return "removed line after an added line within a change"
                j += 1
            nxt = j
            while nxt < len(ops) and ops[nxt] == b" ":
                nxt += 1
            if nxt < len(ops) and nxt - j > 2 * ctx:
                return "changes more than 2N unchanged lines apart share a hunk"
            k = j
    # trailing context and the gaps between hunks, from the old file
    for hi, (body, start0, gap) in enumerate(hunks):
        ops = [c for c, _, _ in body]
        last = max(k for k, c in enumerate(ops) if c != b" ")
        trail = len(ops) - 1 - last
        old_end = start0 + sum(1 for c in ops if c in (b" ", b"-"))
        if hi == len(hunks) - 1:
            after = len(oldl) - (old_end - trail)  # old lines after the last change
            if trail != min(ctx, after):
                return "last hunk has %d trailing context lines, expected %d" % (trail, min(ctx, after))
        else:
            nb = hunks[hi + 1][0]
            nlead = next(k for k, c in enumerate([c for c, _, _ in nb]) if c != b" ")
            between = hunks[hi + 1][2]  # old lines between this hunk's end and the next hunk's start
            if trail != ctx:
                return "hunk %d has %d trailing context lines, expected %d" % (hi + 1, trail, ctx)
            if between + trail + nlead <= 2 * ctx:
                return "adjacent hunks should have been merged (gap of %d unchanged lines)" % (between + trail + nlead)
    return None


# ---- test machinery ---------------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="grade-")
work = os.path.join(tmp, "ws")
failures = []


def runner(prog):
    def run(args, cwd, stdin=b"", timeout=60):
        return subprocess.run(["python3", prog] + args, cwd=cwd, capture_output=True, timeout=timeout, input=stdin)
    return run


def mkdir(name):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    return d


def wr(d, name, data):
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)


def rd(d, name):
    with open(os.path.join(d, name), "rb") as f:
        return f.read()


def listing(d):
    return sorted(os.listdir(d))


def alt_text(rng, n, alphabet, nl_end=True):
    ls = [rng.choice(alphabet) for _ in range(n)]
    if not ls:
        return b""
    return b"\n".join(ls) + (b"\n" if nl_end else b"")


def mutate(rng, data, alphabet):
    ls = data.split(b"\n")
    if ls and ls[-1] == b"":
        ls.pop()
        endnl = True
    else:
        endnl = False
    for _ in range(rng.randint(0, 6)):
        r = rng.random()
        pos = rng.randint(0, len(ls))
        if r < 0.4 and ls:
            del ls[min(pos, len(ls) - 1)]
        elif r < 0.8:
            ls.insert(pos, rng.choice(alphabet))
        elif ls:
            ls[min(pos, len(ls) - 1)] = rng.choice(alphabet)
    if rng.random() < 0.2:
        endnl = not endnl
    if not ls:
        return b""
    return b"\n".join(ls) + (b"\n" if endnl else b"")


def random_cases():
    rng = random.Random(4242)
    cases = []
    alphabets = [[b"a", b"b"], [b"a", b"b", b"c", b"d"], [b"x%d" % i for i in range(30)], [b"", b"a", b"a\r", b"\xff\xfe"]]
    for k in range(120):
        alpha = rng.choice(alphabets)
        old = alt_text(rng, rng.choice([0, 1, 2, 3, 5, 10, 25, 40]), alpha, nl_end=rng.random() < 0.8)
        new = mutate(rng, old, alpha) if rng.random() < 0.85 else alt_text(rng, rng.randint(0, 30), alpha, nl_end=rng.random() < 0.8)
        cases.append((old, new, rng.choice([0, 1, 2, 3, 3, 3, 5, 8])))
    for k in range(6):
        alpha = [b"line %d" % i for i in range(300)] + [b"dup", b"dup", b"dup"]
        old = alt_text(rng, 400, alpha)
        cases.append((old, mutate(rng, mutate(rng, old, alpha), alpha), rng.choice([0, 3])))
    return cases


def case_random(i, old, new, ctx):
    d = mkdir("r%d" % i)
    wr(d, "old.txt", old)
    wr(d, "new.txt", new)
    r = run(["diff", "-U", str(ctx), "old.txt", "new.txt"] if ctx != 3 or i % 2 else ["diff", "old.txt", "new.txt"], d)
    if old == new:
        if r.returncode != 0 or r.stdout != b"" or r.stderr != b"":
            return "case %d: identical files: exit %d, stdout %r" % (i, r.returncode, r.stdout[:80])
        return None
    if r.returncode != 1 or r.stderr != b"":
        return "case %d: differing files: exit %d (want 1), stderr %r" % (i, r.returncode, r.stderr[:80])
    why = check_diff(old, new, r.stdout, ctx, b"old.txt", b"new.txt")
    if why:
        return "case %d (old=%r new=%r ctx=%d): %s; output was %r" % (i, old[:60], new[:60], ctx, why, r.stdout[:200])
    wr(d, "p.diff", r.stdout)
    wr(d, "t1", old)
    wr(d, "t2", new)
    a = run(["patch", "t1", "p.diff"], d)
    if a.returncode != 0 or a.stdout or a.stderr or rd(d, "t1") != new:
        return "case %d: patch of its own diff gave exit %d stderr %r, result differs: %s" % (i, a.returncode, a.stderr[:100], rd(d, "t1") != new)
    b = run(["patch", "-R", "t2", "p.diff"], d)
    if b.returncode != 0 or b.stdout or b.stderr or rd(d, "t2") != old:
        return "case %d: reverse patch gave exit %d stderr %r, result differs: %s" % (i, b.returncode, b.stderr[:100], rd(d, "t2") != old)
    if any(n.startswith(".") or n.endswith(".tmp") for n in listing(d)):
        return "case %d: temporary files left behind: %r" % (i, listing(d))
    return None


def D(old, new, expect, args=()):
    return ("diff", old, new, expect, list(args))


def P(target, patch, result, code=0, err=b"", extra=(), keep=True):
    return ("patch", target, patch, result, code, err, list(extra))


def X(args, code, err, out=b""):
    return ("raw", list(args), code, err, out)


def nums(n, mark=None):
    return b"".join(b"%d\n" % i for i in range(1, n + 1))


def lit_cases():
    L = []
    lines10 = nums(10)
    ch5 = lines10.replace(b"5\n", b"X\n")
    L.append(D(b"a\nb\nc\n", b"a\nB\nc\n", b"@@ -1,3 +1,3 @@\n a\n-b\n+B\n c\n"))
    L.append(D(b"a\n", b"a", b"@@ -1,1 +1,1 @@\n-a\n+a\n\\ No newline at end of file\n"))
    L.append(D(b"a", b"a\n", b"@@ -1,1 +1,1 @@\n-a\n\\ No newline at end of file\n+a\n"))
    L.append(D(b"x\ny", b"x\ny\nz", b"@@ -1,2 +1,3 @@\n x\n-y\n\\ No newline at end of file\n+y\n+z\n\\ No newline at end of file\n"))
    L.append(D(b"", b"x\n", b"@@ -0,0 +1,1 @@\n+x\n"))
    L.append(D(b"x\n", b"", b"@@ -1,1 +0,0 @@\n-x\n"))
    L.append(D(b"", b"x", b"@@ -0,0 +1,1 @@\n+x\n\\ No newline at end of file\n"))
    L.append(D(b"b\n", b"a\nb\n", b"@@ -1,1 +1,2 @@\n+a\n b\n"))
    L.append(D(b"a\n", b"a\nb\n", b"@@ -1,1 +1,2 @@\n a\n+b\n"))
    L.append(D(lines10, ch5, b"@@ -2,7 +2,7 @@\n 2\n 3\n 4\n-5\n+X\n 6\n 7\n 8\n"))
    L.append(D(lines10, ch5, b"@@ -5,1 +5,1 @@\n-5\n+X\n", ["-U", "0"]))
    L.append(D(lines10, ch5, b"@@ -4,3 +4,3 @@\n 4\n-5\n+X\n 6\n", ["-U", "1"]))
    n20 = nums(20)
    far = n20.replace(b"3\n", b"X\n", 1).replace(b"12\n", b"Y\n")
    far = nums(20).split(b"\n")
    far[2], far[11] = b"X", b"Y"
    far = b"\n".join(far)
    L.append(D(n20, far, b"@@ -1,6 +1,6 @@\n 1\n 2\n-3\n+X\n 4\n 5\n 6\n@@ -9,7 +9,7 @@\n 9\n 10\n 11\n-12\n+Y\n 13\n 14\n 15\n"))
    near = nums(20).split(b"\n")
    near[2], near[9] = b"X", b"Y"
    near = b"\n".join(near)
    L.append(D(n20, near, b"@@ -1,13 +1,13 @@\n 1\n 2\n-3\n+X\n 4\n 5\n 6\n 7\n 8\n 9\n-10\n+Y\n 11\n 12\n 13\n"))
    two = nums(6).split(b"\n")
    two[2], two[4] = b"X", b"Y"
    two = b"\n".join(two)
    L.append(D(nums(6), two, b"@@ -3,1 +3,1 @@\n-3\n+X\n@@ -5,1 +5,1 @@\n-5\n+Y\n", ["-U", "0"]))
    adj = nums(6).split(b"\n")
    adj[2], adj[3] = b"X", b"Y"
    adj = b"\n".join(adj)
    L.append(D(nums(6), adj, b"@@ -3,2 +3,2 @@\n-3\n-4\n+X\n+Y\n", ["-U", "0"]))
    L.append(D(nums(4), b"1\n2\nn\n3\n4\n", b"@@ -2,0 +3,1 @@\n+n\n", ["-U", "0"]))
    L.append(D(nums(4), b"1\n3\n4\n", b"@@ -2,1 +1,0 @@\n-2\n", ["-U", "0"]))
    L.append(D(nums(3), b"n\n1\n2\n3\n", b"@@ -0,0 +1,1 @@\n+n\n", ["-U", "0"]))
    L.append(D(nums(3), b"1\n2\n3\nn\n", b"@@ -3,0 +4,1 @@\n+n\n", ["-U", "0"]))
    L.append(D(b"a\r\nb\r\n", b"a\r\nB\r\n", b"@@ -1,2 +1,2 @@\n a\r\n-b\r\n+B\r\n"))
    L.append(D(b"\xff\xfe\n", b"\xff\xfd\n", b"@@ -1,1 +1,1 @@\n-\xff\xfe\n+\xff\xfd\n"))
    L.append(D(b"a\n\nb\n", b"a\n\nb\n\n", b"@@ -1,3 +1,4 @@\n a\n \n b\n+\n"))
    # patch application, hand-made
    H = b"@@ -%d,%d +%d,%d @@\n"
    L.append(P(b"a\nb\nc\n", b"@@ -2,1 +2,1 @@\n-b\n+B\n", b"a\nB\nc\n"))
    L.append(P(b"a\nb\n", b"--- x\n+++ y\n@@ -1,1 +1,2 @@\n a\n+a2\n", b"a\na2\nb\n"))
    L.append(P(b"a\n", b"@@ -0,0 +1,1 @@\n+first\n", b"first\na\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -3,0 +4,1 @@\n+d\n", b"a\nb\nc\nd\n"))
    L.append(P(b"a\nb\n", b"@@ -1,0 +2,2 @@\n+x\n+y\n", b"a\nx\ny\nb\n"))
    L.append(P(b"a\nb\n", b"@@ -1,2 +0,0 @@\n-a\n-b\n", b""))
    L.append(P(b"", b"@@ -0,0 +1,2 @@\n+a\n+b\n", b"a\nb\n"))
    L.append(P(b"a\nb", b"@@ -2,1 +2,1 @@\n-b\n\\ No newline at end of file\n+B\n\\ No newline at end of file\n", b"a\nB"))
    L.append(P(b"a", b"@@ -1,1 +1,1 @@\n-a\n\\ No newline at end of file\n+a\n", b"a\n"))
    L.append(P(b"x\nend", b"@@ -1,2 +1,3 @@\n x\n+y\n end\n\\ No newline at end of file\n", b"x\ny\nend"))
    L.append(P(b"a\nb\n", b"@@ -1,1 +1,1 @@\n-z\n+y\n", b"a\nb\n", 1, b"ldiff: hunk 1 does not apply\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -1,1 +1,1 @@\n-a\n+A\n@@ -3,1 +3,1 @@\n-x\n+C\n", b"a\nb\nc\n", 1, b"ldiff: hunk 2 does not apply\n"))
    L.append(P(b"a", b"@@ -1,1 +1,1 @@\n-a\n+b\n", b"a", 1, b"ldiff: hunk 1 does not apply\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n-a\n\\ No newline at end of file\n+b\n", b"a\n", 1, b"ldiff: hunk 1 does not apply\n"))
    L.append(P(b"a\n", b"@@ -5,1 +5,1 @@\n-a\n+b\n", b"a\n", 1, b"ldiff: hunk 1 does not apply\n"))
    L.append(P(b"a\n", b"@@ -3,0 +4,1 @@\n+z\n", b"a\n", 1, b"ldiff: hunk 1 does not apply\n"))
    L.append(P(b"a\nb\nc\nd\n", b"@@ -1,2 +1,2 @@\n-a\n-b\n+A\n+B\n@@ -3,2 +3,2 @@\n-c\n-d\n+C\n+D\n", b"A\nB\nC\nD\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -3,1 +3,1 @@\n-c\n+C\n@@ -1,1 +1,1 @@\n-a\n+A\n", b"a\nb\nc\n", 2, b"ldiff: malformed patch at line 4\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -1,2 +1,2 @@\n a\n-b\n+B\n@@ -2,1 +2,1 @@\n-b\n+X\n", b"a\nb\nc\n", 2, b"ldiff: malformed patch at line 5\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -2,0 +3,1 @@\n+x\n@@ -3,1 +4,1 @@\n-c\n+C\n", b"a\nb\nx\nC\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -2,1 +2,1 @@\n b\n@@ -1,0 +2,1 @@\n+x\n", b"a\nb\nc\n", 2, b"ldiff: malformed patch at line 3\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -2,1 +2,1 @@\n b\n@@ -2,0 +3,1 @@\n+x\n", b"a\nb\nx\nc\n"))
    L.append(P(b"a\n", b"@@ -0,1 +1,1 @@\n-a\n+b\n", b"a\n", 2, b"ldiff: malformed patch at line 1\n"))
    L.append(P(b"a\n", b"@@ -1,2 +1,2 @@\n a\n", b"a\n", 2, b"ldiff: malformed patch at line 3\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n a\n b\n", b"a\n", 2, b"ldiff: malformed patch at line 3\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n?a\n", b"a\n", 2, b"ldiff: malformed patch at line 2\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n-a\n-b\n+c\n", b"a\n", 2, b"ldiff: malformed patch at line 3\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n+b\n+c\n", b"a\n", 2, b"ldiff: malformed patch at line 3\n"))
    L.append(P(b"a\n", b"hello\n@@ -1,1 +1,1 @@\n-a\n+b\n", b"a\n", 2, b"ldiff: malformed patch at line 1\n"))
    L.append(P(b"a\n", b"--- a\n@@ -1,1 +1,1 @@\n-a\n+b\n", b"a\n", 2, b"ldiff: malformed patch at line 2\n"))
    L.append(P(b"a\n", b"--- a\n", b"a\n", 2, b"ldiff: malformed patch at line 2\n"))
    L.append(P(b"a\n", b"+++ b\n@@ -1,1 +1,1 @@\n-a\n+b\n", b"a\n", 2, b"ldiff: malformed patch at line 1\n"))
    L.append(P(b"a\n", b"--- a\n+++ b\n", b"a\n"))
    L.append(P(b"a\n", b"", b"a\n"))
    L.append(P(b"a\n", b"@@ -0,0 +0,0 @@\n", b"a\n"))
    for bad in [b"@@ -1 +1 @@\n-a\n+b\n", b"@@ -1,1 +1,1 @@ trailing\n-a\n+b\n", b"@@ -1,1 +1,1 @@\r\n-a\n+b\n", b"@@  -1,1 +1,1 @@\n-a\n+b\n",
                b"@@ -1,1 +1,1 @@ \n-a\n+b\n", b"@@ -a,1 +1,1 @@\n-a\n+b\n", b"@@ -1,1 +1,1 @@@\n-a\n+b\n", b" @@ -1,1 +1,1 @@\n-a\n+b\n"]:
        L.append(P(b"a\n", bad, b"a\n", 2, b"ldiff: malformed patch at line 1\n"))
    L.append(P(b"a\n", b"@@ -0,0 +0,0 @@\n\\ No newline at end of file\n", b"a\n", 2, b"ldiff: malformed patch at line 2\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n a\n\\ No newline at end of file\n\\ No newline at end of file\n", b"a\n", 2, b"ldiff: malformed patch at line 4\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n\\ No newline at end of file\n-a\n+b\n", b"a\n", 2, b"ldiff: malformed patch at line 2\n"))
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n-a\n\\ No newline\n+b\n", b"a\n", 2, b"ldiff: malformed patch at line 3\n"))
    L.append(P(b"a\nb\n", b"@@ -1,1 +1,1 @@\n-a\n+z\n\\ No newline at end of file\n@@ -2,1 +2,1 @@\n-b\n+y\n", b"z\ny\n", 1, b"ldiff: hunk 1 does not apply\n") if False else
             P(b"a\nb", b"@@ -1,1 +1,1 @@\n-a\n+z\n@@ -2,1 +2,1 @@\n-b\n\\ No newline at end of file\n+y\n", b"z\ny\n"))
    # malformed later hunk is reported even if an earlier hunk would not apply
    L.append(P(b"a\n", b"@@ -1,1 +1,1 @@\n-q\n+r\n@@ -9,1 +9,1 @@\n-a\n", b"a\n", 2, b"ldiff: malformed patch at line 6\n"))
    L.append(P(b"a\r\nb\r\n", b"@@ -1,1 +1,1 @@\n-a\r\n+A\r\n", b"A\r\nb\r\n"))
    L.append(P(b"\xff\xfe\n", b"@@ -1,1 +1,1 @@\n-\xff\xfe\n+ok\n", b"ok\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -2,1 +2,1 @@\n-b\n+B\n", b"a\nb\nc\n", 0, b"", ["--dry-run"]))
    L.append(P(b"a\nb\nc\n", b"@@ -2,1 +2,1 @@\n-x\n+B\n", b"a\nb\nc\n", 1, b"ldiff: hunk 1 does not apply\n", ["--dry-run"]))
    L.append(P(b"a\nB\nc\n", b"@@ -2,1 +2,1 @@\n-b\n+B\n", b"a\nb\nc\n", 0, b"", ["-R"]))
    L.append(P(b"first\na\n", b"@@ -0,0 +1,1 @@\n+first\n", b"a\n", 0, b"", ["-R"]))
    L.append(P(b"a\n", b"@@ -1,1 +0,1 @@\n-a\n+b\n", b"a\n", 2, b"ldiff: malformed patch at line 1\n", ["-R"]))
    L.append(P(b"a\n", b"@@ -1,1 +0,1 @@\n-a\n+b\n", b"b\n"))
    L.append(P(b"a\nb\nc\n", b"@@ -1,1 +1,1 @@\n-x\n+y\n", b"a\nb\nc\n", 1, b"ldiff: hunk 1 does not apply\n", ["-R", "--dry-run"]))
    L.append(P(b"x\nb\n", b"@@ -1,2 +1,2 @@\n-a\n-b\n+x\n+b\n", b"a\nb\n", 0, b"", ["--dry-run", "-R"]) if False else
             P(b"x\nb\n", b"@@ -1,2 +1,2 @@\n-a\n-b\n+x\n+b\n", b"a\nb\n", 0, b"", ["-R"]))
    # stats
    L.append(("stats", b"--- a\n+++ b\n@@ -1,2 +1,3 @@\n a\n-b\n+B\n+C\n@@ -9,1 +10,1 @@\n-z\n+y\n", 0, b"hunks=2 added=3 removed=2\n", b""))
    L.append(("stats", b"", 0, b"hunks=0 added=0 removed=0\n", b""))
    L.append(("stats", b"@@ -1,1 +1,1 @@\n-a\n", 2, b"", b"ldiff: malformed patch at line 3\n"))
    L.append(("stats", b"@@ -1,0 +1,1 @@\n+a\n@@ -1,1 +1,1 @@\n a\n", 2, b"", b"ldiff: malformed patch at line 3\n"))
    L.append(("stats", b"@@ -1,1 +1,1 @@\n a\n\\ No newline at end of file\n", 0, b"hunks=1 added=0 removed=0\n", b""))
    return L


def run_lit(i, c):
    d = mkdir("l%d" % i)
    kind = c[0]
    if kind == "diff":
        _, old, new, expect, args = c
        wr(d, "o.txt", old)
        wr(d, "n.txt", new)
        r = run(["diff"] + args + ["o.txt", "n.txt"], d)
        want = b"--- o.txt\n+++ n.txt\n" + expect
        if r.returncode != 1 or r.stdout != want or r.stderr != b"":
            return "literal diff %d: exit %d stdout %r, want %r" % (i, r.returncode, r.stdout[:200], want[:200])
        return None
    if kind == "stats":
        _, patch, code, out, err = c
        wr(d, "p", patch)
        r = run(["stats", "p"], d)
        if r.returncode != code or r.stdout != out or r.stderr != err:
            return "literal stats %d: exit %d stdout %r stderr %r, want %r %r" % (i, r.returncode, r.stdout, r.stderr, out, err)
        return None
    if kind == "patch":
        _, target, patch, result, code, err, extra = c
        wr(d, "t", target)
        wr(d, "p", patch)
        r = run(["patch"] + extra + ["t", "p"], d)
        if r.returncode != code or r.stderr != err or r.stdout != b"":
            return "literal patch %d (%r): exit %d stdout %r stderr %r, want exit %d stderr %r" % (i, patch[:60], r.returncode, r.stdout[:60], r.stderr[:100], code, err)
        got = rd(d, "t")
        if "--dry-run" in extra:
            result = target
        if got != result:
            return "literal patch %d (%r on %r): target is %r, want %r" % (i, patch[:60], target, got, result)
        if listing(d) != ["p", "t"]:
            return "literal patch %d: stray files %r" % (i, listing(d))
        return None
    return None


def cli_cases():
    d = mkdir("cli")
    wr(d, "a", b"a\n")
    wr(d, "b", b"b\n")
    wr(d, "p", b"@@ -1,1 +1,1 @@\n-a\n+b\n")
    wr(d, "bad", b"junk\n")
    out = []

    def E(args, code, err, so=b""):
        r = run(args, d)
        if r.returncode != code or r.stderr != err or r.stdout != so:
            out.append("cli %r: exit %d stdout %r stderr %r; want exit %d stdout %r stderr %r" % (args, r.returncode, r.stdout[:80], r.stderr[:120], code, so[:80], err[:120]))
    for args in [[], ["frob"], ["diff"], ["diff", "a"], ["diff", "a", "b", "c"], ["diff", "-U", "a", "b"], ["diff", "-U", "x", "a", "b"], ["diff", "-U", "51", "a", "b"],
                 ["diff", "-U", "-1", "a", "b"], ["diff", "-U"], ["diff", "-x", "a", "b"], ["diff", "-R", "a", "b"], ["patch"], ["patch", "a"], ["patch", "a", "p", "x"],
                 ["patch", "-U", "3", "a", "p"], ["patch", "--bogus", "a", "p"], ["patch", "--dry-run"], ["stats"], ["stats", "p", "q"], ["stats", "-R", "p"], ["DIFF", "a", "b"],
                 ["diff", "-U", "2.5", "a", "b"], ["diff", "-U", "", "a", "b"]]:
        E(args, 2, USAGE)
    E(["diff", "nope", "b"], 2, b"ldiff: cannot read nope\n")
    E(["diff", "a", "nope"], 2, b"ldiff: cannot read nope\n")
    E(["diff", "nope1", "nope2"], 2, b"ldiff: cannot read nope1\n")
    E(["patch", "nope", "nopep"], 2, b"ldiff: cannot read nopep\n")
    E(["patch", "nope", "p"], 2, b"ldiff: cannot read nope\n")
    E(["patch", "nope", "bad"], 2, b"ldiff: cannot read nope\n")
    E(["patch", "a", "bad"], 2, b"ldiff: malformed patch at line 1\n")
    E(["stats", "nope"], 2, b"ldiff: cannot read nope\n")
    E(["diff", "a", "a"], 0, b"")
    E(["diff", "-U", "50", "a", "a"], 0, b"")
    E(["diff", "-U", "007", "a", "b"], 1, b"", b"--- a\n+++ b\n@@ -1,1 +1,1 @@\n-a\n+b\n")
    E(["diff", "./a", "b"], 1, b"", b"--- ./a\n+++ b\n@@ -1,1 +1,1 @@\n-a\n+b\n")
    # empty files
    wr(d, "e1", b"")
    wr(d, "e2", b"")
    E(["diff", "e1", "e2"], 0, b"")
    E(["diff", "e1", "a"], 1, b"", b"--- e1\n+++ a\n@@ -0,0 +1,1 @@\n+a\n")
    return out


def big_case():
    rng = random.Random(7)
    d = mkdir("big")
    base = [b"row %d %d" % (i, rng.randint(0, 40)) for i in range(3000)]
    new = list(base)
    for _ in range(40):
        p = rng.randint(0, len(new) - 1)
        r = rng.random()
        if r < 0.4:
            del new[p]
        elif r < 0.8:
            new.insert(p, b"new %d" % rng.randint(0, 999))
        else:
            new[p] = b"chg %d" % rng.randint(0, 999)
    new[1000:1100] = [b"block %d" % rng.randint(0, 9) for _ in range(100)]
    old, newb = b"\n".join(base) + b"\n", b"\n".join(new) + b"\n"
    wr(d, "o", old)
    wr(d, "n", newb)
    try:
        r = run(["diff", "o", "n"], d, timeout=90)
    except subprocess.TimeoutExpired:
        return "diff of two 3000-line files took more than 90 seconds"
    if r.returncode != 1:
        return "big diff exit %d" % r.returncode
    why = check_diff(old, newb, r.stdout, 3, b"o", b"n")
    if why:
        return "big diff: " + why
    return None


try:
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    if not os.path.exists(os.path.join(work, "ldiff.py")):
        print("FAIL: ldiff.py is missing")
        sys.exit(1)
    run = runner(os.path.join(work, "ldiff.py"))
    rc = random_cases()
    lc = lit_cases()
    jobs = [(lambda i=i, c=c: case_random(i, *c)) for i, c in enumerate(rc)]
    jobs += [(lambda i=i, c=c: run_lit(i, c)) for i, c in enumerate(lc)]
    jobs.append(big_case)
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda f: f(), jobs))
    results += cli_cases()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
bad = [r for r in results if r]
if bad:
    print("FAIL: %d of %d checks failed; first: %s" % (len(bad), len(results), bad[0]))
    for b in bad[1:4]:
        print("  also: " + b)
    sys.exit(1)
print("%d checks" % len(results))
print("PASS")
