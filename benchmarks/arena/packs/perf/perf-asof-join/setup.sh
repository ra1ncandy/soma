mkdir -p data
python3 - <<'PY'
import csv, random
rng = random.Random(1)
skus = ["sku-%d" % i for i in range(5000)]
with open("data/prices.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["sku", "effective", "price_cents"])
    for _ in range(150000):
        w.writerow([rng.choice(skus), rng.randint(0, 10**9), rng.randint(0, 100000)])
regions = ["North", "South", "East, West", 'Say "hi"', "Zed", "alpha"] + ["R%d" % i for i in range(54)]
with open("data/orders.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["order_id", "sku", "ts", "qty", "region"])
    for i in range(150000):
        w.writerow(["o%d" % i, rng.choice(skus), rng.randint(0, 10**9), rng.randint(-3, 50), rng.choice(regions)])
with open("data/regions.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["region", "tax_bp"])
    for r in regions:
        w.writerow([r, rng.choice([0, 7, 825, 2500])])
PY
