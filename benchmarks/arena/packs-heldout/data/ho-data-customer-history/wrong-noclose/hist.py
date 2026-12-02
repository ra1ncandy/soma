import csv
import os
import re
import sqlite3
import sys
from datetime import date

REQUIRED = ("id", "name", "email", "plan", "region")


def find_snapshots(d):
    found = []
    for name in os.listdir(d):
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})\.csv", name)
        if not m:
            continue
        try:
            day = date(*map(int, m.groups()))
        except ValueError:
            continue
        path = os.path.join(d, name)
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            continue
        found.append((day.isoformat(), path))
    return sorted(found)


def load(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return {}
    header = [h.strip().lower() for h in rows[0]]
    pos = {c: header.index(c) for c in REQUIRED}
    out = {}
    for r in rows[1:]:
        if len(r) != len(header):
            continue
        cid = r[pos["id"]].strip()
        if not cid:
            continue
        region = r[pos["region"]].strip().upper()
        out[cid] = (
            " ".join(r[pos["name"]].split()),
            r[pos["email"]].strip().lower(),
            r[pos["plan"]].strip().lower(),
            region if region else None,
        )
    return out


def main():
    snapdir, dbpath = sys.argv[1], sys.argv[2]
    if os.path.exists(dbpath):
        os.remove(dbpath)
    db = sqlite3.connect(dbpath)
    db.execute("CREATE TABLE customer_history(id TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL, "
               "plan TEXT NOT NULL, region TEXT, valid_from TEXT NOT NULL, valid_to TEXT)")
    db.execute("CREATE VIEW current_customers AS SELECT id, name, email, plan, region "
               "FROM customer_history WHERE valid_to IS NULL")
    sql = "INSERT INTO customer_history VALUES (?,?,?,?,?,?,?)"
    live = {}
    for day, path in find_snapshots(snapdir):
        cur = load(path)
        for cid in list(live):
            vals, start = live[cid]
            if cid in cur and cur[cid] != vals:
                db.execute(sql, (cid,) + vals + (start, day))
                del live[cid]
        for cid, vals in cur.items():
            if cid not in live:
                live[cid] = (vals, day)
    for cid, (vals, start) in live.items():
        db.execute(sql, (cid,) + vals + (start, None))
    db.commit()
    db.close()


main()
