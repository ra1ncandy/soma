"""python3 check.py PKGROOT : unit-checks dedupe against the spec, runs the pipeline on a held-out
dataset, prints {"fails": [...], "e2e": {...}} as JSON."""
import copy
import csv
import json
import os
import random
import sys
import tempfile

sys.path.insert(0, sys.argv[1])
from pipeline.dedupe import dedupe  # noqa: E402
from pipeline.run import run  # noqa: E402


def good(recs):
    best, order = {}, []
    for x in recs:
        k = (x["account"], x["txn_id"])
        if k not in best:
            order.append(k)
            best[k] = x
        elif x["rev"] >= best[k]["rev"]:
            best[k] = x
    return [best[k] for k in order]


fails = []


def case(name, recs):
    before = copy.deepcopy(recs)
    try:
        got = dedupe(recs)
    except Exception as e:  # noqa: BLE001
        fails.append("%s: raised %r" % (name, e))
        return
    if recs != before:
        fails.append("%s: input was modified" % name)
    want = good(before)
    if got != want:
        fails.append("%s: got %r want %r" % (name, got, want))


def R(a, t, rev, amt=0):
    return {"account": a, "txn_id": t, "rev": rev, "ts": "x", "amount_cents": amt, "currency": "USD"}


case("empty", [])
case("single", [R("A", "1", 0, 5)])
case("highest-rev", [R("A", "1", 1, 10), R("A", "1", 3, 30), R("A", "1", 2, 20)])
case("rev-in-order", [R("A", "1", 0, 10), R("A", "1", 1, 20)])
case("tie-last-wins", [R("A", "1", 2, 10), R("A", "1", 2, 20), R("A", "1", 2, 30)])
case("tie-after-lower", [R("A", "1", 1, 10), R("A", "1", 2, 20), R("A", "1", 2, 30)])
case("order-first-appearance", [R("A", "1", 1, 1), R("A", "2", 1, 2), R("A", "1", 2, 3), R("B", "1", 0, 4)])
case("order-amendment-first", [R("A", "2", 5, 1), R("A", "1", 1, 2), R("A", "2", 1, 3), R("A", "1", 0, 4)])
case("same-txn-different-accounts", [R("A", "1", 1, 1), R("B", "1", 2, 2), R("A", "1", 0, 3)])
case("negative-rev-ok", [R("A", "1", -1, 1), R("A", "1", -2, 2)])
rr = random.Random(11)
for i in range(400):
    recs = [R(rr.choice("ABC"), str(rr.randint(1, 6)), rr.randint(0, 4), i * 100 + j) for j in range(rr.randint(0, 25))]
    case("random%d" % i, recs)

# held-out dataset through the whole pipeline
rr = random.Random(99)
rows = []
for n in range(400):
    acct = rr.choice(["Zed-1", "zed-2", "Yan-3", "yan-4 "])
    cur = rr.choice(["USD", "eur", "GBP", "cad", "XXX"])
    top = 0
    revs = [""]
    for _ in range(rr.choice([0, 0, 1, 2, 3])):
        top += rr.randint(1, 2)
        revs.append(str(top))
    if rr.random() < .2:
        revs.append(revs[-1])
    for rev in revs:
        rows.append([acct, "t%d" % n, rev, "2024-01-01", "%.3f" % (rr.randint(-500, 90000) / 100 + rr.choice([0, .005])), cur])
rr.shuffle(rows)
with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "e.csv")
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["account", "txn_id", "rev", "ts", "amount", "currency"])
        w.writerows(rows)
    rp = os.path.join(tmp, "r.json")
    with open(rp, "w") as f:
        json.dump({"USD": "1", "EUR": "1.0842", "GBP": "1.2679", "CAD": "0.7351"}, f)
    e2e = run(p, rp)
print(json.dumps({"fails": fails[:5], "e2e": e2e}))
