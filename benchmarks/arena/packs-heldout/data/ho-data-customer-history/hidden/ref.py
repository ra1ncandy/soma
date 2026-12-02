"""Oracle for ho-data-customer-history: returns the sorted history rows for a snapshot directory."""
import csv
import os
import re
from datetime import date


def snapshots(d):
    out = []
    for name in os.listdir(d):
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})\.csv", name)
        if not m:
            continue
        try:
            day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        p = os.path.join(d, name)
        if os.path.getsize(p) == 0:
            continue
        out.append((day.isoformat(), p))
    out.sort()
    return out


def read(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return {}
    head = [h.strip().lower() for h in rows[0]]
    idx = {h: head.index(h) for h in ("id", "name", "email", "plan", "region")}
    cur = {}
    for r in rows[1:]:
        if len(r) != len(head):
            continue
        cid = r[idx["id"]].strip()
        if not cid:
            continue
        region = r[idx["region"]].strip().upper()
        cur[cid] = (
            " ".join(r[idx["name"]].split()),
            r[idx["email"]].strip().lower(),
            r[idx["plan"]].strip().lower(),
            region or None,
        )
    return cur


def compute(d):
    open_rows = {}
    done = []
    for day, p in snapshots(d):
        cur = read(p)
        for cid in list(open_rows):
            vals, start = open_rows[cid]
            if cid not in cur or cur[cid] != vals:
                done.append((cid,) + vals + (start, day))
                del open_rows[cid]
        for cid, vals in cur.items():
            if cid not in open_rows:
                open_rows[cid] = (vals, day)
    for cid, (vals, start) in open_rows.items():
        done.append((cid,) + vals + (start, None))
    return sorted(done, key=lambda t: tuple("" if x is None else x for x in t))
