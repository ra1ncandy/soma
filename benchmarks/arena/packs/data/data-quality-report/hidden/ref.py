import csv
import re
from datetime import date

CC = {"DE": "+49", "FR": "+33", "US": "+1", "GB": "+44", "NL": "+31", "ES": "+34"}
REF = date(2024, 6, 30)
RULES = ["R%02d" % i for i in range(1, 13)]


def compute(data, variant=""):
    flags = 0 if "lazydigits" in variant else re.ASCII
    D = r"\d" if "lazydigits" in variant else "[0-9]"

    def rx(p):
        return re.compile(p.replace("[0-9]", D), flags)
    email_re = rx(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
    phone_re = rx(r"\+[1-9][0-9]{7,14}")
    iso_re = rx(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
    iban_re = rx(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
    postal = {
        "DE": rx(r"[0-9]{5}"), "FR": rx(r"[0-9]{5}"), "US": rx(r"[0-9]{5}(-[0-9]{4})?"),
        "GB": rx(r"[A-Z]{1,2}[0-9][A-Z0-9]? [0-9][A-Z]{2}"), "NL": rx(r"[0-9]{4} ?[A-Z]{2}"), "ES": rx(r"[0-9]{5}"),
    }
    with open(data + "/customers.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        cols = list(rows[0].keys()) if rows else []
    with open(data + "/accounts.csv", newline="", encoding="utf-8") as f:
        accounts = {r["account_id"]: r["status"] for r in csv.DictReader(f)}

    def pdate(s):
        if not iso_re.fullmatch(s):
            return None
        try:
            return date(int(s[:4]), int(s[5:7]), int(s[8:]))
        except ValueError:
            return None
    ids = [r["customer_id"] for r in rows]
    idset = set(ids)
    idcount = {}
    for i in ids:
        idcount[i] = idcount.get(i, 0) + 1
    emails = {}
    for n, r in enumerate(rows, 1):
        if r["email"]:
            emails.setdefault(r["email"].lower(), []).append(n)
    viol = {k: [] for k in RULES}
    for n, r in enumerate(rows, 1):
        v = set()
        if not email_re.fullmatch(r["email"]):
            v.add("R01")
        grp = emails.get(r["email"].lower(), []) if r["email"] else []
        if len(grp) > 1 and not ("dupfirst" in variant and n == grp[0]):
            v.add("R02")
        country = r["country"]
        ph = re.sub(r"[ \-.()]", "", r["phone"])
        if not phone_re.fullmatch(ph) or (country in CC and not ph.startswith(CC[country])):
            v.add("R03")
        if country not in CC:
            v.add("R04")
        else:
            if not postal[country].fullmatch(r["postal_code"]) or (country == "ES" and not 1 <= int(r["postal_code"][:2]) <= 52):
                v.add("R05")
        b = pdate(r["birth_date"])
        if b is None:
            v.add("R06")
        else:
            if "age" in variant:
                age = REF.year - b.year
            else:
                age = REF.year - b.year - ((REF.month, REF.day) < (b.month, b.day))
            if not 18 <= age <= 110:
                v.add("R06")
        t = r["iban"].replace(" ", "")
        if t:
            ok = bool(iban_re.fullmatch(t)) and t[:2] == country
            if ok and "nochecksum" not in variant:
                num = "".join(str(int(ch, 36)) for ch in t[4:] + t[:4])
                ok = int(num) % 97 == 1
            if not ok:
                v.add("R07")
        if r["account_id"] not in accounts:
            v.add("R08")
        elif accounts[r["account_id"]] != "active":
            v.add("R09")
        s = pdate(r["signup_date"])
        if s is None or not date(2015, 1, 1) <= s <= REF or (b is not None and (s.year, s.month, s.day) < (b.year + 16, b.month, b.day)):
            v.add("R10")
        if r["referrer_id"] and (r["referrer_id"] not in idset or r["referrer_id"] == r["customer_id"]):
            v.add("R11")
        if idcount[r["customer_id"]] > 1:
            v.add("R12")
        for k in v:
            viol[k].append(n)
    bad = {n for k in viol for n in viol[k]}
    clean = [r for n, r in enumerate(rows, 1) if n not in bad]
    report = {"rows": len(rows), "clean_rows": len(clean), "rules": {k: {"count": len(viol[k]), "rows": viol[k]} for k in RULES}}
    return report, cols, clean
