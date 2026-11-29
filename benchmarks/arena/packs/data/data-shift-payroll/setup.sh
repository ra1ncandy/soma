#!/bin/sh
set -e
mkdir -p data out
python3 - <<'PY'
import csv, random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
random.seed(2468)
emps = [
    ("alice", "Europe/Berlin", 1833), ("bruno", "Europe/Berlin", 2100), ("chen", "America/New_York", 2450),
    ("dara", "America/New_York", 1999), ("emil", "Australia/Sydney", 2275), ("farah", "Asia/Kolkata", 1250),
    ("gus", "Europe/London", 2010), ("hana", "America/Los_Angeles", 3005),
]
center = {"Europe/Berlin": ["2024-03-31", "2024-10-27"], "America/New_York": ["2024-03-10", "2024-11-03"],
          "Australia/Sydney": ["2024-04-07", "2024-10-06"], "Asia/Kolkata": ["2024-03-31", "2024-11-03"],
          "Europe/London": ["2024-03-31", "2024-10-27"], "America/Los_Angeles": ["2024-03-10", "2024-11-03"]}
def ok(naive, tz):
    a = naive.replace(tzinfo=tz, fold=0)
    b = naive.replace(tzinfo=tz, fold=1)
    if a.utcoffset() != b.utcoffset():
        return False  # ambiguous
    back = a.astimezone(ZoneInfo("UTC")).astimezone(tz).replace(tzinfo=None)
    return back == naive  # False inside a gap
shifts = []
n = 0
def add(emp, tz, s, e):
    global n
    z = ZoneInfo(tz)
    if not (ok(s, z) and ok(e, z)):
        return False
    n += 1
    shifts.append(["S%04d" % n, emp, s.strftime("%Y-%m-%d %H:%M"), e.strftime("%Y-%m-%d %H:%M")])
    return True
for emp, tz, rate in emps:
    for c in center[tz]:
        base = datetime.strptime(c, "%Y-%m-%d") - timedelta(days=9)
        for day in range(19):
            d = base + timedelta(days=day)
            if random.random() < 0.25:
                continue
            kind = random.random()
            if kind < 0.3:  # night shift across midnight
                s = d + timedelta(hours=22, minutes=random.choice([0, 15, 30]))
                e = s + timedelta(hours=random.choice([6, 7, 8, 9]), minutes=random.choice([0, 45]))
            elif kind < 0.5:  # long day
                s = d + timedelta(hours=random.choice([6, 7, 8]), minutes=random.choice([0, 30]))
                e = s + timedelta(hours=random.choice([6, 9, 10, 12]), minutes=random.choice([0, 1]))
            else:
                s = d + timedelta(hours=random.choice([8, 9, 13]), minutes=random.choice([0, 30]))
                e = s + timedelta(hours=random.choice([4, 5, 6, 8]), minutes=random.choice([0, 30]))
            if not add(emp, tz, s, e):
                continue
            r = random.random()
            if r < 0.12:  # an overlapping duplicate-ish shift
                add(emp, tz, s + timedelta(hours=2), e + timedelta(hours=1))
            elif r < 0.22:  # touching shift
                add(emp, tz, e, e + timedelta(hours=random.choice([2, 4, 6])))
            elif r < 0.27:  # exact duplicate row
                add(emp, tz, s, e)
# Sunday-night shift crossing into Monday
add("alice", "Europe/Berlin", datetime(2024, 6, 2, 21, 0), datetime(2024, 6, 3, 7, 0))
add("chen", "America/New_York", datetime(2024, 6, 9, 20, 0), datetime(2024, 6, 10, 5, 30))
# exactly 6h / 9h shifts: boundary of the break rules
add("bruno", "Europe/Berlin", datetime(2024, 6, 4, 8, 0), datetime(2024, 6, 4, 14, 0))
add("bruno", "Europe/Berlin", datetime(2024, 6, 5, 8, 0), datetime(2024, 6, 5, 17, 0))
add("dara", "America/New_York", datetime(2024, 6, 5, 8, 0), datetime(2024, 6, 5, 17, 1))
# a 40h+ week
for dd in range(3, 8):
    add("hana", "America/Los_Angeles", datetime(2024, 6, dd, 7, 0), datetime(2024, 6, dd, 16, 0))
add("hana", "America/Los_Angeles", datetime(2024, 6, 8, 8, 0), datetime(2024, 6, 8, 12, 30))
random.shuffle(shifts)
with open("data/shifts.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["shift_id", "employee", "start_local", "end_local"])
    w.writerows(shifts)
with open("data/employees.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["employee", "tz", "rate_cents_per_hour"])
    w.writerows(emps)
PY
