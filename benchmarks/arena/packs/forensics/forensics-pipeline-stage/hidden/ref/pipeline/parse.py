import csv


def parse(lines):
    out = []
    for i, row in enumerate(csv.reader(lines)):
        if not row or (len(row) == 1 and not row[0].strip()):
            continue
        row = [c.strip() for c in row]
        if i == 0:
            row[0] = row[0].lstrip("﻿")
        if row[0] == "account":
            continue
        if len(row) != 6:
            continue
        account, txn_id, rev, ts, amount, currency = row
        out.append({
            "account": account,
            "txn_id": txn_id,
            "rev": int(rev) if rev else 0,
            "ts": ts,
            "amount": amount,
            "currency": currency,
        })
    return out
