import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ws = os.path.abspath(sys.argv[1])
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
import gen  # noqa: E402
import ref  # noqa: E402


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def tree_hash(d):
    h = hashlib.sha256()
    for name in sorted(os.listdir(d)):
        h.update(name.encode() + b"\0")
        with open(os.path.join(d, name), "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def key(t):
    return tuple("" if x is None else x for x in t)


def run(tmp, snapdir, dbpath):
    try:
        r = subprocess.run([sys.executable, os.path.join(ws, "hist.py"), snapdir, dbpath], cwd=tmp,
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        fail("hist.py timed out")
    if r.returncode != 0:
        fail("hist.py exited with status %d: %s" % (r.returncode, r.stderr.strip()[-300:]))


def read_db(dbpath, label):
    try:
        db = sqlite3.connect(dbpath)
        cols = [r[1] for r in db.execute("PRAGMA table_info(customer_history)")]
        want = ["id", "name", "email", "plan", "region", "valid_from", "valid_to"]
        if cols != want:
            fail("%s: customer_history columns are %s, expected %s" % (label, cols, want))
        rows = [tuple(r) for r in db.execute(
            "SELECT id, name, email, plan, region, valid_from, valid_to FROM customer_history")]
        cur = [tuple(r) for r in db.execute("SELECT id, name, email, plan, region FROM current_customers")]
        kind = db.execute("SELECT type FROM sqlite_master WHERE name='current_customers'").fetchone()
        db.close()
    except sqlite3.Error as e:
        fail("%s: cannot read the database: %s" % (label, e))
    if not kind or kind[0] != "view":
        fail("%s: current_customers is not a view" % label)
    return rows, cur


def check(tmp, snapdir, label, junk_db=False):
    want = ref.compute(snapdir)
    before = tree_hash(snapdir)
    dbpath = os.path.join(tmp, label + ".db")
    if junk_db:
        j = sqlite3.connect(dbpath)
        j.execute("CREATE TABLE customer_history(id TEXT, junk TEXT)")
        j.execute("INSERT INTO customer_history VALUES ('zzz', 'old')")
        j.commit()
        j.close()
    run(tmp, snapdir, dbpath)
    rows, cur = read_db(dbpath, label)
    if tree_hash(snapdir) != before:
        fail("%s: hist.py modified the snapshot directory" % label)
    if sorted(rows, key=key) != want:
        g, w = sorted(rows, key=key), want
        if len(g) != len(w):
            extra = [x for x in g if x not in w][:2]
            miss = [x for x in w if x not in g][:2]
            fail("%s: customer_history has %d rows, expected %d (e.g. unexpected %s, missing %s)" % (
                label, len(g), len(w), extra, miss))
        for a, b in zip(g, w):
            if a != b:
                fail("%s: customer_history row differs: got %s, expected %s" % (label, a, b))
    want_cur = sorted((t[:5] for t in want if t[6] is None), key=key)
    if sorted(cur, key=key) != want_cur:
        fail("%s: current_customers does not hold exactly the open versions" % label)
    # second run over the existing database gives the same result
    run(tmp, snapdir, dbpath)
    rows2, _ = read_db(dbpath, label + " (second run)")
    if sorted(rows2, key=key) != want:
        fail("%s: running hist.py a second time on the same <db_path> changes the result" % label)
    return want


def main():
    if not os.path.isfile(os.path.join(ws, "hist.py")):
        fail("hist.py is missing")
    with tempfile.TemporaryDirectory() as tmp:
        # the snapshots shipped in the workspace must be intact (the tool must not have edited them)
        pristine = os.path.join(tmp, "pristine")
        gen.make(0, pristine)
        if os.path.isdir(os.path.join(ws, "snapshots")) and tree_hash(os.path.join(ws, "snapshots")) != tree_hash(pristine):
            fail("snapshots/ in the workspace was modified")
        for seed in (0, 1, 2, 3):
            d = os.path.join(tmp, "set%d" % seed)
            gen.make(seed, d)
            want = ref.compute(d)
            # the inputs must really exercise the rules (guards against a degenerate generator)
            assert len(want) > 40, "generator too small"
            assert sum(1 for t in want if t[6] is None) > 5
            seen = {}
            reappear = 0
            for t in sorted(want, key=lambda t: (t[0], t[5])):
                prev = seen.get(t[0])
                if prev is not None and prev[6] is not None and prev[6] != t[5]:
                    reappear += 1
                seen[t[0]] = t
            assert reappear > 0, "generator produced no reappearing customers"
            raw = "".join(open(os.path.join(d, n), encoding="utf-8-sig", newline="").read()
                          for n in os.listdir(d) if n.endswith(".csv"))
            assert "@EXAMPLE" in raw or "@CORP" in raw, "no case noise"
            check(tmp, d, "set%d" % seed, junk_db=(seed == 1))
        # no snapshots at all
        e = os.path.join(tmp, "nosnap")
        os.makedirs(e)
        open(os.path.join(e, "2024-01-01.csv"), "wb").close()
        shutil.copy(os.path.join(pristine, "README.txt"), e)
        rows, cur = read_db(_build(tmp, e), "no snapshots")
        if rows or cur:
            fail("no snapshots: expected an empty table")
    print("PASS")


def _build(tmp, d):
    dbpath = os.path.join(tmp, "nosnap.db")
    run(tmp, d, dbpath)
    return dbpath


main()
