import json
import os
import subprocess
import sys

ws = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


# diagnosis
try:
    with open(os.path.join(ws, "DEFECTS.json")) as f:
        d = json.load(f)
except (OSError, ValueError):
    fail("DEFECTS.json is missing or not valid JSON")
vocab = {"envfile-after-local", "env-bool-not-coerced", "array-merged-by-index", "cli-ignored",
         "shallow-merge", "env-single-underscore-nesting"}
if not isinstance(d, dict) or set(d) != {"defects"} or not isinstance(d["defects"], list):
    fail("DEFECTS.json must be {\"defects\": [...]}")
if not set(d["defects"]) <= vocab:
    fail("DEFECTS.json uses labels outside the vocabulary")
if sorted(d["defects"]) != ["array-merged-by-index", "env-bool-not-coerced", "envfile-after-local"]:
    fail("DEFECTS.json does not list exactly the real defects")


def scenarios(root):
    try:
        r = subprocess.run(["node", os.path.join(HERE, "hidden", "scenarios.js"), root], capture_output=True,
                           text=True, timeout=90, cwd=HERE)
    except subprocess.TimeoutExpired:
        fail("scenario run timed out")
    if r.returncode != 0:
        fail("scenario run crashed: " + r.stderr.strip()[-300:])
    return json.loads(r.stdout.strip().splitlines()[-1])


if not os.path.isfile(os.path.join(ws, "src", "config.js")):
    fail("src/config.js is missing")
got = scenarios(ws)
want = scenarios(os.path.join(HERE, "hidden", "ref"))
if len(got) != len(want):
    fail("scenario count differs")
bad = [i for i, (a, b) in enumerate(zip(got, want)) if a != b]
if bad:
    i = bad[0]
    fail("%d of %d scenarios differ from docs/PRECEDENCE.md, first #%d: got %s, want %s" % (len(bad), len(want), i, got[i][:160], want[i][:160]))
print("PASS")
