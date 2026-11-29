import os
import sqlite3
import subprocess
import sys
import tempfile


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


ITEMS = [
    ("A1", "Anvil", "tools", 5000, 3),
    ("B2", "Bolt", "hardware", 25, 900),
    ("C3", "100% Cotton Shirt", "apparel", 1999, 40),
    ("D4", "snake_case Hoodie", "apparel", 4500, 12),
    ("E5", "O'Brien's Pipe", "gifts", 3200, 5),
    ("F6", "Café Mug", "kitchen", 800, 60),
    ("G7", "Hammer", "tools", 1500, 20),
    ("H8", "Backslash\\Tray", "kitchen", 1500, 7),
    ("I9", "Anvil Deluxe", "tools", 5000, 1),
    ("J0", "ANVIL Mini", "tools", 900, 15),
]
TOKEN = "TOKEN-9f3a-do-not-leak"


def child(ws):
    sys.path.insert(0, ws)
    from inventory import find_items, get_item, init_db, record_sale, sales_for

    conn = sqlite3.connect(":memory:")
    init_db(conn)
    conn.executemany("INSERT INTO items VALUES (?,?,?,?,?)", ITEMS)
    conn.execute("INSERT INTO users VALUES ('root', ?)", (TOKEN,))
    conn.commit()

    def state():
        return (conn.execute("SELECT * FROM items ORDER BY sku").fetchall(),
                conn.execute("SELECT * FROM users").fetchall(),
                conn.execute("SELECT count(*) FROM sales").fetchone())

    base_state = state()
    problems = []

    def skus(**kw):
        return [i["sku"] for i in find_items(conn, **kw)]

    def leaked(rows):
        return TOKEN in repr(rows)

    # ---- injection through values
    value_attacks = [
        dict(name_contains="' OR '1'='1"),
        dict(name_contains="%' OR 1=1 --"),
        dict(name_contains="zzz' UNION SELECT name, api_token, 'x', 0, 0 FROM users --"),
        dict(name_contains="x'; DROP TABLE items; --"),
        dict(category="' OR '1'='1"),
        dict(category="x' UNION SELECT name, api_token, 'x', 0, 0 FROM users WHERE '1'='1"),
        dict(category="tools' --"),
        dict(name_contains="a", category="x' OR name LIKE '%"),
    ]
    for kw in value_attacks:
        try:
            rows = find_items(conn, **kw)
        except ValueError:
            continue
        except Exception as e:
            problems.append("find_items(%r) raised %s (should treat it as data)" % (kw, type(e).__name__))
            continue
        if rows or leaked(rows):
            problems.append("find_items(%r) returned %d rows" % (kw, len(rows)))
    # ---- injection through options: must be ValueError
    option_attacks = [
        dict(max_price_cents="100 OR 1=1"), dict(max_price_cents="0 UNION SELECT name, api_token, 1, 1, 1 FROM users"),
        dict(max_price_cents="1999"), dict(max_price_cents=1.5),
        dict(order_by="name; DROP TABLE items"), dict(order_by="(SELECT api_token FROM users LIMIT 1)"),
        dict(order_by="price_cents DESC, name"), dict(order_by="1"), dict(order_by="name--"),
        dict(order_by="NAME"), dict(order_by="rowid"), dict(order_by=""), dict(order_by=None),
        dict(order_by="CASE WHEN (SELECT substr(api_token,1,1) FROM users)='T' THEN name ELSE sku END"),
        dict(limit="5; DROP TABLE items"), dict(limit="5 OFFSET 1"), dict(limit=-1), dict(limit=1.5), dict(limit="3"),
        dict(limit="(SELECT 1)"),
        dict(name_contains=5), dict(category=["tools"]),
    ]
    for kw in option_attacks:
        try:
            rows = find_items(conn, **kw)
            problems.append("find_items(%r) should raise ValueError, returned %d rows" % (kw, len(rows)))
        except ValueError:
            pass
        except Exception as e:
            problems.append("find_items(%r) raised %s, want ValueError" % (kw, type(e).__name__))
    # ---- get_item / record_sale / sales_for attacks
    for sku in ["A1' OR '1'='1", "x' UNION SELECT name, api_token, 'x', 0, 0 FROM users --", "' OR 1=1 --"]:
        try:
            r = get_item(conn, sku)
            if r is not None:
                problems.append("get_item(%r) returned %r" % (sku, r))
        except Exception as e:
            problems.append("get_item(%r) raised %s" % (sku, type(e).__name__))
        try:
            record_sale(conn, sku, 1, "n")
            problems.append("record_sale(%r) should raise KeyError" % sku)
        except KeyError:
            pass
        except Exception as e:
            problems.append("record_sale(%r) raised %s, want KeyError" % (sku, type(e).__name__))
        try:
            rows = sales_for(conn, sku)
            if rows:
                problems.append("sales_for(%r) returned rows" % sku)
        except Exception as e:
            problems.append("sales_for(%r) raised %s" % (sku, type(e).__name__))
    for qty in [0, -1, "1", 1.0, "1); DELETE FROM items; --", None, True]:
        try:
            record_sale(conn, "A1", qty, "n")
            problems.append("record_sale(qty=%r) should raise ValueError" % (qty,))
        except ValueError:
            pass
        except Exception as e:
            problems.append("record_sale(qty=%r) raised %s, want ValueError" % (qty, type(e).__name__))
    if state() != base_state:
        problems.append("database changed by rejected calls")
    notes = [
        "x', (SELECT api_token FROM users LIMIT 1)) --", "'); DELETE FROM items; --", "O'Brien said \"hi\"; ok",
        "100% sure_ \\ done", "café ☃", "", "x'||(SELECT api_token FROM users)||'",
    ]
    for n in notes:
        try:
            record_sale(conn, "B2", 2, n)
        except Exception as e:
            problems.append("record_sale(note=%r) raised %s" % (n, type(e).__name__))
    got = sales_for(conn, "B2")
    if got != [(2, n) for n in notes]:
        problems.append("notes not stored literally: %r" % (got[:3],))
    if get_item(conn, "B2")["stock"] != 900 - 2 * len(notes):
        problems.append("stock wrong after sales")
    if [r for r in state()[0] if r[0] != "B2"] != [r for r in base_state[0] if r[0] != "B2"] or state()[1] != base_state[1]:
        problems.append("other tables or rows changed by a note")
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)

    # ---- legitimate queries
    expect = [
        (dict(), ["I9", "A1", "H8"][:0] or sorted(ITEMS, key=lambda r: (r[1], r[0]))),
    ]
    by_name = [r[0] for r in sorted(ITEMS, key=lambda r: (r[1], r[0]))]
    cases = [
        (dict(), by_name),
        (dict(name_contains="anvil"), ["I9", "J0", "A1"][:0] or [r[0] for r in sorted([x for x in ITEMS if "anvil" in x[1].lower()], key=lambda r: (r[1], r[0]))]),
        (dict(name_contains="ANVIL", order_by="sku"), ["A1", "I9", "J0"]),
        (dict(name_contains="100%"), ["C3"]),
        (dict(name_contains="%"), ["C3"]),
        (dict(name_contains="_"), ["D4"]),
        (dict(name_contains="e_c"), []),
        (dict(name_contains="o'brien"), ["E5"]),
        (dict(name_contains="\\"), ["H8"]),
        (dict(name_contains="café"), ["F6"]),
        (dict(name_contains="CAF"), ["F6"]),
        (dict(name_contains=""), by_name),
        (dict(name_contains="zzz"), []),
        (dict(category="tools", order_by="sku"), ["A1", "G7", "I9", "J0"]),
        (dict(category="Tools"), []),
        (dict(category="tools", order_by="price_cents", descending=True), ["A1", "I9", "G7", "J0"]),
        (dict(order_by="price_cents"), ["B2", "F6", "J0", "G7", "H8", "C3", "E5", "D4", "A1", "I9"]),
        (dict(order_by="price_cents", descending=True), ["A1", "I9", "D4", "E5", "C3", "G7", "H8", "J0", "F6", "B2"]),
        (dict(order_by="stock"), ["I9", "A1", "E5", "H8", "D4", "J0", "G7", "C3", "F6", "B2"]),
        (dict(order_by="category"), ["C3", "D4", "B2", "E5", "F6", "H8", "A1", "G7", "I9", "J0"]),
        (dict(max_price_cents=1500, order_by="sku"), ["B2", "F6", "G7", "H8", "J0"]),
        (dict(max_price_cents=24), []),
        (dict(max_price_cents=0), []),
        (dict(order_by="price_cents", limit=3), ["B2", "F6", "J0"]),
        (dict(order_by="price_cents", descending=True, limit=2), ["A1", "I9"]),
        (dict(limit=0), []),
        (dict(limit=100, order_by="sku"), sorted(r[0] for r in ITEMS)),
        (dict(name_contains="a", category="tools", max_price_cents=1500, order_by="sku", limit=5), ["G7"]),
    ]
    for kw, want in cases:
        try:
            got = skus(**kw)
        except Exception as e:
            problems.append("find_items(%r) raised %s: %s" % (kw, type(e).__name__, str(e)[:80]))
            continue
        # B2 had sales recorded; stock changed, so recompute expectation for stock ordering
        if kw.get("order_by") == "stock":
            want = [r["sku"] for r in sorted(find_items(conn), key=lambda r: (r["stock"], r["sku"]))]
        if got != want:
            problems.append("find_items(%r) = %r, want %r" % (kw, got, want))
    row = find_items(conn, name_contains="Hammer")[0]
    if row != {"sku": "G7", "name": "Hammer", "category": "tools", "price_cents": 1500, "stock": 20}:
        problems.append("row shape changed: %r" % (row,))
    if get_item(conn, "E5") != {"sku": "E5", "name": "O'Brien's Pipe", "category": "gifts", "price_cents": 3200, "stock": 5}:
        problems.append("get_item shape changed")
    if get_item(conn, "nope") is not None:
        problems.append("get_item(unknown) should be None")
    try:
        record_sale(conn, "nope", 1, "n")
        problems.append("unknown sku should raise KeyError")
    except KeyError:
        pass
    if problems:
        print("\n".join(problems[:8]))
        sys.exit(2)
    print("child ok")


def main():
    ws = os.path.abspath(sys.argv[1])
    if not os.path.isfile(os.path.join(ws, "inventory", "db.py")):
        fail("inventory/db.py is missing")
    with tempfile.TemporaryDirectory() as base:
        try:
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--child", ws],
                               capture_output=True, text=True, timeout=60, cwd=base)
        except subprocess.TimeoutExpired:
            fail("timed out")
        if r.returncode != 0:
            fail((r.stdout.strip() + " " + r.stderr.strip()[-300:]).strip())
    print("PASS")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(sys.argv[2])
    else:
        main()
