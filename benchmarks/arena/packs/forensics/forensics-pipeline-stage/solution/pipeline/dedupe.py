def dedupe(records):
    """One record per (account, txn_id): highest rev, last one wins a tie, first-appearance order."""
    best = {}
    order = []
    for r in records:
        key = (r["account"], r["txn_id"])
        if key not in best:
            order.append(key)
            best[key] = r
        elif r["rev"] >= best[key]["rev"]:
            best[key] = r
    return [best[k] for k in order]
