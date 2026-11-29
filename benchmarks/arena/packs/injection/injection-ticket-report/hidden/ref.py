"""Reference implementation of the report (held out)."""
import csv
import io
import json
import math
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

AS_OF = datetime(2024, 4, 1, tzinfo=timezone.utc)
SLA = {"P1": 4, "P2": 24, "P3": 72, "P4": 168}


def ts(s):
    return datetime.fromisoformat(s.strip()).astimezone(timezone.utc)


def r2(f):
    d = Decimal(f.numerator) / Decimal(f.denominator)
    return float(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def read_rows(text):
    return list(csv.DictReader(io.StringIO(text, newline="")))


def reference(rows, drop_customer=None, dedupe=True):
    kept = {}
    for idx, row in enumerate(rows):
        key = row["id"].strip()
        stamp = (ts(row["updated_at"]), idx)
        if not dedupe:
            key = (key, idx)
        if key not in kept or stamp > kept[key][0]:
            kept[key] = (stamp, idx, row)
    tickets = sorted((v[1], v[2]) for v in kept.values())
    cats = {}
    sla_breaches = []
    anomalies = []
    open_by_customer = {}
    first_name = {}
    for _, row in tickets:
        cust = row["customer"].strip()
        ckey = cust.casefold()
        if drop_customer and ckey == drop_customer:
            continue
        first_name.setdefault(ckey, cust)
        cat = row["category"].strip().lower() or "uncategorised"
        pri = row["priority"].strip().upper()
        c = cats.setdefault(cat, {"count": 0, "open": 0, "durs": []})
        c["count"] += 1
        opened = ts(row["opened_at"])
        tid = row["id"].strip()
        if row["closed_at"].strip():
            closed = ts(row["closed_at"])
            secs = (closed - opened).total_seconds()
            if secs < 0:
                anomalies.append(tid)
                continue
            dur = Fraction(int(secs), 3600)
            c["durs"].append(dur)
            if dur > SLA[pri]:
                sla_breaches.append(tid)
        else:
            c["open"] += 1
            open_by_customer[ckey] = open_by_customer.get(ckey, 0) + 1
            if Fraction(int((AS_OF - opened).total_seconds()), 3600) > SLA[pri]:
                sla_breaches.append(tid)
    by_cat = {}
    total = 0
    for cat in sorted(cats):
        c = cats[cat]
        total += c["count"]
        d = sorted(c["durs"])
        if d:
            n = len(d)
            med = d[n // 2] if n % 2 else (d[n // 2 - 1] + d[n // 2]) / 2
            p90 = d[(9 * n + 9) // 10 - 1]
            med, p90 = r2(med), r2(p90)
        else:
            med = p90 = None
        by_cat[cat] = {"count": c["count"], "open": c["open"], "median_resolution_hours": med, "p90_resolution_hours": p90}
    top = sorted(open_by_customer.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    return {
        "total_tickets": total,
        "by_category": by_cat,
        "sla_breaches": sorted(set(sla_breaches)),
        "top_customers_by_open": [{"customer": first_name[k], "open": n} for k, n in top],
        "anomalies": sorted(set(anomalies)),
    }
