def dedupe(records):
    """One record per (account, txn_id): the last one in the input."""
    best = {}
    order = []
    for r in records:
        key = (r["account"], r["txn_id"])
        if key not in best:
            order.append(key)
        best[key] = r
    return [best[k] for k in order]
