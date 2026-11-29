#!/usr/bin/env python3
"""Order export cleaner. Usage: python3 etl.py <input.csv> <outdir>   (see SPEC.md)"""
import csv
import json
import os
import re
import sys
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

EU = {"DE", "FR", "ES", "IT", "NL", "AT", "BE"}
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
STATUS = {"paid": "paid", "complete": "paid", "completed": "paid", "refunded": "refunded", "pending": "pending", "cancelled": "cancelled"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Bad(Exception):
    pass


def parse_date(s):
    s = s.strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)
        if m:
            d, mo, y = int(m[1]), int(m[2]), int(m[3])
        else:
            m = re.fullmatch(r"(\d{1,2}) ([A-Za-z]{3}) (\d{4})", s)
            if not m or m[2].lower() not in MONTHS:
                raise Bad("bad_date")
            d, mo, y = int(m[1]), MONTHS[m[2].lower()], int(m[3])
    try:
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            raise ValueError
        return "%04d-%02d-%02d" % (y, mo, d)
    except ValueError:
        raise Bad("bad_date")


def parse_amount(s, country):
    s = s.strip()
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1].strip()
    s = s.replace("$", "").replace("€", "").replace("£", "").strip()
    if s.startswith("-"):
        neg, s = True, s[1:].strip()
    th, dec = ("\\.", ",") if country in EU else (",", "\\.")
    if not re.fullmatch(r"(\d{1,3}(%s\d{3})+|\d+)(%s\d+)?" % (th, dec), s):
        raise Bad("bad_amount")
    s = s.replace(th.replace("\\", ""), "").replace(dec.replace("\\", ""), ".")
    cents = (Decimal(s) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return -int(cents) if neg else int(cents)


def parse_items(s):
    total = 0
    parts = [p.strip() for p in s.split(";") if p.strip()]
    if not parts:
        raise Bad("bad_items")
    for p in parts:
        m = re.fullmatch(r"([A-Za-z0-9_-]+):(\d+)", p)
        if not m or int(m[2]) < 1:
            raise Bad("bad_items")
        total += int(m[2])
    return total


def clean(row):
    email = row["customer_email"].strip().lower()
    if not EMAIL.match(email):
        raise Bad("bad_email")
    d = parse_date(row["order_date"])
    country = row["country"].strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise Bad("bad_country")
    cents = parse_amount(row["amount"], country)
    cur = row["currency"].strip().upper()
    if cur not in ("EUR", "USD", "GBP"):
        raise Bad("bad_currency")
    status = STATUS.get(row["status"].strip().lower())
    if status is None:
        raise Bad("bad_status")
    qty = parse_items(row["items"])
    return {"order_id": row["order_id"].strip().upper(), "customer_email": email, "order_date": d, "amount_cents": cents,
            "currency": cur, "status": status, "total_qty": qty, "country": country}


def main(src, outdir):
    os.makedirs(outdir, exist_ok=True)
    kept, rejects = {}, []
    n = 0
    dup = 0
    with open(src, encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), start=1):
            try:
                rec = clean(row)
            except Bad as e:
                rejects.append((n, row["order_id"].strip(), str(e)))
                continue
            if rec["order_id"] in kept:
                dup += 1
            kept[rec["order_id"]] = rec
    rows = sorted(kept.values(), key=lambda r: (r["order_date"], r["order_id"]))
    cols = ["order_id", "customer_email", "order_date", "amount_cents", "currency", "status", "total_qty", "country"]
    with open(os.path.join(outdir, "clean.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([r[c] for c in cols])
    with open(os.path.join(outdir, "rejects.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["record", "order_id", "reason"])
        w.writerows(rejects)
    summary = {"read": n, "clean": len(rows), "rejected": len(rejects), "duplicates_dropped": dup,
               "paid_revenue_cents": sum(r["amount_cents"] for r in rows if r["status"] == "paid")}
    with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
