import csv
import io
import json
import sys
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")
STATUSES = {"active", "suspended", "closed", "legacy"}


def parse_date(s):
    s = s.strip()
    try:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
        if m:
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
        if m:
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        m = re.fullmatch(r"([A-Za-z]{3}) (\d{1,2}), (\d{4})", s)
        if m and m[1].lower() in MONTHS:
            return date(int(m[3]), MONTHS[m[1].lower()], int(m[2])).isoformat()
    except ValueError:
        return None
    return None


def parse_balance(s):
    s = s.strip()
    if s == "":
        return 0
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    if s.startswith("-"):
        if neg:
            return None
        neg = True
        s = s[1:].strip()
    s = s.replace("$", "").replace(",", "").strip()
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    cents = int((Decimal(s) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -cents if neg else cents


def parse_name(s):
    s = " ".join(s.split())
    if not s:
        return None
    if "," in s:
        last, first = s.split(",", 1)
        return first.strip(), last.strip()
    toks = s.split(" ")
    if len(toks) == 1:
        return toks[0], ""
    return " ".join(toks[:-1]), toks[-1]


def parse_phone(s):
    digits = re.sub(r"\D", "", s)
    if s.strip().startswith("+"):
        return "+" + digits if 8 <= len(digits) <= 15 else None
    if len(digits) == 10:
        return "+1" + digits
    if len(digits) == 11 and digits[0] == "1":
        return "+" + digits
    return None


def migrate(text):
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    valid = []  # (index, id, record)
    rejects = []  # (index, cust_id, reason)
    for idx, row in enumerate(rows):
        raw_id = row["cust_id"].strip()
        if not re.fullmatch(r"[0-9]+", raw_id):
            rejects.append((idx, raw_id, "bad_id"))
            continue
        email = row["email"].strip().lower()
        if not EMAIL.match(email):
            rejects.append((idx, raw_id, "bad_email"))
            continue
        signup = parse_date(row["signup"])
        if signup is None:
            rejects.append((idx, raw_id, "bad_date"))
            continue
        status = row["status"].strip().lower()
        if status not in STATUSES:
            rejects.append((idx, raw_id, "bad_status"))
            continue
        cents = parse_balance(row["balance"])
        if cents is None:
            rejects.append((idx, raw_id, "bad_balance"))
            continue
        name = parse_name(row["full_name"])
        if name is None:
            rejects.append((idx, raw_id, "bad_name"))
            continue
        rec = {"id": int(raw_id), "first_name": name[0], "last_name": name[1], "email": email, "phone": parse_phone(row["phone"]),
               "signup": signup, "balance_cents": cents, "status": status, "notes": row["notes"]}
        valid.append((idx, raw_id, rec))
    last_by_id = {}
    for idx, raw_id, rec in valid:
        last_by_id[rec["id"]] = idx
    survivors = []
    for idx, raw_id, rec in valid:
        if last_by_id[rec["id"]] != idx:
            rejects.append((idx, raw_id, "superseded"))
        else:
            survivors.append((idx, raw_id, rec))
    lowest = {}
    for idx, raw_id, rec in survivors:
        if rec["email"] not in lowest or rec["id"] < lowest[rec["email"]]:
            lowest[rec["email"]] = rec["id"]
    out = []
    for idx, raw_id, rec in survivors:
        if lowest[rec["email"]] != rec["id"]:
            rejects.append((idx, raw_id, "duplicate_email"))
        else:
            out.append(rec)
    out = [r for r in out if r["status"] != "legacy"]
    out.sort(key=lambda r: r["id"])
    rejects.sort(key=lambda r: r[0])
    return out, [(r[1], r[2]) for r in rejects]


def main(argv):
    import os
    if len(argv) != 3:
        sys.exit("usage: migrate.py INPUT.csv OUTDIR")
    with open(argv[1], newline="", encoding="utf-8") as f:
        text = f.read()
    out, rejects = migrate(text)
    os.makedirs(argv[2], exist_ok=True)
    with open(os.path.join(argv[2], "customers.jsonl"), "w", encoding="utf-8", newline="") as f:
        for rec in out:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with open(os.path.join(argv[2], "rejects.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["cust_id", "reason"])
        for r in rejects:
            w.writerow(r)


if __name__ == "__main__":
    main(sys.argv)
