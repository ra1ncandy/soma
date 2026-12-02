"""Deterministic hotel database generator for ho-data-room-views.

usage: python3 gen.py <seed> <db_path>   (seed 0 is the database shipped in the workspace)
"""
import random
import sqlite3
import sys
from datetime import date, timedelta

SCHEMA = """
CREATE TABLE rooms (
  room TEXT PRIMARY KEY,
  floor INTEGER NOT NULL
);
CREATE TABLE reservations (
  id INTEGER PRIMARY KEY,
  room TEXT NOT NULL REFERENCES rooms(room),
  guest TEXT NOT NULL,
  check_in TEXT NOT NULL,
  check_out TEXT NOT NULL,
  status TEXT NOT NULL
);
"""

GUESTS = ["Okafor", "Lindqvist", "Tanaka", "Moreau", "Silva", "Novak", "Haddad", "Brandt", "Ito", "Quinn"]
STATUSES = ["confirmed", "checked_in", "checked_out", "cancelled", "no_show"]


def make(seed, path, nrooms=12, nres=140, start=date(2023, 12, 10), span=130):
    rnd = random.Random(seed * 104729 + 5)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    rooms = ["%d%02d" % (1 + i // 5, 1 + i % 5) for i in range(nrooms)]
    for r in rooms:
        db.execute("INSERT INTO rooms VALUES (?,?)", (r, int(r[0])))
    rid = 100
    rows = []

    def add(room, a, b, status=None, guest=None):
        nonlocal rid
        rid += rnd.randint(1, 4)
        st = status or rnd.choices(STATUSES, [6, 2, 6, 3, 2])[0]
        k = rnd.random()
        if k < 0.15:
            st = st.upper()
        elif k < 0.25:
            st = " " + st.capitalize() + " "
        rows.append((rid, room, guest or rnd.choice(GUESTS), a.isoformat(), b.isoformat(), st))

    for _ in range(nres):
        room = rnd.choice(rooms)
        a = start + timedelta(days=rnd.randint(0, span))
        n = rnd.choice([1, 1, 2, 2, 3, 3, 4, 5, 7, 10, 14, 21])
        add(room, a, a + timedelta(days=n))
    # structural cases: back to back stays, a long stay containing a short one, a duplicate,
    # a stay across the leap day and the new year, zero-night and reversed rows
    room = rooms[0]
    a = date(2023, 12, 28)
    add(room, a, a + timedelta(days=5), "confirmed")
    add(room, a + timedelta(days=5), a + timedelta(days=8), "checked_out")
    add(room, a + timedelta(days=20), a + timedelta(days=60), "confirmed")
    add(room, a + timedelta(days=30), a + timedelta(days=33), "confirmed")
    add(room, a + timedelta(days=30), a + timedelta(days=33), "Confirmed")
    add(room, a + timedelta(days=70), a + timedelta(days=71), "confirmed")
    add(rooms[1], date(2024, 2, 27), date(2024, 3, 2), "checked_in")
    add(rooms[1], date(2024, 2, 28), date(2024, 2, 29), "cancelled")
    add(rooms[2], date(2024, 3, 5), date(2024, 3, 5), "confirmed")
    add(rooms[2], date(2024, 3, 9), date(2024, 3, 7), "confirmed")
    add(rooms[2], date(2024, 3, 1), date(2024, 3, 4), "confirmed")
    add(rooms[2], date(2024, 3, 6), date(2024, 3, 8), "no_show")
    add(rooms[2], date(2024, 3, 10), date(2024, 3, 12), "confirmed")
    add(rooms[3], date(2023, 12, 30), date(2024, 1, 3), "confirmed")
    rnd.shuffle(rows)
    db.executemany("INSERT INTO reservations VALUES (?,?,?,?,?,?)", rows)
    db.commit()
    db.close()


if __name__ == "__main__":
    make(int(sys.argv[1]), sys.argv[2])
