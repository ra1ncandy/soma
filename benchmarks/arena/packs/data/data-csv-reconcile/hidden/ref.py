import csv
import re
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

BER = ZoneInfo("Europe/Berlin")


def norm(ref):
    return re.sub(r"[^A-Za-z0-9]", "", ref).upper()


def cents(s):
    return int((Decimal(s) * 100).to_integral_value())


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def compute(inbox, variant=""):
    bank = []
    with open(inbox + "/bank.csv", encoding="latin-1", newline="") as f:
        rd = csv.reader(f, delimiter=";")
        next(rd)
        for ts, ref, amt, cur, _ in rd:
            local = datetime.strptime(ts, "%d.%m.%Y %H:%M")
            if "notz" in variant:
                t = local.replace(tzinfo=timezone.utc)
            else:
                t = local.replace(tzinfo=BER)
            bank.append((norm(ref), cur, cents(amt.replace(".", "").replace(",", ".")), t.astimezone(timezone.utc)))
    if "nobankdedup" not in variant:
        bank = sorted(set(bank))
    ledger = {}
    order = []
    with open(inbox + "/ledger.csv", encoding="utf-8-sig", newline="") as f:
        rd = csv.reader(f)
        next(rd)
        for eid, ref, amt, cur, at, status, _ in rd:
            if "novoid" in variant and status == "void":
                continue
            ledger[eid] = (norm(ref), cur, cents(amt.replace(",", "")), datetime.fromisoformat(at).astimezone(timezone.utc), status)
    led = [v[:4] for v in ledger.values() if v[4] != "void" or "novoid" in variant]
    B, L = {}, {}
    for r, c, a, t in bank:
        B.setdefault((r, c), []).append((a, t))
    for r, c, a, t in led:
        L.setdefault((r, c), []).append((a, t))
    out = {"matched": [], "mismatch": [], "unmatched_bank": [], "unmatched_ledger": []}
    for k in sorted(set(B) | set(L)):
        r, c = k
        b, l = B.get(k), L.get(k)
        if b and l:
            bs, ls = sum(x[0] for x in b), sum(x[0] for x in l)
            if bs == ls:
                bt, lt = min(x[1] for x in b), min(x[1] for x in l)
                out["matched"].append([r, c, bs, len(b), len(l), iso(bt), iso(lt), int((lt - bt).total_seconds())])
            else:
                out["mismatch"].append([r, c, bs, ls, bs - ls])
        elif b:
            out["unmatched_bank"].append([r, c, sum(x[0] for x in b), len(b), iso(min(x[1] for x in b))])
        else:
            out["unmatched_ledger"].append([r, c, sum(x[0] for x in l), len(l), iso(min(x[1] for x in l))])
    return out


HEADERS = {
    "matched": ["ref", "currency", "amount_cents", "bank_rows", "ledger_rows", "bank_utc", "ledger_utc", "lag_seconds"],
    "mismatch": ["ref", "currency", "bank_cents", "ledger_cents", "diff_cents"],
    "unmatched_bank": ["ref", "currency", "amount_cents", "rows", "first_utc"],
    "unmatched_ledger": ["ref", "currency", "amount_cents", "rows", "first_utc"],
}
