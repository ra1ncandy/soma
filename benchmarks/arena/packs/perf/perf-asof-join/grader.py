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
BIG_SHA = "391b45de6b5b307c00dd169ac3cc0e106c663aeccae8403ef6e89a11b82d5a33"

spec = importlib.util.spec_from_file_location("asof_gen", os.path.join(HERE, "hidden", "gen.py"))
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

ENV = dict(os.environ, GOFLAGS="-buildvcs=false", GOTOOLCHAIN="local", GOPROXY="off", GO111MODULE="on", CGO_ENABLED="0")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def build(src, out):
    if not os.path.exists(os.path.join(src, "go.mod")):
        fail("go.mod is missing")
    try:
        r = subprocess.run(["go", "build", "-o", out, "."], cwd=src, capture_output=True, text=True, env=ENV, timeout=240)
    except subprocess.TimeoutExpired:
        fail("go build timed out")
    if r.returncode != 0:
        fail("go build failed: " + r.stderr[-400:])


def run(binary, paths, timeout):
    t = time.time()
    try:
        r = subprocess.run([binary] + paths, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, timeout
    if r.returncode != 0:
        fail("report exited %d: %s" % (r.returncode, r.stderr.decode(errors="replace")[-300:]))
    return r.stdout, time.time() - t


def write(tmp, name, triple):
    paths = []
    for i, data in enumerate(triple):
        p = os.path.join(tmp, "%s-%d.csv" % (name, i))
        with open(p, "wb") as f:
            f.write(data)
        paths.append(p)
    return paths


def small_cases():
    rng = random.Random(404)
    cases = []
    cases.append((b"sku,effective,price_cents\n", b"order_id,sku,ts,qty,region\no1,a,5,1,N\n", b"region,tax_bp\n"))
    cases.append((b"sku,effective,price_cents\nA,10,100\nA,10,250\nA,20,300\nB,5,7\n",
                  b"order_id,sku,ts,qty,region\no1,A,10,3,N\no2,A,9,3,N\no3,A,20,1,N\no4,A,1000,2,S\no5,B,5,1,S\no6,B,4,1,S\no7,C,1,1,N\n",
                  b"region,tax_bp\nN,1999\nS,5\nN,2500\n"))
    # truncating tax per order: negative quantities and odd cents
    cases.append((b"sku,effective,price_cents\nA,0,101\nB,0,3\n",
                  b'order_id,sku,ts,qty,region\no1,A,0,-1,"E, W"\no2,B,0,-1,"E, W"\no3,A,0,3,"E, W"\no4,B,5,1,"E, W"\no5,A,1,0,"E, W"\n',
                  b'region,tax_bp\n"E, W",333\n'))
    for k in range(10):
        cases.append(gen.make(rng, rng.randint(1, 12), rng.randint(0, 60), rng.randint(0, 120), rng.choice([5, 30, 1000]),
                              nregions=rng.randint(1, 12)))
    return cases


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work)
    ref = os.path.join(tmp, "ref")
    shutil.copytree(os.path.join(HERE, "hidden", "slow"), ref)
    refbin = os.path.join(tmp, "refbin")
    mine = os.path.join(tmp, "mine")
    build(ref, refbin)
    build(work, mine)
    for i, triple in enumerate(small_cases()):
        paths = write(tmp, "small%d" % i, triple)
        want, _ = run(refbin, paths, 60)
        got, _ = run(mine, paths, 60)
        if got is None:
            fail("small case %d timed out" % i)
        if got != want:
            gl, wl = got.split(b"\n"), want.split(b"\n")
            j = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
            fail("small case %d: line %d differs (got %r, want %r)" % (i, j + 1, gl[j:j + 1], wl[j:j + 1]))
    paths = write(tmp, "big", gen.big())
    best = None
    for attempt in range(2):
        got, el = run(mine, paths, LIMIT * 3)
        if got is None:
            fail("large case (150000 prices, 150000 orders) did not finish within %.0fs (limit %.0fs)" % (LIMIT * 3, LIMIT))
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
