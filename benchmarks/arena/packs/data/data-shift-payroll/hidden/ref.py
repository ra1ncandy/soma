import csv
import math
from datetime import datetime, timezone
from fractions import Fraction
from zoneinfo import ZoneInfo

UTC = timezone.utc


def compute(data, variant=""):
    emps = {}
    with open(data + "/employees.csv", newline="") as f:
        for r in csv.DictReader(f):
            emps[r["employee"]] = (ZoneInfo(r["tz"]), int(r["rate_cents_per_hour"]))
    by = {}
    with open(data + "/shifts.csv", newline="") as f:
        for r in csv.DictReader(f):
            tz = emps[r["employee"]][0]

            def conv(s):
                dt = datetime.strptime(s, "%Y-%m-%d %H:%M")
                if "notz" in variant:
                    return dt.replace(tzinfo=UTC)
                return dt.replace(tzinfo=tz).astimezone(UTC)
            by.setdefault(r["employee"], []).append((conv(r["start_local"]), conv(r["end_local"]), r["shift_id"]))
    weekly = {}
    overlaps = []
    for emp, ss in by.items():
        tz, rate = emps[emp]
        ss.sort()
        # overlap pairs
        for i in range(len(ss)):
            for j in range(i + 1, len(ss)):
                lo = max(ss[i][0], ss[j][0])
                hi = min(ss[i][1], ss[j][1])
                if hi > lo:
                    a, b = sorted([ss[i][2], ss[j][2]])
                    overlaps.append([emp, a, b, int((hi - lo).total_seconds() // 60)])
        if "nomerge" in variant:
            blocks = [(s, e) for s, e, _ in ss]
        else:
            blocks = []
            for s, e, _ in ss:
                if blocks and s <= blocks[-1][1]:
                    if e > blocks[-1][1]:
                        blocks[-1] = (blocks[-1][0], e)
                else:
                    blocks.append((s, e))
        for s, e in blocks:
            mins = int((e - s).total_seconds() // 60)
            ge = 1 if 'breakge' in variant else 0
            paid = mins - (45 if mins + ge > 540 else 30 if mins + ge > 360 else 0)
            anchor = (e if "endweek" in variant else s).astimezone(tz)
            iso = anchor.isocalendar()
            key = (emp, "%04d-W%02d" % (iso[0], iso[1]))
            weekly[key] = weekly.get(key, 0) + paid
    rows = []
    for (emp, wk) in sorted(weekly):
        paid = weekly[(emp, wk)]
        rate = emps[emp][1]
        reg = min(paid, 2400)
        ot = paid - reg
        pay = math.floor(Fraction(reg * rate, 60) + Fraction(ot * rate * 3, 120) + Fraction(1, 2))
        rows.append([emp, wk, paid, reg, ot, pay])
    overlaps.sort()
    return rows, overlaps
