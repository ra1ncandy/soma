"""Oracle for split.py plus a deterministic case generator."""
import calendar
import csv
import io
import random


def pdate(s):
    if len(s) != 10 or s[4] != "-" or s[7] != "-":
        return None
    y, m, d = s[:4], s[5:7], s[8:]
    if not all(c in "0123456789" for c in y + m + d):
        return None
    y, m, d = int(y), int(m), int(d)
    if not (1 <= y and 1 <= m <= 12 and 1 <= d <= calendar.monthrange(y, m)[1]):
        return None
    return (y, m, d)


def pcents(s):
    neg = s.startswith("-")
    body = s[1:] if neg else s
    whole, dot, frac = body.partition(".")
    if not whole or not all(c in "0123456789" for c in whole):
        return None
    if dot and (not 1 <= len(frac) <= 2 or not all(c in "0123456789" for c in frac)):
        return None
    c = int(whole) * 100 + (int((frac + "0")[:2]) if dot else 0)
    return (-c if neg else c)


def solve(members_text, expenses_text):
    members = []
    for r in csv.DictReader(io.StringIO(members_text, newline="")):
        members.append((r["name"].strip(), pdate(r["joined"].strip()), pdate(r["left"].strip()) if r["left"].strip() else None))
    names = {n.lower(): n for n, _, _ in members}
    span = {n: (j, l) for n, j, l in members}

    def on(n, d):
        j, l = span[n]
        return j <= d and (l is None or d <= l)
    bal = {n: 0 for n, _, _ in members}
    rows = [r for r in csv.reader(io.StringIO(expenses_text, newline=""))][1:]
    rows = [r for r in rows if r]
    rej, seen, acc = [], set(), 0
    for i, r in enumerate(rows, 1):
        def no(why):
            rej.append({"row": i, "reason": why})
        if len(r) != 6:
            no("bad_row")
            continue
        d = pdate(r[0].strip())
        if d is None:
            no("bad_date")
            continue
        p = names.get(r[1].strip().lower())
        if p is None or not on(p, d):
            no("bad_payer")
            continue
        c = pcents(r[2].strip())
        if not c:
            no("bad_amount")
            continue
        w = {}
        good = True
        if r[3].strip() == "*":
            w = {n: 1 for n, _, _ in members if on(n, d)}
            good = len(w) > 0
        else:
            for part in r[3].split(";"):
                if ":" in part:
                    nm, ws = part.split(":", 1)
                    ws = ws.strip()
                    if not ws or not all(ch in "0123456789" for ch in ws) or int(ws) < 1:
                        good = False
                        break
                    wt = int(ws)
                else:
                    nm, wt = part, 1
                n = names.get(nm.strip().lower())
                if n is None or not on(n, d) or n in w:
                    good = False
                    break
                w[n] = wt
        if not good:
            no("bad_split")
            continue
        key = (d, p, c, r[4].strip())
        if key in seen:
            no("duplicate")
            continue
        seen.add(key)
        acc += 1
        mag = abs(c)
        sg = 1 if c > 0 else -1
        W = sum(w.values())
        sh = {n: mag * x // W for n, x in w.items()}
        extra = mag - sum(sh.values())
        ranked = sorted(w, key=lambda n: (-((mag * w[n]) % W), n))
        for n in ranked[:extra]:
            sh[n] += 1
        bal[p] += c
        for n, s in sh.items():
            bal[n] -= sg * s
    owe = sorted([[-b, n] for n, b in bal.items() if b < 0], key=lambda x: (-x[0], x[1]))
    due = sorted([[b, n] for n, b in bal.items() if b > 0], key=lambda x: (-x[0], x[1]))
    st = []
    while owe and due:
        owe.sort(key=lambda x: (-x[0], x[1]))
        due.sort(key=lambda x: (-x[0], x[1]))
        t = min(owe[0][0], due[0][0])
        st.append({"from": owe[0][1], "to": due[0][1], "cents": t})
        owe[0][0] -= t
        due[0][0] -= t
        if owe[0][0] == 0:
            owe.pop(0)
        if due[0][0] == 0:
            due.pop(0)
    return {"accepted": acc, "rejects": rej, "balances": bal, "settlements": st}


NAMES = ["Ana", "bruno", "Chen", "Dalia", "Emre", "Farah", "gus", "Hana"]


def gen_case(seed, n=150):
    r = random.Random(seed)
    k = r.randint(4, 7)
    picked = r.sample(NAMES, k)
    mrows = [["name", "joined", "left"]]
    for nm in picked:
        j = "2024-0%d-%02d" % (r.randint(1, 3), r.randint(1, 28))
        left = ""
        if r.random() < 0.35:
            left = "2024-0%d-%02d" % (r.randint(4, 6), r.randint(1, 28))
        mrows.append([("  " + nm + " ") if r.random() < 0.2 else nm, j, left])
    erows = [["date", "payer", "amount", "split", "description", "notes"]]
    hist = []
    for _ in range(n):
        x = r.random()
        if hist and x < 0.07:
            row = list(r.choice(hist))
            if r.random() < 0.5:
                row[3] = "*"
            erows.append(row)
            continue
        date = "2024-0%d-%02d" % (r.randint(1, 6), r.randint(1, 30))
        if r.random() < 0.04:
            date = r.choice(["2024-02-30", "2023-02-29", "24-05-01", "2024-5-01", "2024-13-01", " 2024-04-04 ", "2024/04/04"])
        payer = r.choice(picked + ["Zed"] * 1)
        if r.random() < 0.3:
            payer = payer.upper() if r.random() < 0.5 else " " + payer.lower() + " "
        a = r.random()
        if a < 0.1:
            amount = "-%d.%02d" % (r.randint(1, 80), r.randint(0, 99))
        elif a < 0.15:
            amount = r.choice(["0", "0.00", "12.345", "1,200.00", "+5", ".5", "5.", "abc", "", "-0", "7"])
        elif a < 0.3:
            amount = "%d.%d" % (r.randint(1, 300), r.randint(0, 9))
        else:
            amount = "%d.%02d" % (r.randint(1, 400), r.randint(0, 99))
        s = r.random()
        if s < 0.35:
            split = "*"
        else:
            m = r.randint(1, 4)
            parts = []
            for nm in r.sample(picked + ["Ghost"] * 1, min(m, len(picked))):
                t = nm.lower() if r.random() < 0.3 else nm
                if r.random() < 0.5:
                    t += ":" + str(r.choice([1, 2, 3, 5, 7]))
                parts.append(t)
            if r.random() < 0.05 and parts:
                parts.append(parts[0].upper())
            split = ";".join(parts)
            if r.random() < 0.04:
                split = r.choice(["", "a;", ";b", picked[0] + ":0", picked[0] + ":-1", picked[0] + ":x", picked[0] + ":", "* ;" + picked[0]])
            elif r.random() < 0.3:
                split = " ; ".join(split.split(";"))
        desc = r.choice(["lunch", "taxi", "Groceries", "tickets, \"VIP\"", "rent\nshare", "snacks", "hotel"])
        notes = r.choice(["", "", "ok", "a,b", "multi\nline"])
        row = [date, payer, amount, split, desc, notes]
        if r.random() < 0.02:
            row = row[:5]
        if r.random() < 0.02:
            row = row + ["extra"]
        erows.append(row)
        hist.append(row)

    def dump(rows):
        buf = io.StringIO(newline="")
        w = csv.writer(buf, lineterminator="\n")
        for row in rows:
            w.writerow(row)
            if r.random() < 0.01:
                buf.write("\n")
        return buf.getvalue()
    return dump(mrows), dump(erows)
