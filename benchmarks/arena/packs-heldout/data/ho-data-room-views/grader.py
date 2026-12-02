import os
import sqlite3
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
import gen  # noqa: E402
import ref  # noqa: E402

COLS = {
    "double_bookings": ("room", "res_a", "res_b"),
    "room_nights": ("room", "month", "nights"),
    "vacancy_gaps": ("room", "gap_start", "gap_end", "nights"),
}


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def apply_views(sql, dbpath, label):
    db = sqlite3.connect(dbpath)
    before = db.execute("SELECT group_concat(id || room || check_in || check_out || status) FROM "
                        "(SELECT * FROM reservations ORDER BY id)").fetchone()
    try:
        db.executescript(sql)
    except sqlite3.Error as e:
        fail("%s: views.sql does not run cleanly on a fresh database: %s" % (label, e))
    got = {}
    for view, cols in COLS.items():
        try:
            names = [r[1] for r in db.execute("SELECT * FROM pragma_table_info(?)", (view,))]
            if sorted(names) != sorted(cols):
                fail("%s: view %s has columns %s, expected %s" % (label, view, names, list(cols)))
            got[view] = sorted(tuple(r) for r in db.execute("SELECT %s FROM %s" % (", ".join(cols), view)))
        except sqlite3.Error as e:
            fail("%s: cannot query view %s: %s" % (label, view, e))
    after = db.execute("SELECT group_concat(id || room || check_in || check_out || status) FROM "
                       "(SELECT * FROM reservations ORDER BY id)").fetchone()
    db.close()
    if before != after:
        fail("%s: views.sql changed the reservations table" % label)
    return got


def naive_lead_gaps(path):
    """What a 'gap to the next reservation' query would give; the real answer must differ from it."""
    db = sqlite3.connect(path)
    res = sorted(ref.active(db), key=lambda t: (t[1], t[2], t[0]))
    db.close()
    out = []
    for x, y in zip(res, res[1:]):
        if x[1] == y[1] and y[2] > x[3]:
            out.append((x[1], x[3].isoformat(), y[2].isoformat(), (y[2] - x[3]).days))
    return sorted(out)


def main():
    p = os.path.join(ws, "views.sql")
    if not os.path.isfile(p):
        fail("views.sql is missing")
    try:
        sql = open(p, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        fail("cannot read views.sql: %s" % e)
    with tempfile.TemporaryDirectory() as tmp:
        for seed in (0, 1, 2, 3):
            path = os.path.join(tmp, "h%d.db" % seed)
            gen.make(seed, path)
            want = ref.compute(path)
            # the generated data must really exercise the rules
            assert len(want["double_bookings"]) > 5 and len(want["vacancy_gaps"]) > 10
            assert naive_lead_gaps(path) != want["vacancy_gaps"], "data does not separate gaps from consecutive-row gaps"
            db = sqlite3.connect(path)
            raw = sum((ref.d(b) - ref.d(a)).days for a, b, st in db.execute(
                "SELECT check_in, check_out, status FROM reservations") if st.strip().lower() in
                ("confirmed", "checked_in", "checked_out") and ref.d(b) > ref.d(a))
            db.close()
            assert raw > sum(n for _, _, n in want["room_nights"]), "no night is booked twice"
            got = apply_views(sql, path, "database %d" % seed)
            for view in COLS:
                if got[view] != want[view]:
                    g, w = got[view], want[view]
                    extra = [x for x in g if x not in w][:3]
                    miss = [x for x in w if x not in g][:3]
                    fail("database %d: view %s has %d rows, expected %d (unexpected %s, missing %s)" % (
                        seed, view, len(g), len(w), extra, miss))
        # an empty database
        path = os.path.join(tmp, "empty.db")
        db = sqlite3.connect(path)
        db.executescript(gen.SCHEMA)
        db.commit()
        db.close()
        got = apply_views(sql, path, "empty database")
        for view in COLS:
            if got[view]:
                fail("empty database: view %s should have no rows" % view)
    print("PASS")


main()
