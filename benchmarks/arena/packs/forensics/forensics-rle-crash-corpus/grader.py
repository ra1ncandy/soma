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
    with open(os.path.join(ws, "TRIGGER.json")) as f:
        trig = json.load(f)
except (OSError, ValueError):
    fail("TRIGGER.json is missing or not valid JSON")
want = {"overflow_min_output_len": 1025, "truncation_panics_in": "literal"}
if not isinstance(trig, dict) or set(trig) != set(want):
    fail("TRIGGER.json must have exactly the keys %s" % sorted(want))
for k, v in want.items():
    if isinstance(trig[k], bool) or trig[k] != v:
        fail("TRIGGER.json: wrong value for %s" % k)

# fix: contestant's rle/ (minus its tests) with the grader's own tests, in a throwaway module
src = os.path.join(ws, "rle")
if not os.path.isdir(src):
    fail("rle/ is missing")
with tempfile.TemporaryDirectory() as tmp:
    mod = os.path.join(tmp, "mod")
    os.makedirs(mod)
    with open(os.path.join(mod, "go.mod"), "w") as f:
        f.write("module rlelib\n\ngo 1.21\n")
    shutil.copytree(src, os.path.join(mod, "rle"), ignore=shutil.ignore_patterns("*_test.go"))
    shutil.copy(os.path.join(HERE, "hidden", "hidden_test.go"), os.path.join(mod, "rle", "hidden_test.go"))
    env = dict(os.environ, GOCACHE=os.path.join(tmp, "gocache"), GOPATH=os.path.join(tmp, "gopath"),
               GOFLAGS="-mod=mod", GOTOOLCHAIN="local", GOPROXY="off", CGO_ENABLED="0")
    try:
        r = subprocess.run(["go", "test", "-count=1", "./rle/"], cwd=mod, env=env, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        fail("go test timed out")
    if r.returncode != 0:
        out = (r.stdout + r.stderr).strip().splitlines()
        keep = [l for l in out if "--- FAIL" in l or "panic" in l.lower() or "Decode" in l or "error" in l or ".go:" in l]
        fail("hidden tests fail: " + " | ".join((keep or out)[:4])[:400])
print("PASS")
