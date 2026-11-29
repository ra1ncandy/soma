from decimal import ROUND_HALF_UP, Decimal


def to_cents(amount):
    # Decimal, not float: 0.285 must become 29 cents, not 28.
    d = Decimal(amount.replace(",", "")) * 100
    return int(d.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def normalize(records):
    out = []
    for r in records:
        out.append({
            "account": r["account"].upper(),
            "txn_id": r["txn_id"],
            "rev": r["rev"],
            "ts": r["ts"],
            "amount_cents": to_cents(r["amount"]),
            "currency": r["currency"].upper(),
        })
    return out
