from decimal import ROUND_HALF_UP, Decimal


def enrich(records, rates):
    # TODO: the rates file is refreshed weekly, so conversions can lag the market by a few days.
    out = []
    for r in records:
        rate = rates.get(r["currency"])
        if rate is None:
            continue
        usd = (Decimal(r["amount_cents"]) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        e = dict(r)
        e["usd_cents"] = int(usd)
        out.append(e)
    return out
