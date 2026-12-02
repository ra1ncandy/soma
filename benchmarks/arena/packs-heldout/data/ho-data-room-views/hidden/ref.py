"""Oracle for ho-data-room-views, computed from the base tables in plain Python."""
import sqlite3
from datetime import date, timedelta


def d(s):
    return date.fromisoformat(s)


def active(db):
    out = []
    for rid, room, a, b, st in db.execute("SELECT id, room, check_in, check_out, status FROM reservations"):
        if st.strip().lower() not in ("confirmed", "checked_in", "checked_out"):
            continue
        if not d(b) > d(a):
            continue
        out.append((rid, room, d(a), d(b)))
    return out


def compute(path):
    db = sqlite3.connect(path)
    res = active(db)
    db.close()
    doubles = []
    for x in res:
        for y in res:
            if x[0] < y[0] and x[1] == y[1] and x[2] < y[3] and y[2] < x[3]:
                doubles.append((x[1], x[0], y[0]))
    nights = {}
    byroom = {}
    for _, room, a, b in res:
        n = a
        while n < b:
            nights.setdefault((room, n.isoformat()[:7]), set()).add(n)
            n += timedelta(days=1)
        byroom.setdefault(room, []).append((a, b))
    room_nights = [(r, m, len(s)) for (r, m), s in nights.items()]
    gaps = []
    for room, iv in byroom.items():
        iv.sort()
        cur_a, cur_b = iv[0]
        for a, b in iv[1:]:
            if a > cur_b:
                gaps.append((room, cur_b.isoformat(), a.isoformat(), (a - cur_b).days))
                cur_a, cur_b = a, b
            else:
                cur_b = max(cur_b, b)
    return {"double_bookings": sorted(doubles), "room_nights": sorted(room_nights), "vacancy_gaps": sorted(gaps)}
