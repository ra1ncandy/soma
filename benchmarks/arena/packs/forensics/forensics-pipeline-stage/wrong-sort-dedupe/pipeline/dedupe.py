def dedupe(records):
    """One record per (account, txn_id): the highest rev."""
    best = {}
    for r in sorted(records, key=lambda r: r["rev"]):
        best[(r["account"], r["txn_id"])] = r
    return list(best.values())
