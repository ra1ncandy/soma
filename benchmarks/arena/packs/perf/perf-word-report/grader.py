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
LIMIT = 2.0
BIG_SHA = "f33fb1fed97e9055539b4b35b8f7dedd99fd2a5202a46a1380b26f2fe03967fa"

spec = importlib.util.spec_from_file_location("word_gen", os.path.join(HERE, "hidden", "gen.py"))
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def compile_java(src, out):
    files = []
    for root, _dirs, names in os.walk(src):
        for n in names:
            if n.endswith(".java"):
                files.append(os.path.join(root, n))
    if not files:
        fail("no .java files found")
    os.makedirs(out, exist_ok=True)
    try:
        r = subprocess.run(["javac", "-nowarn", "-d", out] + files, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        fail("javac timed out")
    if r.returncode != 0:
        fail("javac failed: " + r.stderr[-400:])


def run(classes, data, timeout):
    t = time.time()
    try:
        r = subprocess.run(["java", "-cp", classes, "Main"], input=data, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, timeout
    if r.returncode != 0:
        fail("java Main exited %d: %s" % (r.returncode, r.stderr.decode(errors="replace")[-300:]))
    return r.stdout, time.time() - t


def small_cases():
    rng = random.Random(6)
    cases = [
        b"",
        b" \n\t!?,.-- \n",
        b"The the THE tHe",
        b"a b a b c c c",  # equal counts: ascending word order
        b"it's 'tis dogs' '' ''' a'b ' x' '''x '1",
        b"007 7 0007 07 7a a7 A7 Z9z9",
        b"caf\xc3\xa9 caf\xc3\xa9s na\xefve \xff\xfeab\x80cd",
        b"line one\r\nline two\r\n\r\nline  one\n",
        b"word",
        b"x" * 5000 + b" " + b"X" * 5000 + b"y",
        b"b a\nB A\n\xe2\x80\x99s don\xe2\x80\x99t don't DON'T",
    ]
    for k in range(25):
        cases.append(gen.text(rng, rng.randint(1, 60), rng.randint(0, 400), skew=rng.choice([0.2, 0.9, 1.5])))
    return cases


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("*.class"))
    refsrc = os.path.join(tmp, "refsrc")
    shutil.copytree(os.path.join(HERE, "hidden", "slow"), refsrc)
    refcls, mine = os.path.join(tmp, "refcls"), os.path.join(tmp, "mine")
    compile_java(refsrc, refcls)
    if not os.path.exists(os.path.join(work, "Main.java")):
        fail("Main.java is missing")
    compile_java(work, mine)
    for i, case in enumerate(small_cases()):
        want, _ = run(refcls, case, 60)
        got, _ = run(mine, case, 60)
        if got is None:
            fail("small case %d timed out" % i)
        if got != want:
            gl, wl = got.split(b"\n"), want.split(b"\n")
            j = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
            fail("small case %d (input %r...): output line %d differs (got %r, want %r)" % (
                i, case[:40], j + 1, gl[j:j + 1], wl[j:j + 1]))
    big = gen.big()
    best = None
    for attempt in range(2):
        got, el = run(mine, big, LIMIT * 3)
        if got is None:
            fail("large input (3 MB, 400000 words, 40000 distinct) did not finish within %.0fs (limit %.0fs)" % (LIMIT * 3, LIMIT))
        if hashlib.sha256(got).hexdigest() != BIG_SHA:
            fail("large input: wrong output")
        best = el if best is None else min(best, el)
        if best <= LIMIT or el > 2 * LIMIT:
            break
    if best > LIMIT:
        fail("large input took %.1fs, limit %.1fs" % (best, LIMIT))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
