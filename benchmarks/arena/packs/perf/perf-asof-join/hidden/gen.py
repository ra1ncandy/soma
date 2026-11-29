import csv
import io
import random

REGIONS = ["North", "South", "East, West", 'Say "hi"', "Zed", "alpha", "Beta", " lead", "", "A,B,C", "Ünï", "x"]


def _csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode()


def make(rng, nsku, nprice, norder, tmax, nregions=len(REGIONS), qtylo=-3, qtyhi=50):
    skus = ["sku-%d" % i if i % 7 else "S,%d" % i for i in range(nsku)]
    regions = REGIONS[:nregions] + ["R%d" % i for i in range(max(0, nregions - len(REGIONS)))]
    prices = []
    for _ in range(nprice):
        prices.append((rng.choice(skus), rng.randint(0, tmax), rng.randint(0, 100000)))
    # exact ties on (sku, effective) with different prices; later rows must win
    for _ in range(nprice // 10):
        s, e, _c = rng.choice(prices)
        prices.append((s, e, rng.randint(0, 100000)))
    rng.shuffle(prices)
    taxes = [(r, rng.choice([0, 1, 7, 825, 1999, 2500])) for r in regions if rng.random() < 0.85]
    if taxes:
        taxes.append((taxes[0][0], 9999))  # a repeated region: the first row counts
    rng.shuffle(taxes)
    first = {}
    orders = []
    for i in range(norder):
        if rng.random() < 0.5 and prices:
            ts = rng.choice(prices)[1]
        else:
            ts = rng.randint(-5, tmax + 5)
        sku = rng.choice(skus) if rng.random() < 0.97 else "ghost-%d" % rng.randint(0, 9)
        orders.append(("o%d" % i, sku, ts, rng.randint(qtylo, qtyhi), rng.choice(regions)))
    return (_csv([("sku", "effective", "price_cents")] + prices),
            _csv([("order_id", "sku", "ts", "qty", "region")] + orders),
            _csv([("region", "tax_bp")] + taxes))


def big():
    rng = random.Random(8080)
    return make(rng, 5000, 150000, 150000, 10 ** 9, nregions=60)
