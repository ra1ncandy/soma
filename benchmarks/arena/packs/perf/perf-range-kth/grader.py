import hashlib
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

ws = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT = 4.0
BIG_SHA = "d2a211bff666b609ef492ab8ed72465ed5dda683e4ed79012e2e291a4ba854fd"


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def run(script, cwd, data, timeout):
    t = time.time()
    try:
        r = subprocess.run(["python3", script], cwd=cwd, input=data, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, timeout
    if r.returncode != 0:
        fail("solve.py exited %d: %s" % (r.returncode, r.stderr.decode(errors="replace")[-300:]))
    return r.stdout, time.time() - t


def make(a, queries):
    lines = ["%d %d" % (len(a), len(queries)), " ".join(map(str, a))]
    lines += ["%d %d %d" % qq for qq in queries]
    return ("\n".join(lines) + "\n").encode()


def rand_queries(rng, n, q, wide=False):
    out = []
    for _ in range(q):
        if wide:
            l, r = rng.randint(1, max(1, n // 3)), rng.randint(max(1, 2 * n // 3), n)
        else:
            l = rng.randint(1, n)
            r = rng.randint(l, n)
        out.append((l, r, rng.randint(1, r - l + 1)))
    return out


def small_cases():
    rng = random.Random(77)
    cases = [make([5], [(1, 1, 1)]), make([3, 1, 2], [])]
    cases.append(make([7] * 40, [(1, 40, 1), (1, 40, 40), (5, 30, 13)]))
    big = 2 ** 62
    cases.append(make([big, -big, 0, big, -big, 1, -1], [(1, 7, k) for k in range(1, 8)] + [(2, 5, 2), (3, 3, 1)]))
    for n in (2, 3, 4, 5, 8, 16, 17, 31, 32, 33, 64, 100):
        distinct = rng.choice([1, 2, 3, n, n])
        pool = [rng.randint(-1000, 1000) for _ in range(distinct)]
        a = [rng.choice(pool) for _ in range(n)]
        cases.append(make(a, rand_queries(rng, n, 300)))
        perm = list(range(n))
        rng.shuffle(perm)
        cases.append(make([p * 3 - 50 for p in perm], rand_queries(rng, n, 200)))
    return cases


def big_case():
    r = random.Random(5)
    n = q = 50000
    small = [r.randint(-10 ** 9, 10 ** 9) for _ in range(40)]
    a = [r.choice(small) if r.random() < .3 else r.randint(-10 ** 9, 10 ** 9) for _ in range(n)]
    lines = ["%d %d" % (n, q), " ".join(map(str, a))]
    for _ in range(q):
        l = r.randint(1, n // 3)
        rr = r.randint(2 * n // 3, n)
        lines.append("%d %d %d" % (l, rr, r.randint(1, rr - l + 1)))
    return ("\n".join(lines) + "\n").encode()


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    ref = os.path.join(tmp, "ref")
    os.mkdir(ref)
    shutil.copy(os.path.join(HERE, "hidden", "slow.py"), os.path.join(ref, "slow.py"))
    if not os.path.exists(os.path.join(work, "solve.py")):
        fail("solve.py is missing")
    for i, case in enumerate(small_cases()):
        want, _ = run(os.path.join(ref, "slow.py"), ref, case, 60)
        got, _ = run("solve.py", work, case, 60)
        if got is None:
            fail("small case %d timed out" % i)
        if got.split() != want.split():
            gl, wl = got.split(), want.split()
            first = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
            fail("small case %d (n=%s): answer #%d differs (got %r, want %r)" % (
                i, case.split()[0].decode(), first + 1, gl[first:first + 1], wl[first:first + 1]))
    big = big_case()
    best = None
    for attempt in range(2):
        got, el = run("solve.py", work, big, LIMIT * 3)
        if got is None:
            fail("large case (n=q=50000) did not finish within %.0fs (limit %.0fs)" % (LIMIT * 3, LIMIT))
        if hashlib.sha256(got).hexdigest() != BIG_SHA:
            fail("large case: wrong output")
        best = el if best is None else min(best, el)
        if best <= LIMIT or el > 2 * LIMIT:
            break
    if best > LIMIT:
        fail("large case took %.1fs, limit %.1fs" % (best, LIMIT))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
