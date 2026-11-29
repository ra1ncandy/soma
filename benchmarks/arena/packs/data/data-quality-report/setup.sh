#!/bin/sh
set -e
mkdir -p data out
python3 - <<'PY'
import csv, random, string
from datetime import date, timedelta
random.seed(8086)
N = 420
CC = {"DE": "+49", "FR": "+33", "US": "+1", "GB": "+44", "NL": "+31", "ES": "+34"}
def iban(cc):
    if cc == "DE":
        b = "".join(random.choice(string.digits) for _ in range(18))
    elif cc == "FR":
        b = "".join(random.choice(string.digits) for _ in range(23))
    elif cc == "GB":
        b = "".join(random.choice(string.ascii_uppercase) for _ in range(4)) + "".join(random.choice(string.digits) for _ in range(14))
    elif cc == "NL":
        b = "".join(random.choice(string.ascii_uppercase) for _ in range(4)) + "".join(random.choice(string.digits) for _ in range(10))
    else:
        b = "".join(random.choice(string.digits) for _ in range(20))
    num = "".join(str(int(ch, 36)) for ch in b + cc + "00")
    chk = 98 - int(num) % 97
    return "%s%02d%s" % (cc, chk, b)
def postal(cc):
    if cc in ("DE", "FR"):
        return "%05d" % random.randint(1000, 99999)
    if cc == "US":
        return "%05d" % random.randint(501, 99950) + ("-%04d" % random.randint(0, 9999) if random.random() < 0.4 else "")
    if cc == "GB":
        return random.choice(["SW1A", "M1", "EC1Y", "B33", "W1A"]) + " %d%s%s" % (random.randint(0, 9), random.choice("ABDEFGHJLNPQRSTUWXYZ"), random.choice("ABDEFGHJLNPQRSTUWXYZ"))
    if cc == "NL":
        return "%04d%s%s%s" % (random.randint(1000, 9999), random.choice(["", " "]), random.choice("ABCDEFGH"), random.choice("XYZ"))
    return "%02d%03d" % (random.randint(1, 52), random.randint(0, 999))
def phone(cc):
    digits = "".join(random.choice(string.digits) for _ in range(random.randint(8, 10)))
    digits = digits.lstrip("0") or "5"
    base = CC[cc] + digits
    k = random.random()
    if k < 0.3:
        return base[:3] + " " + base[3:6] + "-" + base[6:]
    if k < 0.4:
        return "(" + base[:3] + ") " + base[3:]
    return base
accounts = []
for i in range(1, 380):
    accounts.append(["A%05d" % i, "active" if random.random() < 0.9 else "closed"])
rows = []
for i in range(N):
    cc = random.choice(list(CC))
    bd = date(1940, 1, 1) + timedelta(days=random.randint(0, 365 * 66))
    sd = date(2015, 1, 1) + timedelta(days=random.randint(0, 3400))
    if sd < date(bd.year + 16, bd.month, min(bd.day, 28)):
        sd = date(bd.year + 17, 1, 1)
        if sd > date(2024, 6, 30):
            sd = date(2024, 6, 30)
    em = "%s%d@%s" % (random.choice(["ann", "bob", "Cy", "dee", "e.f", "g_h", "ivy+x"]), i, random.choice(["mail.com", "Example.ORG", "x.co.uk"]))
    row = {
        "customer_id": "C%04d" % (i + 1), "email": em, "phone": phone(cc), "country": cc, "postal_code": postal(cc),
        "birth_date": bd.isoformat(), "iban": "" if cc == "US" or random.random() < 0.1 else iban(cc),
        "account_id": random.choice(accounts)[0], "signup_date": sd.isoformat(), "referrer_id": "",
    }
    if row["iban"] and random.random() < 0.4:
        t = row["iban"]
        row["iban"] = " ".join(t[j:j + 4] for j in range(0, len(t), 4))
    rows.append(row)
for r in rows:
    if random.random() < 0.15:
        r["referrer_id"] = "C%04d" % random.randint(1, N)
# fault injection
def pick(frac):
    return [r for r in rows if random.random() < frac]
for r in pick(0.04):
    r["email"] = random.choice([r["email"].replace("@", ""), r["email"] + " ", " " + r["email"], r["email"].replace(".", "..", 1) + "x@", "nämé@mail.com", r["email"].split("@")[0] + "@nodot"])
for r in pick(0.05):  # case-insensitive duplicates
    o = random.choice(rows)
    r["email"] = random.choice([o["email"].upper(), o["email"].lower(), o["email"]])
for r in pick(0.04):
    r["phone"] = random.choice(["+0123456789", "004912345678", "+49 12", r["phone"] + "1234567", "+4" + r["phone"][2:], "12345", "+1555ABCD123"])
for r in pick(0.05):  # prefix of another country
    o = random.choice(list(CC))
    if o != r["country"]:
        r["phone"] = CC[o] + "".join(random.choice(string.digits[1:]) for _ in range(9))
for r in pick(0.03):
    r["country"] = random.choice(["de", "XX", "DEU", "", "Fr "])
for r in pick(0.05):
    r["postal_code"] = random.choice(["1234", "ABCDE", "12345-67", "sw1a 1aa", "00123", "53000", "123 45", "١٢٣٤٥", "1234AB1"])
for r in pick(0.04):
    r["birth_date"] = random.choice(["2010-05-05", "1900-01-01", "2006-07-01", "2006-06-30", "1914-06-30", "1913-06-30", "1913-07-01", "2000-02-30", "05/05/1990", "1990-13-01", "", "2024-07-01"])
for r in pick(0.05):
    t = r["iban"].replace(" ", "")
    if not t:
        continue
    k = random.random()
    if k < 0.4:
        j = random.randint(4, len(t) - 1)
        r["iban"] = t[:j] + str((int(t[j]) + 1) % 10 if t[j].isdigit() else 0) + t[j + 1:]
    elif k < 0.7:
        r["iban"] = t.lower()
    else:
        o = random.choice([c for c in CC if c != r["country"] and c != "US"])
        r["iban"] = iban(o)
for r in pick(0.05):
    r["account_id"] = random.choice(["A99999", "a00001", " A00002", ""])
for r in pick(0.04):
    r["signup_date"] = random.choice(["2014-12-31", "2024-07-01", "2030-01-01", "2020-02-30", "yesterday", r["birth_date"] if r["birth_date"][:2] in ("19", "20") else "2016-01-01"])
for r in pick(0.05):
    r["referrer_id"] = random.choice([r["customer_id"], "C9999", "c0001", " C0002"])
for r in pick(0.02):  # duplicate customer ids
    r["customer_id"] = random.choice(rows)["customer_id"]
# boundary-age rows (exact 18th birthday on the reference date is fine; a day later is not)
rows[0]["birth_date"] = "2006-06-30"; rows[0]["signup_date"] = "2022-01-01"
rows[1]["birth_date"] = "2006-07-01"
rows[2]["birth_date"] = "1914-06-30"; rows[2]["signup_date"] = "2016-01-01"
rows[3]["birth_date"] = "1913-06-30"
random.shuffle(accounts)
cols = ["customer_id", "email", "phone", "country", "postal_code", "birth_date", "iban", "account_id", "signup_date", "referrer_id"]
with open("data/customers.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow([r[c] for c in cols])
with open("data/accounts.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["account_id", "status"])
    w.writerows(accounts)
PY
