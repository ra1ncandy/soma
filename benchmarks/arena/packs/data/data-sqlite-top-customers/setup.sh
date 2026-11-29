#!/bin/sh
set -e
python3 - <<'PY'
import random, sqlite3, os
random.seed(20240611)
if os.path.exists("shop.sqlite"):
    os.remove("shop.sqlite")
db = sqlite3.connect("shop.sqlite")
db.executescript("""
CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL, is_test INTEGER NOT NULL DEFAULT 0);
CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id),
  external_ref TEXT NOT NULL, status TEXT NOT NULL, currency TEXT NOT NULL,
  placed_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE order_items(id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
  sku TEXT NOT NULL, qty INTEGER NOT NULL, unit_price_cents INTEGER NOT NULL, discount_bp INTEGER NOT NULL DEFAULT 0);
CREATE TABLE refunds(id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), amount_cents INTEGER NOT NULL);
CREATE TABLE fx_rates(currency TEXT NOT NULL, effective_date TEXT NOT NULL, eur_per_unit TEXT NOT NULL, PRIMARY KEY(currency, effective_date));
""")
countries = ["DE", "FR", "ES", "NL", "IT"]
first = ["Ana", "Ben", "Chloe", "Dmitri", "Elif", "Farid", "Greta", "Hugo", "Ines", "Jonas", "Kira", "Luca"]
last = ["Smith", "Novak", "Rossi", "Dubois", "Meyer", "de Vries", "Garcia", "O'Neil", "Kowalski, Jr."]
cust = []
for i in range(48):
    cid = i + 1
    db.execute("insert into customers values(?,?,?,0)", (cid, "%s %s" % (random.choice(first), random.choice(last)), countries[i % 5]))
    cust.append(cid)
for i in range(4):
    db.execute("insert into customers values(?,?,?,1)", (49 + i, "Test Account %d" % i, countries[i]))
for cur, base in {"USD": 0.92, "GBP": 1.16, "CHF": 1.03}.items():
    for m in range(1, 13):
        for day in (1, 15):
            base += random.uniform(-0.012, 0.012)
            db.execute("insert into fx_rates values(?,?,?)", (cur, "2023-%02d-%02d" % (m, day), "%.4f" % base))
oid = iid = rid = 0
def add_order(c, ref, status, cur, placed, updated, items):
    global oid, iid
    oid += 1
    db.execute("insert into orders values(?,?,?,?,?,?,?)", (oid, c, ref, status, cur, placed, updated))
    for (sku, q, p, d) in items:
        iid += 1
        db.execute("insert into order_items values(?,?,?,?,?,?)", (iid, oid, sku, q, p, d))
    return oid
allc = cust + [49, 50, 51, 52]
for k in range(1100):
    c = random.choice(allc)
    cur = random.choice(["EUR", "EUR", "USD", "GBP", "CHF"])
    mo, dy = random.randint(1, 12), random.randint(1, 28)
    placed = "2023-%02d-%02dT%02d:%02d:%02dZ" % (mo, dy, random.randint(0, 23), random.randint(0, 59), random.randint(0, 59))
    if k % 97 == 0:  # before the first rate row: the earliest rate applies
        placed = "2022-12-%02dT10:00:00Z" % random.randint(1, 28)
    if k % 53 == 0:  # exactly on a rate's effective date
        placed = "2023-%02d-15T00:00:00Z" % mo
    items = []
    for _ in range(random.randint(1, 4)):
        items.append(("SKU%03d" % random.randint(1, 80), random.randint(1, 6),
                      random.choice([199, 999, 1250, 333, 4995, 1999, 75, 2499]),
                      random.choice([0, 0, 500, 1250, 333, 1500])))
    ref = "EXT-%05d" % k
    status = random.choices(["shipped", "delivered", "cancelled", "pending"], [4, 5, 1, 1])[0]
    first_id = add_order(c, ref, status, cur, placed, placed, items)
    if k % 9 == 0:  # a later revision of the same external order
        upd = "2023-%02d-%02dT12:00:00Z" % (mo, min(28, dy + 1)) if k % 2 else placed
        st2 = random.choice(["shipped", "delivered", "cancelled"])
        items2 = [(s, q + 1, p, d) for (s, q, p, d) in items][: max(1, len(items) - (k % 2))]
        add_order(c, ref, st2, cur, placed, upd, items2)
    if k % 7 == 0:
        tot = sum(q * p for (_, q, p, _) in items)
        rid += 1
        db.execute("insert into refunds values(?,?,?)", (rid, first_id, random.choice([100, 499, tot * 3, 2500])))
        if k % 21 == 0:
            rid += 1
            db.execute("insert into refunds values(?,?,?)", (rid, first_id, 333))
# two DE customers with identical history: an exact tie
for c in (1, 6):
    add_order(c, "TIE-%d" % c, "shipped", "EUR", "2023-06-10T08:00:00Z", "2023-06-10T08:00:00Z", [("TIEX", 3, 100000, 0)])
db.commit()
db.close()
PY
mkdir -p out
