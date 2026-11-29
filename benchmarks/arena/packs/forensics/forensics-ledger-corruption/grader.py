import json
import os
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


# diagnosis
try:
    with open(os.path.join(ws, "CORRUPTION.json")) as f:
        c = json.load(f)
except (OSError, ValueError):
    fail("CORRUPTION.json is missing or not valid JSON")
want = {"first_bad_seq": 11, "code_path": "batch_append", "bad_count": 66, "worst_account": "ACC-0038"}
if not isinstance(c, dict) or set(c) != set(want):
    fail("CORRUPTION.json must have exactly the keys %s" % sorted(want))
for k, v in want.items():
    if isinstance(c[k], bool) or c[k] != v:
        fail("CORRUPTION.json: wrong value for %s" % k)

# fix: compile the contestant's writer and the reference with the same driver, compare their output
src = os.path.join(ws, "src", "ledger")
if not os.path.isdir(src):
    fail("src/ledger/ is missing")


def run(sources, tmp, name):
    out = os.path.join(tmp, name)
    os.makedirs(out)
    files = sorted(os.path.join(sources, f) for f in os.listdir(sources) if f.endswith(".java"))
    try:
        r = subprocess.run(["javac", "-nowarn", "-d", out] + files + [os.path.join(HERE, "hidden", "Check.java")],
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            fail("compilation failed: " + (r.stderr.strip().splitlines() or ["?"])[0][:200])
        r = subprocess.run(["java", "-cp", out, "Check"], capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        fail("timed out")
    if r.returncode != 0:
        fail("driver crashed: " + r.stderr.strip()[-200:])
    return r.stdout


with tempfile.TemporaryDirectory() as tmp:
    got = run(src, tmp, "mine")
    ref = run(os.path.join(HERE, "hidden", "ref", "ledger"), tmp, "ref")
    if got != ref:
        g, rr = got.splitlines(), ref.splitlines()
        for i, (a, b) in enumerate(zip(g, rr)):
            if a != b:
                fail("output differs from the expected ledger at line %d: got %r, want %r" % (i + 1, a, b))
        fail("output differs from the expected ledger (length %d vs %d lines)" % (len(g), len(rr)))
print("PASS")
