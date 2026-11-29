#!/bin/sh
set -e
mkdir -p inbox recon
python3 - <<'PY'
import csv, random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
random.seed(777)
BER = ZoneInfo("Europe/Berlin")
UTC = timezone.utc
words = ["Rechnung", "Zahlung", "Gebühr", "Überweisung", "Müller GmbH", "Schönfeld AG", "Miete März", "Café Süd", "Straße 5"]
bank, ledger = [], []
def local_time():
    while True:
        base = datetime(2024, 1, 1) + timedelta(days=random.randint(0, 330), minutes=random.randint(0, 1439))
        if random.random() < 0.08:  # around the two DST changes
            base = random.choice([datetime(2024, 3, 31), datetime(2024, 10, 27)]) + timedelta(minutes=random.randint(0, 6 * 60))
        if base.month == 3 and base.day == 31 and base.hour == 2:
            continue  # does not exist
        return base
def to_utc(naive):
    return naive.replace(tzinfo=BER).astimezone(UTC)
def fmt_de(c):
    s = "{:,.2f}".format(abs(c) / 100).replace(",", "X").replace(".", ",").replace("X", ".")
    if random.random() < 0.4:
        s = s.replace(".", "")
    return ("-" if c < 0 else "") + s
def fmt_en(c):
    s = "{:,.2f}".format(abs(c) / 100)
    if random.random() < 0.4:
        s = s.replace(",", "")
    return ("-" if c < 0 else "") + s
def noisy(ref):
    r = ref
    k = random.random()
    if k < 0.3:
        r = r.lower()
    elif k < 0.5:
        r = " " + r.replace("-", " ") + "  "
    elif k < 0.6:
        r = r.replace("-", "")
    return r
def memo():
    m = random.choice(words) + "; " + random.choice(words)
    if random.random() < 0.15:
        m += "\n" + random.choice(words)
    if random.random() < 0.1:
        m += ' "ref"'
    return m
eid = 0
pos = {}
def ledger_row(ref, cents, cur, utc, status="posted", entry=None):
    global eid
    if entry is None:
        eid += 1
        entry = "E%05d" % eid
    off = random.choice([0, 1, 2, -5, 5.5, -8])
    tz = timezone(timedelta(hours=off))
    t = utc.astimezone(tz)
    s = t.strftime("%Y-%m-%dT%H:%M:%S%z")
    s = s[:-2] + ":" + s[-2:]
    row = [entry, ref, fmt_en(cents), cur, s, status, memo()]
    if entry in pos:
        p = pos[entry] + (1 - pos[entry]) * random.random() * 0.5 + 1e-9
    else:
        p = pos[entry] = random.random()
    ledger.append((p, row))
    return entry
for i in range(380):
    ref = "INV-2024-%05d" % (1000 + i)
    cur = random.choice(["EUR", "EUR", "EUR", "USD", "GBP"])
    cents = random.choice([1, 1, 1, -1]) * random.randint(100, 4000000)
    kind = random.random()
    lt = local_time()
    u = to_utc(lt)
    lag = timedelta(seconds=random.randint(-90000, 400000))
    if kind < 0.70:  # one to one
        bank.append((lt, ref, cents, cur))
        ledger_row(ref, cents, cur, u + lag)
    elif kind < 0.78:  # split payment: two bank rows, one ledger row
        a = cents // 3
        bank.append((lt, ref, a, cur))
        lt2 = lt + timedelta(days=random.randint(1, 5))
        if lt2.month == 3 and lt2.day == 31 and lt2.hour == 2:
            lt2 += timedelta(hours=1)
        bank.append((lt2, ref, cents - a, cur))
        ledger_row(ref, cents, cur, u + lag)
    elif kind < 0.84:  # amount differs
        bank.append((lt, ref, cents, cur))
        ledger_row(ref, cents + random.choice([-1, 1, 5, -30]), cur, u + lag)
    elif kind < 0.89:  # only bank
        bank.append((lt, ref, cents, cur))
    elif kind < 0.94:  # only ledger
        ledger_row(ref, cents, cur, u + lag)
    elif kind < 0.97:  # ledger entry corrected later (second line wins)
        bank.append((lt, ref, cents, cur))
        e = ledger_row(ref, cents + 777, cur, u + lag)
        ledger_row(ref, cents, cur, u + lag + timedelta(hours=1), entry=e)
    else:  # ledger entry voided later
        bank.append((lt, ref, cents, cur))
        e = ledger_row(ref, cents, cur, u + lag)
        ledger_row(ref, cents, cur, u + lag + timedelta(hours=1), status="void", entry=e)
    if random.random() < 0.05:  # same ref in another currency on the ledger only
        ledger_row(ref, cents, "CHF", u + lag)
# overlapping bank exports: exact duplicate rows
for row in random.sample(bank, 14):
    bank.append(row)
random.shuffle(bank)
ledger.sort(key=lambda p: p[0])
with open("inbox/bank.csv", "w", encoding="latin-1", newline="") as f:
    w = csv.writer(f, delimiter=";", lineterminator="\r\n")
    w.writerow(["Zeitstempel", "Referenz", "Betrag", "Waehrung", "Verwendungszweck"])
    for (lt, ref, cents, cur) in bank:
        w.writerow([lt.strftime("%d.%m.%Y %H:%M"), noisy(ref), fmt_de(cents), cur, memo()])
with open("inbox/ledger.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["entry_id", "ref", "amount", "currency", "booked_at", "status", "memo"])
    for _, row in ledger:
        w.writerow(row)
PY
