import csv
import io
import random

HEAD = ["order_id", "customer_email", "order_date", "amount", "currency", "status", "items", "country", "notes"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def money(rng, country, cents):
    eu = country in ("DE", "FR", "ES", "IT", "NL", "AT", "BE")
    neg = cents < 0
    whole, frac = divmod(abs(cents), 100)
    ws = "{:,}".format(whole)
    if eu:
        ws = ws.replace(",", ".")
        s = "%s,%02d" % (ws, frac)
    else:
        s = "%s.%02d" % (ws, frac)
    if frac == 0 and whole >= 1000 and rng.random() < 0.6:
        s = ws  # thousands separator only: "1.234" (DE) or "1,234" (US)
    elif rng.random() < 0.3:
        s = s.replace("." if eu else ",", "") if whole >= 1000 and rng.random() < 0.5 else s
    r = rng.random()
    if r < 0.1:
        s = ("€ " if eu else "$") + s
    if r > 0.93:  # three decimals: a rounding tie or near tie
        s = s + str(rng.choice([5, 5, 4, 9]))
    if neg:
        s = "(%s)" % s if rng.random() < 0.5 else "-" + s
    return s


def gen(seed, n, bom=True):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        country = rng.choice(["DE", "FR", "US", "GB", "NL", "US", "CA", " de", "ES", "us "])
        oid = " ord-%04d " % rng.randint(1, max(10, n * 9 // 10)) if rng.random() < 0.2 else "ORD-%04d" % rng.randint(1, max(10, n * 9 // 10))
        email = rng.choice(["a.b@Example.com", " Zed@mail.org ", "carl@sub.example.co.uk", "UP@CASE.IO", "ok@ok.ok", "m@n.org", "Q@R.CO", " pad@x.io"] if rng.random() < 0.95 else ["bad@@mail", "no-domain@x", "x y@z.com"])
        y, mo, d = rng.randint(2022, 2024), rng.randint(1, 12), rng.randint(1, 28 if rng.random() < 0.9 else 31)
        k = rng.random()
        if k < 0.4:
            date = "%04d-%02d-%02d" % (y, mo, d)
        elif k < 0.7:
            date = "%d.%d.%04d" % (d, mo, y) if rng.random() < 0.5 else "%02d.%02d.%04d" % (d, mo, y)
        elif k < 0.95:
            date = "%d %s %04d" % (d, rng.choice(MON + [m.upper() for m in MON[:3]] + (["Foo"] if rng.random() < 0.2 else [])), y)
        else:
            date = "29.02.2023" if rng.random() < 0.5 else "31 Apr 2024"
        cents = rng.choice([1999, 5, 123456, 99, 100000, 12345678, 0, 250, 7, 500000, 123400, 4200])
        if rng.random() < 0.1:
            cents = -cents
        amount = money(rng, country.strip().upper(), cents)
        if rng.random() < 0.02:
            amount = "12..5"
        cur = rng.choice(["EUR", "usd", "GBP", " eur ", "USD"] if rng.random() < 0.97 else ["XYZ"])
        status = rng.choice(["paid", "Complete", "COMPLETED", " refunded", "pending", "cancelled", "paid"] if rng.random() < 0.96 else ["shipped"])
        items = ";".join("SKU-%d:%d" % (rng.randint(1, 50), rng.choice([1, 1, 2, 3, 12, 10, 4, 1, 2] if rng.random() < 0.985 else [0])) for _ in range(rng.randint(1, 4)))
        if rng.random() < 0.02:
            items = ""
        if rng.random() < 0.05:
            items += ";"
        notes = rng.choice(["", "gift, wrap", "line1\nline2", 'said "hi"', "multi\nline, with comma", "plain"])
        rows.append([oid, email, date, amount, cur, status, items, country, notes])
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n" if seed % 2 else "\n")
    w.writerow(HEAD)
    w.writerows(rows)
    return ("﻿" if bom else "") + buf.getvalue()
