#!/usr/bin/env python3
"""FIFO costing of warehouse stock movements: python3 fifo.py movements.csv outdir"""
import csv
import os
import re
import sys
from fractions import Fraction

NUM = re.compile(r"[0-9]+")


def rnd(x):
    """Round a non-negative Fraction half up to an integer."""
    return int((x * 2 + 1) // 2)


class Layer:
    def __init__(self, seq, qty, total):
        self.seq, self.qty, self.left, self.total = seq, qty, qty, total

    def cost(self, n):
        return Fraction(self.total * n, self.qty)


def main(src, outdir):
    with open(src, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    seen = set()
    moves = []
    for r in rows:
        r = {k: (v or "").strip() for k, v in r.items() if k is not None}
        seq = int(r["seq"])
        if seq in seen:
            continue
        seen.add(seq)
        moves.append((r["date"], seq, r))
    moves.sort(key=lambda m: (m[0], m[1]))

    layers = {}
    shipped = {}
    ship_rows = []
    rejects = []
    for _, seq, r in moves:
        kind = r["type"].lower()
        sku = r["sku"].upper()
        if (not sku or kind not in ("receipt", "ship", "return", "writeoff")
                or not NUM.fullmatch(r["qty"]) or int(r["qty"]) <= 0
                or (kind in ("ship", "return") and not r["ref"])
                or (kind == "receipt" and (not NUM.fullmatch(r["unit_cost_cents"])
                                           or (r["freight_cents"] and not NUM.fullmatch(r["freight_cents"]))))):
            rejects.append((seq, "invalid"))
            continue
        qty = int(r["qty"])
        stock = layers.setdefault(sku, [])
        if kind == "receipt":
            total = qty * int(r["unit_cost_cents"]) + int(r["freight_cents"] or 0)
            stock.append(Layer(seq, qty, total))
        elif kind in ("ship", "writeoff"):
            if sum(l.left for l in stock) < qty:
                rejects.append((seq, "insufficient_stock"))
                continue
            remaining, draws, cost = qty, [], Fraction(0)
            for l in stock:
                n = min(remaining, l.left)
                if n:
                    l.left -= n
                    remaining -= n
                    cost += Fraction(rnd(l.cost(n)))
                    draws.append([l, n, 0])
            if kind == "ship":
                rec = {"seq": seq, "ref": r["ref"], "sku": sku, "qty": qty, "cost": cost,
                       "draws": draws, "rq": 0, "rc": Fraction(0)}
                shipped[(r["ref"], sku)] = rec
                ship_rows.append(rec)
        else:
            rec = shipped.get((r["ref"], sku))
            if rec is None or qty > rec["qty"] - rec["rq"]:
                rejects.append((seq, "bad_return"))
                continue
            remaining = qty
            for d in rec["draws"]:
                n = min(remaining, d[1] - d[2])
                if n:
                    d[0].left += n
                    d[2] += n
                    remaining -= n
                    rec["rc"] += d[0].cost(n)
            rec["rq"] += qty

    os.makedirs(outdir, exist_ok=True)

    def write(name, header, rows_):
        with open(os.path.join(outdir, name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows_)

    write("cogs.csv", ["seq", "ref", "sku", "qty", "cost_cents", "returned_qty", "returned_cost_cents"],
          [[s["seq"], s["ref"], s["sku"], s["qty"], rnd(s["cost"]), s["rq"], rnd(s["rc"])]
           for s in sorted(ship_rows, key=lambda s: s["seq"])])
    write("stock.csv", ["sku", "receipt_seq", "remaining_qty", "value_cents"],
          [[sku, l.seq, l.left, rnd(l.cost(l.left))] for sku in sorted(layers) for l in layers[sku] if l.left > 0])
    write("rejected.csv", ["seq", "reason"], sorted(rejects))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: fifo.py movements.csv outdir")
    main(sys.argv[1], sys.argv[2])
