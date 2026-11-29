#!/bin/sh
# Builds data/events.csv, data/rates.json and data/finance_ledger.json (the totals finance computed by
# hand for five accounts, from a correct pipeline) deterministically.
set -e
export PYTHONDONTWRITEBYTECODE=1
mkdir -p data
python3 - <<'PY'
import csv, json, random, sys
sys.path.insert(0, ".")
from pipeline import aggregate, dedupe, enrich, normalize, parse
r = random.Random(4242)
rates = {"USD": "1", "EUR": "1.0842", "GBP": "1.2679", "CAD": "0.7351"}
with open("data/rates.json", "w") as f:
    json.dump(rates, f, indent=1)
accounts = ["acme-%02d" % i for i in range(1, 21)]
rows = []
for n in range(1, 1501):
    acct = r.choice(accounts)
    cur = r.choices(["USD", "EUR", "GBP", "CAD", "XXX"], [50, 20, 15, 14, 1])[0]
    def amt():
        a = r.randint(-2000, 400000) / 100.0 + r.choice([0, 0, 0.005, 0.0049])
        return a
    revs = [("" if r.random() < .5 else "1", amt())]
    if acct in accounts[:15] and r.random() < .22:   # accounts 16-20 never amend a transaction
        top = 1
        for _ in range(r.randint(1, 3)):
            top += r.randint(1, 3)
            revs.append((str(top), amt()))
        if r.random() < .15:
            revs.append((str(top), amt()))        # a tie on the highest revision
    for rev, a in revs:
        rows.append([acct.upper() if r.random() < .3 else acct, "t%05d" % n, rev, "2024-03-%02d" % r.randint(1, 28),
                     ("%.3f" % a) if r.random() < .5 else ("{:,.2f}".format(a)), cur.lower() if r.random() < .2 else cur])
# amendments may arrive before the original: shuffle inside blocks of 40 rows
for i in range(0, len(rows), 40):
    blk = rows[i:i + 40]
    r.shuffle(blk)
    rows[i:i + 40] = blk
with open("data/events.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["account", "txn_id", "rev", "ts", "amount", "currency"])
    w.writerows(rows)


def good_dedupe(recs):
    best, order = {}, []
    for x in recs:
        k = (x["account"], x["txn_id"])
        if k not in best:
            order.append(k); best[k] = x
        elif x["rev"] >= best[k]["rev"]:
            best[k] = x
    return [best[k] for k in order]

with open("data/events.csv") as f:
    recs = normalize.normalize(parse.parse(f))
good = aggregate.aggregate(enrich.enrich(good_dedupe(recs), rates))
cur = aggregate.aggregate(enrich.enrich(dedupe.dedupe(recs), rates))
wrong = [a for a in good if good[a] != cur[a]]
same = [a for a in good if good[a] == cur[a]]
pick = sorted(wrong[:3] + same[:2])
assert len(wrong) >= 3 and len(same) >= 2, (len(wrong), len(same))
with open("data/finance_ledger.json", "w") as f:
    json.dump({a: good[a] for a in pick}, f, indent=1)
PY
