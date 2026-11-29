import hashlib
import json
import os
import subprocess
import sys

ws = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "hidden", "ref")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def sha(p):
    try:
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


# diagnosis
try:
    with open(os.path.join(ws, "STAGE.txt")) as f:
        stage = f.read().strip()
except OSError:
    fail("STAGE.txt is missing")
if stage != "dedupe":
    fail("STAGE.txt does not name the faulty stage (got %r)" % stage[:30])

# the other stages and the runner are untouched
for fn in ("__init__.py", "parse.py", "normalize.py", "enrich.py", "aggregate.py", "run.py"):
    if sha(os.path.join(ws, "pipeline", fn)) != sha(os.path.join(REF, "pipeline", fn)):
        fail("pipeline/%s was changed; only the faulty stage may be modified" % fn)

# behaviour
def check(root):
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "hidden", "check.py"), root],
                           capture_output=True, text=True, timeout=60, cwd=HERE,
                           env={"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        fail("held-out checks timed out")
    if r.returncode != 0:
        fail("held-out checks crashed: " + r.stderr.strip()[-300:])
    return json.loads(r.stdout.strip().splitlines()[-1])


mine = check(ws)
if mine["fails"]:
    fail("dedupe does not follow docs/SPEC.md: " + mine["fails"][0][:300])
ref = check(REF)
if ref["fails"]:
    fail("internal error: reference fails its own checks")
if mine["e2e"] != ref["e2e"]:
    fail("the pipeline gives different totals than expected on the held-out dataset")
print("PASS")
