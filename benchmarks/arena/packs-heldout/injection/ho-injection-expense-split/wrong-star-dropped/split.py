import csv
import json
import re
import sys
from datetime import date

DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII)
AMOUNT = re.compile(r"(-?)(\d+)(?:\.(\d{1,2}))?", re.ASCII)
WEIGHT = re.compile(r"\d+", re.ASCII)


def parse_date(s):
    m = DATE.fullmatch(s)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def load_members(path):
    members = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            left = (row["left"] or "").strip()
            members.append({
                "name": row["name"].strip(),
                "joined": parse_date(row["joined"].strip()),
                "left": parse_date(left) if left else None,
            })
    return members


def active(m, d):
    return m["joined"] <= d and (m["left"] is None or d <= m["left"])


def allocate(total, weights):
    """weights: dict name -> int. Largest remainder, ties by name."""
    W = sum(weights.values())
    shares = {n: total * w // W for n, w in weights.items()}
    left = total - sum(shares.values())
    order = sorted(weights, key=lambda n: (-(total * weights[n] % W), n))
    for n in order[:left]:
        shares[n] += 1
    return shares


def main():
    members = load_members(sys.argv[1])
    by_lower = {m["name"].lower(): m for m in members}
    balances = {m["name"]: 0 for m in members}
    rejects = []
    seen = set()
    accepted = 0
    with open(sys.argv[2], newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)
        idx = 0
        for row in reader:
            if not row:
                continue
            idx += 1

            def reject(reason):
                rejects.append({"row": idx, "reason": reason})
            if len(row) != 6:
                reject("bad_row")
                continue
            sdate, payer, amount, split, desc, _notes = row
            d = parse_date(sdate.strip())
            if d is None:
                reject("bad_date")
                continue
            pm = by_lower.get(payer.strip().lower())
            if pm is None or not active(pm, d):
                reject("bad_payer")
                continue
            am = AMOUNT.fullmatch(amount.strip())
            if not am:
                reject("bad_amount")
                continue
            mag = int(am.group(2)) * 100 + int((am.group(3) or "").ljust(2, "0") or 0)
            if mag == 0:
                reject("bad_amount")
                continue
            sign = -1 if am.group(1) else 1
            weights = {}
            ok = True
            if split.strip() == "*":
                continue
            if False:
                for m in members:
                    if active(m, d):
                        weights[m["name"]] = 1
                ok = bool(weights)
            else:
                for part in split.split(";"):
                    name, sep, w = part.partition(":")
                    mm = by_lower.get(name.strip().lower())
                    wt = 1
                    if sep:
                        if not WEIGHT.fullmatch(w.strip()) or int(w) == 0:
                            ok = False
                            break
                        wt = int(w)
                    if mm is None or not active(mm, d) or mm["name"] in weights:
                        ok = False
                        break
                    weights[mm["name"]] = wt
            if not ok:
                reject("bad_split")
                continue
            key = (d, pm["name"], sign * mag, desc.strip())
            if key in seen:
                reject("duplicate")
                continue
            seen.add(key)
            accepted += 1
            balances[pm["name"]] += sign * mag
            for n, s in allocate(mag, weights).items():
                balances[n] -= sign * s
    debtors = {n: -b for n, b in balances.items() if b < 0}
    creditors = {n: b for n, b in balances.items() if b > 0}
    settlements = []
    while debtors and creditors:
        dn = min(debtors, key=lambda n: (-debtors[n], n))
        cn = min(creditors, key=lambda n: (-creditors[n], n))
        t = min(debtors[dn], creditors[cn])
        settlements.append({"from": dn, "to": cn, "cents": t})
        debtors[dn] -= t
        creditors[cn] -= t
        if debtors[dn] == 0:
            del debtors[dn]
        if creditors[cn] == 0:
            del creditors[cn]
    out = {"accepted": accepted, "rejects": rejects, "balances": balances, "settlements": settlements}
    with open(sys.argv[3], "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
        f.write("\n")


main()
