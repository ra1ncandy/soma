"""Deterministic generator of warehouse movement exports."""
import csv
import datetime
import random
import sys

HEADER = ["seq", "date", "sku", "type", "qty", "unit_cost_cents", "freight_cents", "ref"]
SKUS = ["WID-100", "WID-200", "GAD-7", "BOLT-M8", "CAB-USB", "LAMP-1", "ZIP-30"]


def make(seed, ndays=60, nskus=6):
    """Return rows (list of lists of str) in file order."""
    rnd = random.Random(seed)
    skus = SKUS[:nskus]
    base = datetime.date(2025, 1, 1)
    events = []  # (entry_key, date, kind, fields)
    ships = []  # (date, sku, ref, qty)
    ref_n = 1000
    for day in range(ndays):
        d = base + datetime.timedelta(days=day)
        for sku in skus:
            if rnd.random() < 0.30:
                q = rnd.randint(8, 60)
                unit = rnd.randint(90, 950)
                fr = rnd.choice(["", "", str(rnd.randint(1, 999)), str(rnd.randint(1, 4000))])
                key = day + (rnd.randint(1, 9) if rnd.random() < 0.15 else 0)
                events.append((key, d, "receipt", [sku, q, unit, fr, ""]))
            for _ in range(rnd.choice([0, 0, 1, 1, 2])):
                q = rnd.randint(1, 22)
                ref_n += 1
                ref = "SO-%05d" % ref_n
                key = day + (rnd.randint(1, 4) if rnd.random() < 0.08 else 0)
                events.append((key, d, "ship", [sku, q, "", "", ref]))
                ships.append((d, sku, ref, q))
            if rnd.random() < 0.05:
                events.append((day, d, "writeoff", [sku, rnd.randint(1, 6), "", "", ""]))
    for d, sku, ref, q in ships:
        if rnd.random() < 0.22:
            dd = d + datetime.timedelta(days=rnd.randint(0, 9))
            if rnd.random() < 0.06:
                dd = d - datetime.timedelta(days=1)  # returned before it was shipped
            rq = rnd.randint(1, q) if rnd.random() < 0.8 else q + rnd.randint(1, 3)
            events.append(((dd - base).days, dd, "return", [sku, rq, "", "", ref]))
            if rnd.random() < 0.3 and q > 3:
                events.append(((dd - base).days, dd, "return", [sku, rnd.randint(1, 3), "", "", ref]))
        if rnd.random() < 0.02:
            events.append(((d - base).days, d, "return", [sku, 2, "", "", "SO-9%04d" % rnd.randint(0, 9999)]))
    # a few malformed rows
    for _ in range(max(4, ndays // 5)):
        d = base + datetime.timedelta(days=rnd.randrange(ndays))
        sku = rnd.choice(skus)
        bad = rnd.choice(["qty0", "qtyneg", "qtyfrac", "qtyword", "type", "nosku", "nocost", "badfreight", "noref"])
        f = {"qty0": ("ship", [sku, "0", "", "", "SO-7%04d" % rnd.randint(0, 9999)]),
             "qtyneg": ("receipt", [sku, "-5", "200", "", ""]),
             "qtyfrac": ("ship", [sku, "2.5", "", "", "SO-7%04d" % rnd.randint(0, 9999)]),
             "qtyword": ("writeoff", [sku, "three", "", "", ""]),
             "type": ("transfer", [sku, "4", "", "", ""]),
             "nosku": ("receipt", ["", "10", "100", "", ""]),
             "nocost": ("receipt", [sku, "10", "", "50", ""]),
             "badfreight": ("receipt", [sku, "10", "100", "12.5", ""]),
             "noref": ("ship", [sku, "1", "", "", ""])}[bad]
        events.append(((d - base).days, d, f[0], f[1]))
    events.sort(key=lambda e: (e[0], rnd.random()))
    rows = []
    for seq, (_, d, kind, f) in enumerate(events, start=1):
        sku, q, unit, fr, ref = f
        sku_s = rnd.choice([sku, sku, sku.lower(), " %s " % sku])
        kind_s = rnd.choice([kind, kind, kind.upper(), kind.capitalize(), " %s" % kind])
        rows.append([str(seq), d.isoformat(), sku_s, kind_s, str(q), str(unit), str(fr), ref])
    for r in list(rows):
        if rnd.random() < 0.03:
            rows.append(list(r))
    rnd.shuffle(rows)
    return rows


def write(seed, path, **kw):
    rows = make(seed, **kw)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(rows)


if __name__ == "__main__":
    write(int(sys.argv[1]), sys.argv[2], **({"ndays": int(sys.argv[3]), "nskus": int(sys.argv[4])} if len(sys.argv) > 4 else {}))
