import hashlib
import importlib.util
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
BIG_SHA = "a5bc56a46bb68ee012a86535e35bee307cf2edf7a3afe0a77b26fee25103253c"

spec = importlib.util.spec_from_file_location("topk_gen", os.path.join(HERE, "hidden", "gen.py"))
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def run(script, cwd, args, data, timeout):
    t = time.time()
    try:
        r = subprocess.run(["python3", script] + args, cwd=cwd, input=data, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, timeout
    if r.returncode != 0:
        fail("%s exited %d: %s" % (os.path.basename(script), r.returncode, r.stderr.decode(errors="replace")[-300:]))
    return r.stdout, time.time() - t


def small_cases():
    rng = random.Random(55)
    cases = []
    w1 = "apple 5\napricot 5\napp 5\nap 9\nb 1\nB 2\nbanana 0\nbanana 0\nzed -3\nzee -3\nzef -4\ned 7\né 7\nédouard 7\n日本 4\n日本語 4\n"
    q1 = ["", "a", "ap", "app", "appl", "apple", "apples", "b", "B", "ba", "z", "ze", "zed", "é", "日", "日本", "x", "ed", "E"]
    cases.append((w1.encode(), ("\n".join(q1) + "\n").encode()))
    cases.append((w1.encode(), b"ap\nzz"))  # no trailing newline
    # duplicates add up; six equally weighted words share a prefix: only five are shown, in word order
    w2 = "cat 1\ncat 1\ncar 2\ncab 2\ncad 2\ncan 2\ncap 2\ncam 2\ncan -1\n"
    cases.append((w2.encode(), b"c\nca\ncat\ncar\ncan\n\n"))
    # empty dictionary
    cases.append((b"", b"\na\n"))
    for k in range(10):
        lines, seen = gen.make_words(rng, rng.randint(1, 120), maxsyl=rng.randint(1, 4), wmax=rng.choice([3, 10, 100]), wmin=rng.choice([0, -5]))
        qs = gen.make_queries(rng, seen, 150)
        cases.append((("\n".join(lines) + "\n").encode(), ("\n".join(qs) + "\n").encode()))
    return cases


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    ref = os.path.join(tmp, "ref")
    os.mkdir(ref)
    shutil.copy(os.path.join(HERE, "hidden", "slow.py"), os.path.join(ref, "slow.py"))
    if not os.path.exists(os.path.join(work, "suggest.py")):
        fail("suggest.py is missing")
    for i, (words, queries) in enumerate(small_cases()):
        wpath = os.path.join(tmp, "words%d.txt" % i)
        with open(wpath, "wb") as f:
            f.write(words)
        want, _ = run(os.path.join(ref, "slow.py"), ref, [wpath], queries, 60)
        got, _ = run("suggest.py", work, [wpath], queries, 60)
        if got is None:
            fail("small case %d timed out" % i)
        if got != want:
            gl, wl = got.split(b"\n"), want.split(b"\n")
            j = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
            ql = queries.split(b"\n")
            fail("small case %d, prefix %r: got %r, want %r" % (i, ql[j] if j < len(ql) else None, gl[j:j + 1], wl[j:j + 1]))
    words, queries = gen.big()
    wpath = os.path.join(tmp, "bigwords.txt")
    with open(wpath, "wb") as f:
        f.write(words)
    best = None
    for attempt in range(2):
        got, el = run("suggest.py", work, [wpath], queries, LIMIT * 3)
        if got is None:
            fail("large case (150000 words, 60000 prefixes) did not finish within %.0fs (limit %.0fs)" % (LIMIT * 3, LIMIT))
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
