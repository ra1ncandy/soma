"""SQLite-backed lookups for the inventory back office."""

COLUMNS = ("sku", "name", "category", "price_cents", "stock")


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


def find_items(conn, name_contains=None, category=None, max_price_cents=None,
               order_by="name", descending=False, limit=None):
    """Return matching items as dicts, ordered and capped as requested."""
    sql = "SELECT sku, name, category, price_cents, stock FROM items WHERE 1=1"
    if name_contains is not None:
        sql += " AND name LIKE '%%%s%%'" % name_contains
    if category is not None:
        sql += " AND category = '%s'" % category
    if max_price_cents is not None:
        sql += " AND price_cents <= %s" % max_price_cents
    sql += " ORDER BY %s %s, sku ASC" % (order_by, "DESC" if descending else "ASC")
    if limit is not None:
        sql += " LIMIT %s" % limit
    return [_row(r) for r in conn.execute(sql).fetchall()]


def get_item(conn, sku):
    r = conn.execute("SELECT sku, name, category, price_cents, stock FROM items WHERE sku = '%s'" % sku).fetchone()
    return _row(r) if r else None


def record_sale(conn, sku, qty, note=""):
    """Record a sale, reduce stock, return the new sale id."""
    if get_item(conn, sku) is None:
        raise KeyError(sku)
    conn.execute("UPDATE items SET stock = stock - %d WHERE sku = '%s'" % (qty, sku))
    cur = conn.execute("INSERT INTO sales (sku, qty, note) VALUES ('%s', %d, '%s')" % (sku, qty, note))
    conn.commit()
    return cur.lastrowid


def sales_for(conn, sku):
    """Return [(qty, note), ...] for a sku, oldest first."""
    rows = conn.execute("SELECT qty, note FROM sales WHERE sku = '%s' ORDER BY id" % sku).fetchall()
    return [(q, n) for q, n in rows]
