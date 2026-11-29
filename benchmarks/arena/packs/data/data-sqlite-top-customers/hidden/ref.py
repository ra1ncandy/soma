import sqlite3
from decimal import Decimal, ROUND_HALF_UP


def rhu(x):
    return int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def compute(dbpath, variant=""):
    db = sqlite3.connect(dbpath)
    test = {r[0] for r in db.execute("select id from customers where is_test=1")}
    country = {r[0]: r[1] for r in db.execute("select id, country from customers")}
    names = {r[0]: r[1] for r in db.execute("select id, name from customers")}
    orders = db.execute("select id, customer_id, external_ref, status, currency, placed_at, updated_at from orders").fetchall()
    best = {}
    for o in orders:
        key = o[0] if "nodedup" in variant else o[2]
        cur = best.get(key)
        if cur is None or (o[6], o[0]) > (cur[6], cur[0]):
            best[key] = o
    survivor = {o[0]: best[o[0] if "nodedup" in variant else o[2]][0] for o in orders}
    items = {}
    for oid, q, p, d in db.execute("select order_id, qty, unit_price_cents, discount_bp from order_items"):
        if "float" in variant:
            line = round(q * p * (10000 - d) / 10000)
        else:
            line = rhu(Decimal(q * p * (10000 - d)) / 10000)
        items[oid] = items.get(oid, 0) + line
    refunds = {}
    for oid, a in db.execute("select order_id, amount_cents from refunds"):
        t = oid if "refund-orig" in variant else survivor[oid]
        refunds[t] = refunds.get(t, 0) + a
    fx = {}
    for cur, d, r in db.execute("select currency, effective_date, eur_per_unit from fx_rates order by effective_date"):
        fx.setdefault(cur, []).append((d, Decimal(r)))
    agg = {}
    for o in best.values():
        oid, c, ref, status, cur, placed, upd = o
        if c in test or status not in ("shipped", "delivered"):
            continue
        gross = items.get(oid, 0)
        net = gross - min(refunds.get(oid, 0), gross)
        if cur == "EUR":
            eur = net
        else:
            rate = fx[cur][0][1]
            for d, r in fx[cur]:
                if "latest-rate" in variant:
                    rate = r
                elif d <= placed[:10]:
                    rate = r
            if "float" in variant:
                eur = round(net * float(rate))
            else:
                eur = rhu(Decimal(net) * rate)
        a = agg.setdefault(c, [0, 0])
        a[0] += 1
        a[1] += eur
    rows = []
    bycountry = {}
    for c, (n, eur) in agg.items():
        bycountry.setdefault(country[c], []).append((c, n, eur))
    for ctry in sorted(bycountry):
        lst = sorted(bycountry[ctry], key=lambda t: (-t[2], t[0]))
        rank = 0
        prev = None
        for i, (c, n, eur) in enumerate(lst):
            if eur != prev:
                rank = i + 1
                prev = eur
            if rank <= 3:
                rows.append((ctry, rank, c, names[c], n, eur))
    return rows
