import json
import os
import sys

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
import gen  # noqa: E402


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


want = gen.answers()
# every deliberately wrong reading of the corpus must give a different answer set
for v in ("handoff", "textual", "mod", "noamend", "allstatus"):
    assert gen.answers(v) != want, "variant %s is not distinguishable" % v
try:
    with open(os.path.join(ws, "answers.json"), encoding="utf-8") as f:
        got = json.load(f)
except (OSError, ValueError) as e:
    fail("answers.json is missing or not valid JSON: %s" % e)
if not isinstance(got, dict):
    fail("answers.json must contain a JSON object")
if set(got) != set(want):
    fail("answers.json keys must be exactly %s (missing %s, unexpected %s)" % (
        sorted(want), sorted(set(want) - set(got)), sorted(set(got) - set(want))))
bad = [k for k in sorted(want) if not same(got[k], want[k])]
if bad:
    fail("wrong or wrongly formatted answer for: " + ", ".join(bad))
print("PASS")
