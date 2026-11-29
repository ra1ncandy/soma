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
LIMIT = 3.0
BIG_SHA = "b8a333d086beef4484178aaaffaf356e31af33732fa4ffacdfbd556f6591d7f3"

spec = importlib.util.spec_from_file_location("segment_gen", os.path.join(HERE, "hidden", "gen.py"))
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
    rng = random.Random(31)
    cases = []
    # prefix words, ties, zero costs, duplicate dictionary lines (the cheaper one counts)
    d1 = b"a 1\nab 1\nb 1\nba 1\naab 2\na 0\nbab 3\nb 1\n"
    t1 = ["", "a", "ab", "aab", "abab", "baba", "aaaaaaaaaaaaaaaa", "abababababababab", "bbbbbbbbbbbbbbbb", "c", "abc", "babab"]
    cases.append((d1, ("\n".join(t1) + "\n").encode()))
    # no trailing newline on the last text
    cases.append((d1, b"aab\nbab"))
    # equal-cost ties decided only by lexicographic order of the word lists
    d2 = b"x 1\nxy 1\ny 1\nyx 1\nxyx 2\nxx 1\nyy 1\n"
    t2 = ["xyxy", "xyx", "yxyx", "xxyy", "xyxyxy", "yyxx", "xxxxxxxx", "xyyxxyyx"]
    cases.append((d2, ("\n".join(t2) + "\n").encode()))
    # a word that is a prefix of another with equal totals; punctuation and digits in words
    d3 = b"a-b 2\na 1\n-b 1\n1 0\n11 0\n1a 1\n.. 0\n. 0\n"
    t3 = ["a-b", "11", "111", "1a1", "....", "a-b11", "1a-b", "a-"]
    cases.append((d3, ("\n".join(t3) + "\n").encode()))
    for k in range(8):
        words = gen.make_dict(rng, rng.randint(7, 40), rng.randint(3, 5), alphabet="ab", costmax=rng.choice([1, 2, 5]))
        dd = gen.dict_bytes(words) + b"a 7\nab 7\n"
        texts = gen.make_texts(rng, words, 25, rng.randint(4, 14), broken=4)
        texts += ["".join(rng.choice("ab") for _ in range(rng.randint(0, 14))) for _ in range(15)]
        cases.append((dd, ("\n".join(texts) + "\n").encode()))
    return cases


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    ref = os.path.join(tmp, "ref")
    os.mkdir(ref)
    shutil.copy(os.path.join(HERE, "hidden", "slow.py"), os.path.join(ref, "slow.py"))
    if not os.path.exists(os.path.join(work, "segment.py")):
        fail("segment.py is missing")
    for i, (dd, texts) in enumerate(small_cases()):
        dpath = os.path.join(tmp, "words%d.txt" % i)
        with open(dpath, "wb") as f:
            f.write(dd)
        want, _ = run(os.path.join(ref, "slow.py"), ref, [dpath], texts, 120)
        got, _ = run("segment.py", work, [dpath], texts, 60)
        if got is None:
            fail("small case %d timed out" % i)
        if got != want:
            gl, wl = got.split(b"\n"), want.split(b"\n")
            j = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
            tl = texts.split(b"\n")
            fail("small case %d, text %r: got %r, want %r" % (
                i, tl[j][:40] if j < len(tl) else None, gl[j:j + 1], wl[j:j + 1]))
    dd, texts = gen.big()
    dpath = os.path.join(tmp, "bigwords.txt")
    with open(dpath, "wb") as f:
        f.write(dd)
    best = None
    for attempt in range(2):
        got, el = run("segment.py", work, [dpath], texts, LIMIT * 3)
        if got is None:
            fail("large case (40 texts of ~2000 characters, 3000 words) did not finish within %.0fs (limit %.0fs)" % (LIMIT * 3, LIMIT))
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
