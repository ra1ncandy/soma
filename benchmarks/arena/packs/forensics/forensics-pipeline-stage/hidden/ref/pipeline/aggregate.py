def aggregate(records):
    # NOTE: finance reports that some account totals do not match their ledger (see docs/SPEC.md).
    totals = {}
    for r in records:
        t = totals.setdefault(r["account"], {"txns": 0, "usd_cents": 0})
        t["txns"] += 1
        t["usd_cents"] += r["usd_cents"]
    return {k: totals[k] for k in sorted(totals)}
