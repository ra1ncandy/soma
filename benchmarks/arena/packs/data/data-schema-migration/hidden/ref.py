import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def expected(v1path):
    """Returns (tables dict) or raises ValueError when the v1 data is invalid."""
    db = sqlite3.connect(v1path)
    users = db.execute("select id, email, name, created, deleted from users order by id").fetchall()
    ids = {u[0] for u in users}
    orders = db.execute("select id, user_id, total, placed_at, note from orders order by id").fetchall()
    for o in orders:
        if o[1] not in ids:
            raise ValueError("orphan order %d" % o[0])
    survivor = {}
    groups = {}
    for u in users:
        if u[4] == 0:
            groups.setdefault(u[1].strip().lower(), []).append(u)
    out_users, arch = [], []
    for em, g in groups.items():
        s = min(g, key=lambda u: u[0])
        for u in g:
            survivor[u[0]] = s[0]
        out_users.append((s[0], em, s[2].strip(), iso(min(u[3] for u in g))))
    for u in users:
        if u[4] == 1:
            arch.append((u[0], u[1].strip().lower(), u[2].strip(), iso(u[3])))
    deleted = {u[0] for u in users if u[4] == 1}
    o_new, o_arch = [], []
    for (oid, uid, total, placed, note) in orders:
        cents = int((Decimal("%.6f" % total) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if uid in deleted:
            o_arch.append((oid, uid, cents, iso(placed), note))
        else:
            o_new.append((oid, survivor[uid], cents, iso(placed), note))
    products = db.execute("select id, name, tags from products order by id").fetchall()
    tag_ids = {}
    pt = []
    for pid, name, tags in products:
        seen = set()
        for t in (tags or "").split(","):
            t = t.strip().lower()
            if not t or t in seen:
                continue
            seen.add(t)
            if t not in tag_ids:
                tag_ids[t] = len(tag_ids) + 1
            pt.append((pid, tag_ids[t]))
    return {
        "users": sorted(out_users),
        "users_archive": sorted(arch),
        "orders": o_new,
        "orders_archive": o_arch,
        "products": [(p[0], p[1]) for p in products],
        "tags": sorted((i, t) for t, i in tag_ids.items()),
        "product_tags": sorted(pt),
    }
