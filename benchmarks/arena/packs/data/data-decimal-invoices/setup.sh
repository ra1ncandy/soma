#!/bin/sh
set -e
mkdir -p data out
python3 - <<'PY'
import csv, json, random
from fractions import Fraction
random.seed(9001)
json.dump({"standard": "0.19", "reduced": "0.07", "zero": "0", "luxury": "0.2075"}, open("data/rates.json", "w"), indent=1)
json.dump({"EUR": 2, "USD": 2, "JPY": 0, "KWD": 3}, open("data/currencies.json", "w"), indent=1)
EXP = {"EUR": 2, "USD": 2, "JPY": 0, "KWD": 3}
heads, lines = [], []
for i in range(60):
    inv = "INV-%04d" % (i + 1)
    cur = random.choice(["EUR", "EUR", "USD", "JPY", "KWD"])
    exp = EXP[cur]
    n = random.randint(2, 11)
    rows = []
    total = Fraction(0)
    for ln in range(1, n + 1):
        qty = random.choice(["1", "2", "3", "0.5", "2.5", "12.345", "0.125", "7", "10", "0.333"])
        if cur == "JPY":
            price = random.choice(["120", "99.5", "1", "0.5", "1980", "33.333"])
        elif cur == "KWD":
            price = random.choice(["1.250", "0.005", "3.3335", "12", "0.1255", "7.777"])
        else:
            price = random.choice(["9.99", "0.015", "1.005", "19.995", "4.2", "0.333333", "120", "0.07", "2.675"])
        cat = random.choice(["standard", "standard", "reduced", "zero", "luxury"])
        rows.append((ln, "Item %d" % ln, cat, qty, price))
        total += Fraction(qty) * Fraction(price)
    # fixed discount in major units with at most `exp` decimals; sometimes 0, never above the subtotal
    unit = Fraction(1, 10 ** exp)
    dmax = int(total / unit) // 3
    d = random.choice([0, 1, 2, 7, dmax, random.randint(0, max(dmax, 0))]) if dmax > 0 else 0
    d = min(d, dmax)
    dtxt = ("%d" % d) if exp == 0 else ("{:.%df}" % exp).format(d / 10 ** exp)
    cur_txt = cur if random.random() < 0.8 else cur.lower()
    heads.append([inv, "Customer %d" % (i % 17), cur_txt, dtxt])
    lines.extend([[inv] + list(r) for r in rows])
# a tie: three identical lines and a discount of 1 minor unit; a discount that needs a 3-way split of 10
heads.append(["INV-0100", "Ties Ltd", "EUR", "0.01"])
for ln in (1, 2, 3):
    lines.append(["INV-0100", str(ln), "Same", "standard", "1", "1.00"])
heads.append(["INV-0101", "Ties Ltd", "EUR", "0.10"])
for ln in (1, 2, 3):
    lines.append(["INV-0101", str(ln), "Same", "reduced", "1", "1.00"])
random.shuffle(lines)
random.shuffle(heads)
with open("data/invoices.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["invoice_id", "customer", "currency", "discount"])
    w.writerows(heads)
with open("data/lines.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["invoice_id", "line_no", "description", "category", "qty", "unit_price"])
    w.writerows(lines)
PY
