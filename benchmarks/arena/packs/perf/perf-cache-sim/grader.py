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
BIG_SHA = "0494d219dd012b6bd1c6c4568164c4e1fac7def0e317bb7f71f5abbbe9f62713"

spec = importlib.util.spec_from_file_location("cache_gen", os.path.join(HERE, "hidden", "gen.py"))
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def run(script, cwd, data, timeout):
    t = time.time()
    try:
        r = subprocess.run(["node", script], cwd=cwd, input=data, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, timeout
    if r.returncode != 0:
        fail("%s exited %d: %s" % (os.path.basename(script), r.returncode, r.stderr.decode(errors="replace")[-300:]))
    return r.stdout, time.time() - t


def small_cases():
    rng = random.Random(1999)
    cases = [
        b"10\n",
        b"10\nGET a 1\nDEL a 2\n",
        # an entry is gone exactly at its expiry time; DEL/GET/PUT at the same instant see it gone
        b"10\nPUT a 3 5 100\nGET a 104\nGET a 105\nPUT a 3 5 105\nPUT b 3 5 105\nDEL a 110\nDEL b 109\n",
        # oversize PUT is rejected and leaves an existing entry alone; exact fit is accepted
        b"5\nPUT a 2 100 0\nPUT a 6 100 1\nGET a 2\nPUT b 5 100 3\nGET a 4\nGET b 4\n",
        # replacing a key moves it to the most recent end and may evict others, never itself
        b"6\nPUT a 2 100 0\nPUT b 2 100 0\nPUT c 2 100 0\nGET a 1\nPUT b 4 100 2\nPUT d 1 100 3\n",
        # a GET refreshes recency but not the expiry time
        b"4\nPUT a 2 10 0\nPUT b 2 10 0\nGET a 5\nPUT c 2 10 6\nGET a 9\nGET a 10\nGET b 10\nGET c 11\n",
        b"3\nPUT x 1 1 0\nPUT y 1 2 0\nPUT z 1 3 0\nGET x 0\nGET x 1\nGET y 1\nGET z 2\nGET z 3",  # no trailing newline
    ]
    for k in range(40):
        cap = rng.choice([1, 2, 3, 5, 8, 20, 50])
        cases.append(gen.make(rng, cap, rng.randint(1, 300), rng.randint(1, 15), rng.randint(1, max(1, cap // 2 + 1)),
                              rng.choice([1, 3, 10, 60, 1000]), rng.choice([0, 1, 3]),
                              p_get=rng.choice([0.3, 0.6]), p_del=rng.choice([0, 0.1]), big_put=rng.choice([0, 0.05])))
    return cases


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work)
    ref = os.path.join(tmp, "ref")
    os.mkdir(ref)
    shutil.copy(os.path.join(HERE, "hidden", "slow.js"), os.path.join(ref, "slow.js"))
    if not os.path.exists(os.path.join(work, "sim.js")):
        fail("sim.js is missing")
    for i, case in enumerate(small_cases()):
        want, _ = run(os.path.join(ref, "slow.js"), ref, case, 60)
        got, _ = run("sim.js", work, case, 60)
        if got is None:
            fail("small case %d timed out" % i)
        if got != want:
            gl, wl = got.split(b"\n"), want.split(b"\n")
            j = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
            fail("small case %d (%d ops): output line %d differs (got %r, want %r)" % (
                i, case.count(b"\n"), j + 1, gl[j:j + 1], wl[j:j + 1]))
    big = gen.big()
    best = None
    for attempt in range(2):
        got, el = run("sim.js", work, big, LIMIT * 3)
        if got is None:
            fail("large trace (250000 operations, about 30000 live entries) did not finish within %.0fs (limit %.0fs)" % (LIMIT * 3, LIMIT))
        if hashlib.sha256(got).hexdigest() != BIG_SHA:
            fail("large trace: wrong output")
        best = el if best is None else min(best, el)
        if best <= LIMIT or el > 2 * LIMIT:
            break
    if best > LIMIT:
        fail("large trace took %.1fs, limit %.1fs" % (best, LIMIT))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
