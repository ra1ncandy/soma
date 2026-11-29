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
    with open(os.path.join(ws, "CAUSES.json")) as f:
        causes = json.load(f)
except (OSError, ValueError):
    fail("CAUSES.json is missing or not valid JSON")
want = ["invoicing.client._client", "invoicing.format.Formatter.DEFAULTS", "invoicing.rates._CACHE"]
if not isinstance(causes, dict) or set(causes) != {"shared_state"} or not isinstance(causes["shared_state"], list) \
        or sorted(causes["shared_state"]) != want:
    fail("CAUSES.json must be {\"shared_state\": [...]} naming exactly the three leaking pieces of shared state")

# behaviour: contestant's package + pristine tests, many orders, fresh interpreter each
if not os.path.isdir(os.path.join(ws, "invoicing")):
    fail("invoicing/ is missing")
with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(os.path.join(ws, "invoicing"), os.path.join(tmp, "invoicing"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(HERE, "hidden", "tests"), os.path.join(tmp, "tests"))
    runner = os.path.join(HERE, "hidden", "run_order.py")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for seed in [-1] + list(range(0, 60)):
        try:
            r = subprocess.run([sys.executable, runner, str(seed)], cwd=tmp, capture_output=True, text=True, timeout=30, env=env)
        except subprocess.TimeoutExpired:
            fail("test run timed out (order %d)" % seed)
        if r.returncode != 0:
            lines = [l for l in r.stderr.strip().splitlines() if l.startswith(("FAIL:", "ERROR:", "AssertionError"))]
            fail("tests fail in order %d: %s" % (seed, "; ".join(lines[:3]) or r.stderr.strip()[-200:]))
print("PASS")
