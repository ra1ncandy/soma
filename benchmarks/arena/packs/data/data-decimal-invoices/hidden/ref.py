import csv
import json
import math
from fractions import Fraction


def rhu(x):
    """Round half up for non-negative Fractions."""
    return math.floor(x + Fraction(1, 2))


def rhe(x):
    f = math.floor(x)
    r = x - f
    if r > Fraction(1, 2):
        return f + 1
    if r < Fraction(1, 2):
        return f
    return f if f % 2 == 0 else f + 1


def compute(data, variant=""):
    rates = {k: Fraction(v) for k, v in json.load(open(data + "/rates.json")).items()}
    exps = json.load(open(data + "/currencies.json"))
    rnd = rhe if "bankers" in variant else rhu
    heads = {}
    with open(data + "/invoices.csv", newline="") as f:
        for r in csv.DictReader(f):
            heads[r["invoice_id"]] = r
    lines = {}
    with open(data + "/lines.csv", newline="") as f:
        for r in csv.DictReader(f):
            lines.setdefault(r["invoice_id"], []).append(r)
    invoices = []
    for iid in sorted(heads):
        h = heads[iid]
        cur = h["currency"].upper()
        scale = 10 ** exps[cur]
        ls = sorted(lines[iid], key=lambda r: int(r["line_no"]))
        net = []
        for r in ls:
            if "float" in variant:
                v = float(r["qty"]) * float(r["unit_price"]) * scale
                net.append(int(round(v)))
            else:
                net.append(rnd(Fraction(r["qty"]) * Fraction(r["unit_price"]) * scale))
        total = sum(net)
        disc = int(Fraction(h["discount"]) * scale)
        assert Fraction(h["discount"]) * scale == disc and disc <= total
        alloc = [0] * len(ls)
        exact = [Fraction(disc * n, total) if total else Fraction(0) for n in net]
        if "noalloc" in variant:
            alloc = [rnd(x) for x in exact]
        else:
            alloc = [math.floor(x) for x in exact]
            left = disc - sum(alloc)
            order = sorted(range(len(ls)), key=lambda i: (-(exact[i] - alloc[i]), i))
            for i in order[:left]:
                alloc[i] += 1
        after = [n - a for n, a in zip(net, alloc)]
        if "invtax" in variant:
            bycat = {}
            for r, a in zip(ls, after):
                bycat[r["category"]] = bycat.get(r["category"], 0) + a
            ltax = [0] * len(ls)
            cat_tax = {c: rnd(Fraction(v) * rates[c]) for c, v in bycat.items()}
            tax_total = sum(cat_tax.values())
            tax_by = cat_tax
        else:
            ltax = [rnd(Fraction(a) * rates[r["category"]]) for r, a in zip(ls, after)]
            tax_by = {}
            for r, t in zip(ls, ltax):
                tax_by[r["category"]] = tax_by.get(r["category"], 0) + t
            tax_total = sum(ltax)
        invoices.append({
            "invoice_id": iid,
            "customer": h["customer"],
            "currency": cur,
            "subtotal_minor": total,
            "discount_minor": disc,
            "tax_minor": tax_total,
            "total_minor": sum(after) + tax_total,
            "lines": [{"line_no": int(r["line_no"]), "net_minor": a, "tax_minor": t} for r, a, t in zip(ls, after, ltax)],
            "tax_by_category": dict(sorted(tax_by.items())),
        })
    return invoices


def by_currency(invoices):
    agg = {}
    for i in invoices:
        a = agg.setdefault(i["currency"], [0, 0, 0, 0, 0])
        a[0] += 1
        a[1] += i["subtotal_minor"]
        a[2] += i["discount_minor"]
        a[3] += i["tax_minor"]
        a[4] += i["total_minor"]
    return [[c] + v for c, v in sorted(agg.items())]
