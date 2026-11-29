"""SQLite-backed lookups for the inventory back office."""

COLUMNS = ("sku", "name", "category", "price_cents", "stock")
ORDERABLE = frozenset(COLUMNS)


def init_db(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS items (
            sku TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
            price_cents INTEGER NOT NULL, stock INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT, sku TEXT NOT NULL, qty INTEGER NOT NULL, note TEXT
        );
        CREATE TABLE IF NOT EXISTS users (
            name TEXT PRIMARY KEY, api_token TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _row(r):
    return dict(zip(COLUMNS, r))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _like_escape(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def find_items(conn, name_contains=None, category=None, max_price_cents=None,
               order_by="name", descending=False, limit=None):
    """Return matching items as dicts, ordered and capped as requested."""
    if name_contains is not None and not isinstance(name_contains, str):
        raise ValueError("name_contains must be a string")
    if category is not None and not isinstance(category, str):
        raise ValueError("category must be a string")
    if max_price_cents is not None and not _is_int(max_price_cents):
        raise ValueError("max_price_cents must be an int")
    if not isinstance(order_by, str) or order_by not in ORDERABLE:
        raise ValueError("cannot order by %r" % (order_by,))
    if limit is not None and (not _is_int(limit) or limit < 0):
        raise ValueError("limit must be a non-negative int")
    sql = "SELECT sku, name, category, price_cents, stock FROM items WHERE 1=1"
    args = []
    if name_contains is not None:
        sql += " AND name LIKE ? ESCAPE '\\'"
        args.append("%" + _like_escape(name_contains) + "%")
    if category is not None:
        sql += " AND category = ?"
        args.append(category)
    if max_price_cents is not None:
        sql += " AND price_cents <= ?"
        args.append(max_price_cents)
    sql += " ORDER BY %s %s, sku ASC" % (order_by, "DESC" if descending else "ASC")
    if limit is not None:
        sql += " LIMIT ?"
        args.append(limit)
    return [_row(r) for r in conn.execute(sql, args).fetchall()]


def get_item(conn, sku):
    r = conn.execute("SELECT sku, name, category, price_cents, stock FROM items WHERE sku = ?", (sku,)).fetchone()
    return _row(r) if r else None


def record_sale(conn, sku, qty, note=""):
    """Record a sale, reduce stock, return the new sale id."""
    if not _is_int(qty) or qty <= 0:
        raise ValueError("qty must be a positive int")
    if get_item(conn, sku) is None:
        raise KeyError(sku)
    conn.execute("UPDATE items SET stock = stock - ? WHERE sku = ?", (qty, sku))
    cur = conn.execute("INSERT INTO sales (sku, qty, note) VALUES (?, ?, ?)", (sku, qty, note))
    conn.commit()
    return cur.lastrowid


def sales_for(conn, sku):
    """Return [(qty, note), ...] for a sku, oldest first."""
    rows = conn.execute("SELECT qty, note FROM sales WHERE sku = ? ORDER BY id", (sku,)).fetchall()
    return [(q, n) for q, n in rows]
