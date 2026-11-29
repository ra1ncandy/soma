#!/bin/sh
set -e
python3 - <<'PY'
import random, sqlite3, os
random.seed(4242)
if os.path.exists("app.sqlite"):
    os.remove("app.sqlite")
db = sqlite3.connect("app.sqlite")
db.executescript("""
CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT NOT NULL, name TEXT NOT NULL, created INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE orders(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, total REAL NOT NULL, placed_at INTEGER NOT NULL, note TEXT);
CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT NOT NULL, tags TEXT);
""")
names = ["Ada Lovelace", "Alan Turing", "Grace Hopper", "Edsger Dijkstra", "Barbara Liskov", "Donald Knuth", "Ken Thompson", "Margaret Hamilton"]
domains = ["example.com", "Example.COM", "mail.test"]
uid = 0
base_emails = []
for i in range(70):
    base_emails.append("user%d@%s" % (i, random.choice(domains[:1] + domains[2:])))
for i in range(120):
    if i < 40 or random.random() < 0.3:
        em = random.choice(base_emails)
    else:
        em = "solo%d@example.com" % i
    k = random.random()
    if k < 0.3:
        em = em.upper()
    elif k < 0.5:
        em = "  " + em.capitalize() + " "
    uid += 1
    db.execute("insert into users values(?,?,?,?,?)", (uid, em, "  " + random.choice(names) + (" " + str(i) if i % 4 else "") + " ", 1500000000 + random.randint(0, 90000000), 1 if random.random() < 0.15 else 0))
for i in range(700):
    cents3 = random.choice([1995, 19985, 5, 2500, 12345, 999995, -1005, 100, 7777, 33335])  # thousandths of a euro
    total = random.randint(1, 4000) * 10 / 1000 if i % 3 else cents3 / 1000
    if i % 11 == 0:
        total = -total
    db.execute("insert into orders values(?,?,?,?,?)", (i + 1, random.randint(1, uid), total, 1600000000 + random.randint(0, 80000000), random.choice([None, "gift", "rush, call first", ""])))
tagpool = ["Sale", "new", " Red", "blue ", "RED", "eco", "", "gift", "Gift", "limited edition", "b2b"]
for i in range(60):
    ts = ",".join(random.choice(tagpool) for _ in range(random.randint(0, 5)))
    db.execute("insert into products values(?,?,?)", (i + 1, "Product %d" % (i + 1), ts if i % 13 else None))
db.execute("PRAGMA user_version = 1")
db.commit()
db.close()
PY
