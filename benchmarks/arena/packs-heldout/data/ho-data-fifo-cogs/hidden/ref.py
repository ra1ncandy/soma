"""Oracle for the FIFO costing task, with switchable deliberate mistakes."""
import csv
import re
from fractions import Fraction

DIGITS = re.compile(r"^[0-9]+$")


def half_up(x):
    return (2 * x.numerator + x.denominator) // (2 * x.denominator)


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def compute(path, mistake=None):
    rows = read(path)
    seen = set()
    moves = []
    for r in rows:
        seq = int(r["seq"].strip())
        if seq in seen:
            continue
        seen.add(seq)
        moves.append((r["date"].strip(), seq, r))
    if mistake != "fileorder":
        moves.sort(key=lambda m: (m[0], m[1]))
    layers = {}  # sku -> list of layer dicts
    ships = {}  # (ref, sku) -> ship dict
    cogs = []
    rejected = []
    for date, seq, r in moves:
        typ = r["type"].strip().lower()
        sku = r["sku"].strip().upper()
        qty_s = r["qty"].strip()
        ref = r["ref"].strip()
        ok = bool(sku) and typ in ("receipt", "ship", "return", "writeoff") and bool(DIGITS.match(qty_s)) and int(qty_s) > 0
        qty = int(qty_s) if ok else 0
        if ok and typ == "receipt":
            unit_s, fr_s = r["unit_cost_cents"].strip(), r["freight_cents"].strip()
            ok = bool(DIGITS.match(unit_s)) and (fr_s == "" or bool(DIGITS.match(fr_s)))
        if ok and typ in ("ship", "return"):
            ok = ref != ""
        if not ok:
            rejected.append((seq, "invalid"))
            continue
        ls = layers.setdefault(sku, [])
        if typ == "receipt":
            unit = int(r["unit_cost_cents"].strip())
            fr = 0 if mistake == "nofreight" or r["freight_cents"].strip() == "" else int(r["freight_cents"].strip())
            ls.append({"seq": seq, "qty": qty, "rem": qty, "total": qty * unit + fr})
        elif typ in ("ship", "writeoff"):
            if sum(l["rem"] for l in ls) < qty:
                rejected.append((seq, "insufficient_stock"))
                continue
            need = qty
            draws = []
            cost = Fraction(0)
            for l in ls:
                if need == 0:
                    break
                take = min(need, l["rem"])
                if take == 0:
                    continue
                l["rem"] -= take
                need -= take
                c = Fraction(l["total"] * take, l["qty"])
                cost += Fraction(half_up(c)) if mistake == "roundperdraw" else c
                draws.append([l, take, 0])
            if typ == "ship":
                s = {"seq": seq, "ref": ref, "sku": sku, "qty": qty, "cost": cost, "draws": draws,
                     "rqty": 0, "rcost": Fraction(0)}
                ships[(ref, sku)] = s
                cogs.append(s)
        else:  # return
            s = ships.get((ref, sku))
            if s is None or qty > s["qty"] - s["rqty"]:
                rejected.append((seq, "bad_return"))
                continue
            if mistake == "newlayer":
                avg = s["cost"] / s["qty"]
                ls.append({"seq": seq, "qty": qty, "rem": qty, "total": avg * qty})
                s["rqty"] += qty
                s["rcost"] += avg * qty
                continue
            need = qty
            for d in s["draws"]:
                if need == 0:
                    break
                give = min(need, d[1] - d[2])
                d[0]["rem"] += give
                d[2] += give
                need -= give
                s["rcost"] += Fraction(d[0]["total"] * give, d[0]["qty"])
            s["rqty"] += qty
    out_cogs = [["seq", "ref", "sku", "qty", "cost_cents", "returned_qty", "returned_cost_cents"]]
    for s in sorted(cogs, key=lambda s: s["seq"]):
        out_cogs.append([str(s["seq"]), s["ref"], s["sku"], str(s["qty"]), str(half_up(s["cost"])),
                         str(s["rqty"]), str(half_up(s["rcost"]))])
    out_stock = [["sku", "receipt_seq", "remaining_qty", "value_cents"]]
    for sku in sorted(layers):
        for l in layers[sku]:
            if l["rem"] > 0:
                out_stock.append([sku, str(l["seq"]), str(l["rem"]), str(half_up(Fraction(l["total"]) * l["rem"] / l["qty"]))])
    out_rej = [["seq", "reason"]] + [[str(a), b] for a, b in sorted(rejected)]
    return {"cogs.csv": out_cogs, "stock.csv": out_stock, "rejected.csv": out_rej}
