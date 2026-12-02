"""Deterministic snapshot-directory generator for ho-data-customer-history.

usage: python3 gen.py <seed> <outdir>   (seed 0 is the set shipped in the workspace)
"""
import csv
import io
import os
import random
import sys
from datetime import date, timedelta

PLANS = ["free", "pro", "team", "enterprise"]
REGIONS = ["EU", "US", "APAC", ""]
FIRST = ["Ana", "Ben", "Chen", "Dara", "Eli", "Fay", "Gus", "Hana", "Ivo", "Jun", "Kai", "Lea", "Mo", "Nia", "Oz"]
LAST = ["Abe", "Bell", "Cruz", "Dunn", "Eze", "Fox", "Gray", "Holt", "Ito", "Jones, Jr.", "Kim", "O'Neil"]


def new_row(rnd, i):
    return {
        "name": "%s %s" % (rnd.choice(FIRST), rnd.choice(LAST)),
        "email": "user%03d@%s" % (i, rnd.choice(["example.com", "corp.example.org"])),
        "plan": rnd.choice(PLANS),
        "region": rnd.choice(REGIONS),
    }


def mutate(rnd, row, i):
    row = dict(row)
    k = rnd.choice(["name", "email", "plan", "region"])
    if k == "name":
        row["name"] = "%s %s" % (rnd.choice(FIRST), rnd.choice(LAST))
    elif k == "email":
        row["email"] = "user%03d.%d@example.com" % (i, rnd.randint(1, 9))
    elif k == "plan":
        row["plan"] = rnd.choice([p for p in PLANS if p != row["plan"]])
    else:
        row["region"] = rnd.choice([r for r in REGIONS if r != row["region"]])
    return row


def noisy(rnd, row):
    """Same values, different spelling: must normalise to the same version."""
    r = dict(row)
    if rnd.random() < 0.25:
        r["email"] = r["email"].upper()
    if rnd.random() < 0.25:
        r["plan"] = " " + r["plan"].capitalize() + " "
    if rnd.random() < 0.2 and r["region"]:
        r["region"] = r["region"].lower()
    if rnd.random() < 0.2:
        r["name"] = "  " + r["name"].replace(" ", "   ", 1) + " "
    if rnd.random() < 0.1:
        r["region"] = "  " + r["region"] if r["region"] else "   "
    return r


def make(seed, outdir, ndays=26, nids=22):
    rnd = random.Random(seed * 7919 + 11)
    os.makedirs(outdir, exist_ok=True)
    state = {}
    for i in range(1, nids + 1):
        if rnd.random() < 0.7:
            state["C%03d" % i] = new_row(rnd, i)
    absent = [("C%03d" % i) for i in range(1, nids + 1) if ("C%03d" % i) not in state]
    d = date(2024, 2, 20)
    days = []
    for n in range(ndays):
        if n == 0 or rnd.random() > 0.3:
            days.append(d)
        d += timedelta(days=1)
    # guarantee a leap day snapshot, a month change and a multi-day gap
    for must in (date(2024, 2, 29), date(2024, 3, 1)):
        if must not in days:
            days.append(must)
    days = sorted(set(days))
    for a, b in zip(days, days[1:]):
        if (b - a).days > 1:
            break
    else:
        days.remove(days[len(days) // 2])
    empty_day = days[len(days) * 2 // 3]
    cols = ["id", "name", "email", "plan", "region"]
    first = True
    for day in days:
        if not first:
            for cid in list(state):
                if rnd.random() < 0.05:
                    del state[cid]
                    absent.append(cid)
                elif rnd.random() < 0.15:
                    state[cid] = mutate(rnd, state[cid], int(cid[1:]))
            for cid in list(absent):
                if rnd.random() < 0.3:
                    absent.remove(cid)
                    state[cid] = new_row(rnd, int(cid[1:]))
            if rnd.random() < 0.3:
                nid = "C%03d" % (nids + 1 + len(days) + rnd.randint(0, 5000))
                state[nid] = new_row(rnd, int(nid[1:]))
        first = False
        order = cols + (["notes"] if rnd.random() < 0.6 else [])
        rnd.shuffle(order)
        header = [c if rnd.random() < 0.7 else (" " + c.upper()) for c in order]
        rows = []
        ids = sorted(state)
        rnd.shuffle(ids)
        if day == empty_day:
            ids = []
        for cid in ids:
            r = noisy(rnd, state[cid])
            r["id"] = cid if rnd.random() > 0.08 else " %s " % cid
            r["notes"] = rnd.choice(["", "vip", "call back", "x" * rnd.randint(1, 9)])
            if rnd.random() < 0.06:  # stale earlier line for the same id, later line wins
                stale = noisy(rnd, mutate(rnd, state[cid], int(cid[1:])))
                stale["id"] = r["id"]
                stale["notes"] = "stale"
                rows.append([stale[c] for c in order])
            rows.append([r[c] for c in order])
        # broken rows: a short row for an id that is not in the snapshot, a row with an empty id
        if day != empty_day and rnd.random() < 0.7:
            rows.insert(rnd.randint(0, len(rows)), ["G%03d" % rnd.randint(0, 999), "Ghost"])
        if day != empty_day and rnd.random() < 0.5:
            rows.insert(rnd.randint(0, len(rows)), ["   " if c == "id" else "n" for c in order])
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n" if rnd.random() < 0.3 else "\n")
        w.writerow(header)
        for r in rows:
            w.writerow(r)
        data = buf.getvalue().encode("utf-8")
        if rnd.random() < 0.25:
            data = b"\xef\xbb\xbf" + data
        with open(os.path.join(outdir, day.isoformat() + ".csv"), "wb") as f:
            f.write(data)
    # files that are not snapshots
    gap_day = None
    for a, b in zip(days, days[1:]):
        if (b - a).days > 1:
            gap_day = a + timedelta(days=1)
            break
    open(os.path.join(outdir, gap_day.isoformat() + ".csv"), "wb").close()  # failed export: zero bytes
    for junk in ("2024-02-30.csv", "latest.csv", days[0].isoformat() + ".csv.bak", "README.txt", "2024-3-5.csv"):
        with open(os.path.join(outdir, junk), "w") as f:
            f.write("id,name,email,plan,region\nC001,Junk,junk@example.com,free,EU\n")
    return days


if __name__ == "__main__":
    make(int(sys.argv[1]), sys.argv[2])
