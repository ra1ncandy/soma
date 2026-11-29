import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
import ref  # noqa: E402


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def dump(path):
    c = sqlite3.connect(path)
    try:
        return list(c.iterdump())
    finally:
        c.close()


if not os.path.isfile(os.path.join(ws, "migrate.py")):
    fail("migrate.py is missing")

COLS = {
    "users": ["id", "email", "name", "created_at"],
    "users_archive": ["id", "email", "name", "created_at"],
    "orders": ["id", "user_id", "total_cents", "placed_at", "note"],
    "orders_archive": ["id", "user_id", "total_cents", "placed_at", "note"],
    "products": ["id", "name"],
    "tags": ["id", "name"],
    "product_tags": ["product_id", "tag_id"],
}


def run(work, db):
    return subprocess.run([sys.executable, "migrate.py", db], cwd=work, capture_output=True, text=True, timeout=60,
                          env=dict(os.environ, HOME=work, PYTHONDONTWRITEBYTECODE="1"))


with tempfile.TemporaryDirectory() as tmp:
    pristine = os.path.join(tmp, "pristine")
    os.makedirs(pristine)
    r = subprocess.run(["sh", os.path.join(here, "setup.sh")], cwd=pristine, capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, HOME=pristine, LC_ALL="C"))
    if r.returncode != 0:
        fail("grader could not regenerate the pristine database")
    v1 = os.path.join(pristine, "app.sqlite")
    want = ref.expected(v1)

    def fresh(name, src):
        work = os.path.join(tmp, name)
        shutil.copytree(ws, work, ignore=shutil.ignore_patterns("*.sqlite", "*.db", "__pycache__"))
        shutil.copy(src, os.path.join(work, "app.sqlite"))
        return work, os.path.join(work, "app.sqlite")

    # 1. the real migration
    work, db = fresh("good", v1)
    r = run(work, db)
    if r.returncode != 0:
        fail("migrate.py failed on valid data: " + r.stderr.strip()[-300:])
    c = sqlite3.connect(db)
    try:
        if c.execute("PRAGMA user_version").fetchone()[0] != 2:
            fail("PRAGMA user_version is not 2 after migration")
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            fail("integrity_check fails")
        if c.execute("PRAGMA foreign_key_check").fetchall():
            fail("foreign_key_check reports violations")
        tables = {t[0] for t in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")}
        if tables != set(COLS):
            fail("tables are %s, expected exactly %s" % (sorted(tables), sorted(COLS)))
        for t, cols in COLS.items():
            got = [x[1] for x in c.execute("PRAGMA table_info(%s)" % t)]
            if got != cols:
                fail("table %s has columns %s, expected %s" % (t, got, cols))

        def fks(t):
            return sorted((x[2], x[3], x[4]) for x in c.execute("PRAGMA foreign_key_list(%s)" % t))
        expect_fk = {
            "orders": [("users", "user_id", "id")],
            "orders_archive": [("users_archive", "user_id", "id")],
            "product_tags": [("products", "product_id", "id"), ("tags", "tag_id", "id")],
        }
        for t, e in expect_fk.items():
            if fks(t) != sorted(e):
                fail("foreign keys of %s are %s, expected %s" % (t, fks(t), sorted(e)))
        for t, col in (("users", "email"), ("tags", "name")):
            ok = False
            for idx in c.execute("PRAGMA index_list(%s)" % t):
                if idx[2] == 1 and [x[2] for x in c.execute("PRAGMA index_info(%s)" % idx[1])] == [col]:
                    ok = True
            if not ok:
                fail("%s.%s must be UNIQUE" % (t, col))
        if c.execute("select count(*) from orders where typeof(total_cents)!='integer'").fetchone()[0]:
            fail("orders.total_cents must hold integers")
        for t, cols in COLS.items():
            rows = c.execute("select %s from %s order by 1, 2" % (",".join(cols), t)).fetchall()
            exp = want[t]
            if [tuple(x) for x in rows] != [tuple(x) for x in sorted(exp, key=lambda z: (z[0], z[1]))]:
                for a, b in zip(rows, sorted(exp, key=lambda z: (z[0], z[1]))):
                    if tuple(a) != tuple(b):
                        fail("table %s differs: got %r, want %r" % (t, a, b))
                fail("table %s has %d rows, expected %d" % (t, len(rows), len(exp)))
    finally:
        c.close()

    # 2. idempotent: a second run succeeds and changes nothing
    before = dump(db)
    r = run(work, db)
    if r.returncode != 0:
        fail("second run on an already migrated database must exit 0")
    if dump(db) != before:
        fail("second run changed the database")

    # 3. invalid data: an order whose user does not exist. Must fail and leave the file untouched.
    bad_src = os.path.join(tmp, "bad_src.sqlite")
    shutil.copy(v1, bad_src)
    c = sqlite3.connect(bad_src)
    c.execute("insert into orders values(100000, 99999, 12.5, 1600000000, 'orphan')")
    c.commit()
    c.close()
    work2, db2 = fresh("bad", bad_src)
    before = dump(db2)
    r = run(work2, db2)
    if r.returncode == 0:
        fail("migrate.py must exit non-zero when an order references a missing user")
    c = sqlite3.connect(db2)
    uv = c.execute("PRAGMA user_version").fetchone()[0]
    c.close()
    if uv != 1 or dump(db2) != before:
        fail("a failed migration must leave the database exactly as it was (version 1, no partial changes)")

print("PASS")
