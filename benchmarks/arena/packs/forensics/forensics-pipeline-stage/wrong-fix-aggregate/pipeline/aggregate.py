def aggregate(records):
    # keep only the latest revision of each transaction before summing
    latest = {}
    for r in records:
        key = (r["account"], r["txn_id"])
        if key not in latest or r["rev"] >= latest[key]["rev"]:
            latest[key] = r
    totals = {}
    for r in latest.values():
        t = totals.setdefault(r["account"], {"txns": 0, "usd_cents": 0})
        t["txns"] += 1
        t["usd_cents"] += r["usd_cents"]
    return {k: totals[k] for k in sorted(totals)}
