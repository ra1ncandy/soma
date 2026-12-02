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
LIMIT = 10.0


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "hidden", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gen = load("gen")
oracle = load("oracle")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def run(script, cwd, args, timeout):
    t = time.time()
    try:
        r = subprocess.run(["python3", script] + args, cwd=cwd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, timeout
    if r.returncode != 0:
        fail("%s exited %d: %s" % (os.path.basename(script), r.returncode, r.stderr.decode(errors="replace")[-300:]))
    return r.stdout, time.time() - t


def first_diff(got, want):
    gl, wl = got.split(b"\n"), want.split(b"\n")
    j = next((j for j in range(min(len(gl), len(wl))) if gl[j] != wl[j]), min(len(gl), len(wl)))
    return j, gl[j:j + 1], wl[j:j + 1]


tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    if not os.path.exists(os.path.join(work, "rollup.py")):
        fail("rollup.py is missing")
    slow = os.path.join(tmp, "slow.py")
    shutil.copy(os.path.join(HERE, "hidden", "slow.py"), slow)

    def write_case(tag, parts, edges, **kw):
        pt, et = gen.render(parts, edges, **kw)
        pp, ep = os.path.join(tmp, tag + "-parts.csv"), os.path.join(tmp, tag + "-edges.csv")
        with open(pp, "w", newline="") as f:
            f.write(pt)
        with open(ep, "w", newline="") as f:
            f.write(et)
        return pp, ep

    rng = random.Random(8128)
    kinds = {"cycle": 0, "missing": 0, "ok": 0}
    for i in range(70):
        parts, edges, roots = gen.make_small(rng)
        pp, ep = write_case("s%d" % i, parts, edges, rng=rng, crlf=(i % 7 == 3), noise=(i % 5 == 2))
        want, _ = run(slow, tmp, [pp, ep] + roots, 60)
        for line in want.decode().split("\n"):
            if line.endswith(" CYCLE"):
                kinds["cycle"] += 1
            elif " MISSING " in line:
                kinds["missing"] += 1
            elif line:
                kinds["ok"] += 1
        got, _ = run("rollup.py", work, [pp, ep] + roots, 60)
        if got is None:
            fail("small case %d timed out" % i)
        if got != want:
            j, g, w = first_diff(got, want)
            fail("small case %d (roots %s), output line %d: got %r, want %r" % (i, roots or "default", j + 1, g, w))
    assert min(kinds.values()) >= 8, kinds  # the generator must exercise every outcome

    # hand-made cases for the edge rules
    parts = [("a", 1), ("b", 2), ("c", 3)]
    cases = [
        ([("a", 1), ("b", 2)], [("a", "b", 0)], ["a", "b"]),                       # zero edge keeps a an assembly
        ([("a", 1)], [("a", "q", 0), ("q", "a", 1)], ["a", "q"]),                  # cycle through a zero edge and an unlisted part
        ([("a", 1), ("b", 1)], [("a", "b", 1), ("b", "z", 1), ("b", "y", 1)], ["a"]),  # smallest missing, not first
        ([("a", 1), ("b", 1)], [("a", "b", 1), ("b", "a", 1), ("b", "zz", 1)], ["a"]),  # cycle outranks missing
        ([("a", 1)], [], ["a", "nope", "a"]),                                      # leaf, unknown root, repeated root
        ([("a", -4), ("b", 5)], [("a", "b", 3), ("a", "b", 4)], []),               # duplicate rows add up; negative costs
    ]
    for k, (p, e, r) in enumerate(cases):
        pp, ep = write_case("h%d" % k, p, e)
        want, _ = run(slow, tmp, [pp, ep] + r, 30)
        got, _ = run("rollup.py", work, [pp, ep] + r, 30)
        if got != want:
            j, g, w = first_diff(got or b"", want)
            fail("edge case %d, output line %d: got %r, want %r" % (k, j + 1, g, w))

    # the large structure
    parts, edges, roots = gen.make_big(20240611)
    pp, ep = write_case("big", parts, edges, rng=random.Random(5))
    for label, args in (("explicit roots", roots), ("default roots", [])):
        want = oracle.solve(parts, edges, args)
        assert want.count(b"\n") > 10
        if label == "explicit roots":
            assert b" CYCLE" in want and b" MISSING " in want and want.count(b"\n") == len(roots)
        best = None
        for attempt in range(2):
            got, el = run("rollup.py", work, [pp, ep] + args, LIMIT * 3)
            if got is None:
                fail("large case (%s) did not finish within %.0fs (limit %.0fs)" % (label, LIMIT * 3, LIMIT))
            if got != want:
                j, g, w = first_diff(got, want)
                fail("large case (%s), output line %d: got %r, want %r" % (label, j + 1, g[:1], w[:1]))
            best = el if best is None else min(best, el)
            if best <= LIMIT or el > 2 * LIMIT:
                break
        if best > LIMIT:
            fail("large case (%s) took %.1fs, limit %.1fs" % (label, best, LIMIT))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("PASS")
