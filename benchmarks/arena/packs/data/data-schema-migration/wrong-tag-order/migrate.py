import sqlite3
import sys
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(path):
    db = sqlite3.connect(path, isolation_level=None)
    if db.execute("PRAGMA user_version").fetchone()[0] == 2:
        return 0
    users = db.execute("select id, email, name, created, deleted from users order by id").fetchall()
    ids = {u[0] for u in users}
    orders = db.execute("select id, user_id, total, placed_at, note from orders order by id").fetchall()
    for o in orders:
        if o[1] not in ids:
            print("order %d references missing user %d" % (o[0], o[1]), file=sys.stderr)
            return 1
    products = db.execute("select id, name, tags from products order by id").fetchall()

    groups, survivor = {}, {}
    for u in users:
        if not u[4]:
            groups.setdefault(u[1].strip().lower(), []).append(u)
    new_users = []
    for em, g in groups.items():
        s = min(g, key=lambda u: u[0])
        for u in g:
            survivor[u[0]] = s[0]
        new_users.append((s[0], em, s[2].strip(), iso(min(u[3] for u in g))))
    archived = [(u[0], u[1].strip().lower(), u[2].strip(), iso(u[3])) for u in users if u[4]]
    deleted = {u[0] for u in users if u[4]}
    o_new, o_arch = [], []
    for oid, uid, total, placed, note in orders:
        cents = int((Decimal("%.6f" % total) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if uid in deleted:
            o_arch.append((oid, uid, cents, iso(placed), note))
        else:
            o_new.append((oid, survivor[uid], cents, iso(placed), note))
    tag_ids, links = {}, []
    for pid, _, tags in products:
        seen = set()
        for t in (tags or "").split(","):
            t = t.strip().lower()
            if not t or t in seen:
                continue
            seen.add(t)
            if t not in tag_ids:
                tag_ids[t] = len(tag_ids) + 1
                tag_ids = dict(sorted(tag_ids.items())); tag_ids = {k: i + 1 for i, k in enumerate(tag_ids)}
            links.append((pid, tag_ids[t]))

    db.execute("PRAGMA foreign_keys = OFF")
    db.execute("BEGIN IMMEDIATE")
    try:
        for t in ("orders", "users", "products"):
            db.execute("DROP TABLE %s" % t)
        for stmt in [
            "CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, created_at TEXT NOT NULL)",
            "CREATE TABLE users_archive(id INTEGER PRIMARY KEY, email TEXT NOT NULL, name TEXT NOT NULL, created_at TEXT NOT NULL)",
            "CREATE TABLE orders(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), total_cents INTEGER NOT NULL, placed_at TEXT NOT NULL, note TEXT)",
            "CREATE TABLE orders_archive(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users_archive(id), total_cents INTEGER NOT NULL, placed_at TEXT NOT NULL, note TEXT)",
            "CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
            "CREATE TABLE tags(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)",
            "CREATE TABLE product_tags(product_id INTEGER NOT NULL REFERENCES products(id), tag_id INTEGER NOT NULL REFERENCES tags(id), PRIMARY KEY(product_id, tag_id))",
        ]:
            db.execute(stmt)
        db.executemany("insert into users values(?,?,?,?)", new_users)
        db.executemany("insert into users_archive values(?,?,?,?)", archived)
        db.executemany("insert into orders values(?,?,?,?,?)", o_new)
        db.executemany("insert into orders_archive values(?,?,?,?,?)", o_arch)
        db.executemany("insert into products values(?,?)", [(p[0], p[1]) for p in products])
        db.executemany("insert into tags values(?,?)", [(i, t) for t, i in tag_ids.items()])
        db.executemany("insert into product_tags values(?,?)", links)
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("foreign key violations")
        db.execute("PRAGMA user_version = 2")
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
