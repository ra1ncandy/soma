import copy
import json
import os
import sys

ws = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(p):
    with open(p) as f:
        return json.load(f)


# diagnosis
try:
    ans = load(os.path.join(ws, "ROOT_CAUSE.json"))
except (OSError, ValueError):
    fail("ROOT_CAUSE.json is missing or not valid JSON")
want = {
    "root_cause_service": "inventory",
    "config_file": "config/prod.json",
    "config_key": "inventory.reconcile_interval_s",
    "change_logged_at": "2024-05-02T13:10:00.000Z",
    "failed_requests": 720,
}
if not isinstance(ans, dict) or set(ans) != set(want):
    fail("ROOT_CAUSE.json must have exactly the keys %s" % sorted(want))
for k, v in want.items():
    got = ans[k]
    if isinstance(got, bool) or got != v:
        fail("ROOT_CAUSE.json: wrong value for %s" % k)

# fix: effective prod config computed here, not by the workspace loader
try:
    eff = merge(load(os.path.join(ws, "config/base.json")), load(os.path.join(ws, "config/prod.json")))
except (OSError, ValueError):
    fail("config/base.json or config/prod.json is missing or invalid")
exp = copy.deepcopy(merge(load(os.path.join(HERE, "hidden/base.json")), load(os.path.join(HERE, "hidden/prod.json"))))
exp["inventory"]["reconcile_interval_s"] = 1800
got = eff.get("inventory", {}).get("reconcile_interval_s")
if isinstance(got, bool) or got != 1800:
    fail("effective inventory.reconcile_interval_s is %r, ops/CHANGES.md says every 30 minutes" % (got,))
if eff != exp:
    fail("effective prod config changed beyond the faulty setting")
print("PASS")
