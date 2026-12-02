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
LIMIT = 40.0
BIG_SHA = "2b0bb835bd813db0ef1553b45f2144bca2db019b8f6aaa29c39dccc908fc5b32"

spec = importlib.util.spec_from_file_location("dedupe_gen", os.path.join(HERE, "hidden", "gen.py"))
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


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
        fail("%s exited %d: %s" % (os.path.basename(script), r.returncode, r.stderr.decode(errors="replace")[-300:]))
    return r.stdout, time.time() - t


def small_cases():
    S = lambda s: s.encode("utf-8")
    cases = [
        b"",
        b"\n",
        b"\n\n  \n\t\n",
        S("only one\n"),
        S("Ann Lee\nann  lee\nANN\tLEE\n  a n n lee\n"),
        # distance exactly 2 is reported, 3 is not
        S("abcdef\nabcxyf\nabxyzf\nabcdefgh\n"),
        # short names, empty names between them (line numbers still count)
        S("a\nb\nab\n\nabc\nx\n \nabcd\n"),
        S("Müller\nmuller\nMüler\nMULLER\n日本語\n日本\n日本語語\n"),
        # no trailing newline; CRLF endings
        S("foo bar\r\nfoo baz\r\nfoo  bar\r\n"),
        S("john smith\njohn\tsmith\njohn smyth\njon smith\njo smith"),
        S("İstanbul\nistanbul\nIstanbul\n"),
        # transposition costs two edits, so it is within the limit; three shifted characters are not
        S("abcd\nabdc\nbadc\ndcba\n"),
        S("aaaa\naaaa\naaaa\naaab\n"),
    ]
    rng = random.Random(4242)
    for k in range(36):
        lines = gen.make(rng, rng.randint(1, 90), p_variant=0.45, p_blank=0.05)
        if k % 3 == 0:
            lines = [x[:rng.randint(0, 5)] for x in lines]
        if k % 4 == 0:
            lines = [x.replace("a", "ä").replace("o", "ø") for x in lines]
        cases.append(gen.to_bytes(lines, k % 2 == 0))
    return cases


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work)
    ref = os.path.join(tmp, "ref")
    os.mkdir(ref)
    shutil.copy(os.path.join(HERE, "hidden", "slow.py"), os.path.join(ref, "slow.py"))
    if not os.path.exists(os.path.join(work, "dedupe.py")):
        fail("dedupe.py is missing")
    cases = small_cases()
    cases.append(gen.to_bytes(gen.make(random.Random(31337), 700, 0.3)))
    for i, case in enumerate(cases):
        want, _ = run(os.path.join(ref, "slow.py"), ref, case, 120)
        got, _ = run("dedupe.py", work, case, 120)
        if got is None:
            fail("case %d (%d bytes) timed out" % (i, len(case)))
        if got != want:
            gl, wl = got.split(b"\n"), want.split(b"\n")
            j = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
            fail("case %d (%d bytes of input): output line %d differs (got %r, want %r); %d lines got, %d wanted" % (
                i, len(case), j + 1, gl[j:j + 1], wl[j:j + 1], len(gl) - 1, len(wl) - 1))
    big = gen.big()
    best = None
    for attempt in range(2):
        got, el = run("dedupe.py", work, big, LIMIT * 2)
        if got is None:
            fail("large input (15000 lines) did not finish within %.0fs (limit %.0fs)" % (LIMIT * 2, LIMIT))
        if hashlib.sha256(got).hexdigest() != BIG_SHA:
            fail("large input (15000 lines): wrong output")
        best = el if best is None else min(best, el)
        if best <= LIMIT or el > 1.5 * LIMIT:
            break
    if best > LIMIT:
        fail("large input took %.1fs, limit %.1fs" % (best, LIMIT))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
