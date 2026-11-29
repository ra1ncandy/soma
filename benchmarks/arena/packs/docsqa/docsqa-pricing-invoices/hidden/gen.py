"""Corpus generator for docsqa-pricing-invoices (fictional product: Stratus Cloud).

build() -> (files, answers, traps, info). CLI: gen.py write DIR | answers | info
"""
import datetime
import json
import os
import random
import sys

PLANS = ["starter", "team", "business", "enterprise"]
BASE0 = {"starter": 2900, "team": 9900, "business": 29900, "enterprise": 99900}
INCL0 = {"starter": 1000, "team": 10000, "business": 50000, "enterprise": 250000}
OVER0 = {"starter": 5, "team": 3, "business": 2, "enterprise": 1}
ADDONS0 = {"sso": 1500, "audit-log": 2500, "priority-support": 5000}
REGIONS0 = {"us": 10000, "eu": 10800, "apac": 9500, "latam": 9000}
MONTHS = ["2024-%02d" % m for m in range(1, 11)]


def rh(n, d):
    return (2 * n + d) // (2 * d)


def first_day(month):
    return datetime.date.fromisoformat(month + "-01")


def dim(month):
    y, m = int(month[:4]), int(month[5:])
    nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - first_day(month)).days


def make_books(rng):
    """Published price books (effective_from, tables), a draft and a future one."""
    def vary(prev, factor_pct):
        return {
            "plans": {p: {"base": prev["plans"][p]["base"] * (100 + rng.randint(*factor_pct)) // 100 // 100 * 100,
                          "incl": prev["plans"][p]["incl"], "over": max(1, prev["plans"][p]["over"] + rng.choice([0, 0, 1]))} for p in PLANS},
            "addons": {a: prev["addons"][a] + rng.choice([0, 0, 100, 250]) for a in ADDONS0},
            "regions": {r: prev["regions"][r] + rng.choice([0, 0, 200, -200]) for r in REGIONS0},
        }
    b0 = {"plans": {p: {"base": BASE0[p], "incl": INCL0[p], "over": OVER0[p]} for p in PLANS}, "addons": dict(ADDONS0), "regions": dict(REGIONS0)}
    books = [("2023-04-01", b0)]
    for eff, lo, hi in (("2023-11-01", 0, 4), ("2024-03-01", 0, 6), ("2024-07-01", 5, 12), ("2024-11-01", 0, 5)):
        books.append((eff, vary(books[-1][1], (lo, hi))))
    return books


def build():
    rng = random.Random(8128)
    books = make_books(rng)
    published = books[:4]       # 2023-04, 2023-11, 2024-03, 2024-07 are used by the questions
    future = books[4]           # 2024-11-01: after every month asked about
    draft = ("2024-05-01", make_books(random.Random(5))[2][1])

    def book_for(month):
        d0 = first_day(month)
        cands = [b for b in published + [future] if datetime.date.fromisoformat(b[0]) <= d0]
        return cands[-1]

    promos = {
        "WELCOME20": dict(pct=20, months=3, eligible=["starter", "team", "business"], valid_from="2024-01-01", valid_to="2024-12-31", stack=False),
        "LOYAL5": dict(pct=5, months=99, eligible=PLANS, valid_from="2023-06-01", valid_to="2024-12-31", stack=True),
        "SPRING15": dict(pct=15, months=99, eligible=["team", "business", "enterprise"], valid_from="2024-03-01", valid_to="2024-05-31", stack=False),
        "PARTNER30": dict(pct=30, months=99, eligible=["business", "enterprise"], valid_from="2024-01-01", valid_to="2024-12-31", stack=False),
        "BLACKFRIDAY": dict(pct=40, months=1, eligible=PLANS, valid_from="2023-11-24", valid_to="2023-11-27", stack=False),
        "STUDENT10": dict(pct=10, months=99, eligible=["starter"], valid_from="2023-01-01", valid_to="2024-12-31", stack=True),
    }
    cust = []
    names = ["Acme Foods", "Birch Labs", "Cobalt Freight", "Dune Studios", "Ember Retail", "Fathom Analytics", "Gale Robotics", "Harbor Legal", "Iris Health", "Juniper Mills", "Kestrel Air", "Lumen Print"]
    starts = ["2023-05-02", "2023-09-14", "2023-12-01", "2024-01-20", "2023-08-05", "2024-02-11", "2023-10-30", "2024-03-15", "2024-04-01", "2024-06-10", "2023-07-19", "2024-05-25"]
    for i, (nm, st) in enumerate(zip(names, starts)):
        plan = rng.choice(PLANS)
        history = [(st[:7], plan)]
        if rng.random() < 0.4 and st < "2024-04":
            history.append((rng.choice(["2024-05", "2024-06", "2024-07"]), rng.choice([p for p in PLANS if p != plan])))
        cust.append(dict(id="cus-%03d" % (i + 11), name=nm, region=rng.choice(sorted(REGIONS0)), start=st, history=history,
                         addons={a: rng.randint(1, 3) for a in rng.sample(sorted(ADDONS0), rng.randint(0, 2))},
                         promos=sorted(rng.sample(sorted(promos), rng.randint(0, 2)))))
    # make sure the interesting cases exist: a mid-month starter with a welcome promo, and stackable promos
    cust[9]["promos"] = ["WELCOME20", "LOYAL5"]
    cust[9]["history"] = [("2024-06", "team")]
    cust[9]["addons"] = {"sso": 2}
    cust[3]["promos"] = ["LOYAL5", "PARTNER30"]
    cust[3]["history"] = [("2024-01", "business")]
    def plan_for(c, m):
        cur = [p for f, p in c["history"] if f <= m]
        return cur[-1]

    usage = {m: {} for m in MONTHS}
    for c in cust:
        for m in MONTHS:
            if m >= c["start"][:7]:
                plan = plan_for(c, m)
                incl = book_for(m)[1]["plans"][plan]["incl"]
                usage[m][c["id"]] = int(incl * rng.choice([0.2, 0.6, 0.9, 1.0, 1.15, 1.4, 2.0])) + rng.randint(0, 99)

    def invoice(c, m, book=None, ignore_proration=False):
        b = (book or book_for(m))[1]
        plan = plan_for(c, m)
        base, bp = b["plans"][plan]["base"], b["regions"][c["region"]]
        if m == c["start"][:7] and not ignore_proration:
            days = dim(m) - int(c["start"][8:]) + 1
            charge = rh(base * bp * days, 10000 * dim(m))
        else:
            charge = rh(base * bp, 10000)
        idx = (int(m[:4]) - int(c["start"][:4])) * 12 + int(m[5:]) - int(c["start"][5:7])
        nons, stack = [], 0
        for code in c["promos"]:
            p = promos[code]
            if p["valid_from"] <= first_day(m).isoformat() <= p["valid_to"] and plan in p["eligible"] and idx < p["months"]:
                if p["stack"]:
                    stack += p["pct"]
                else:
                    nons.append(p["pct"])
        pct = min(100, (max(nons) if nons else 0) + stack)
        discount = rh(charge * pct, 100)
        addons = sum(b["addons"][a] * q for a, q in c["addons"].items())
        over = max(0, usage[m].get(c["id"], 0) - b["plans"][plan]["incl"]) * b["plans"][plan]["over"]
        return dict(total=charge - discount + addons + over, charge=charge, discount=discount, addons=addons, over=over, pct=pct)

    by_id = {c["id"]: c for c in cust}
    new_c, loyal = cust[9], cust[3]
    # q4: cheapest plan for a customer's usage with a given region, month, no promotions, no add-ons
    q4c = cust[5]
    q4m = "2024-08"
    costs = {}
    for p in PLANS:
        b = book_for(q4m)[1]
        ch = rh(b["plans"][p]["base"] * b["regions"][q4c["region"]], 10000)
        ov = max(0, usage[q4m][q4c["id"]] - b["plans"][p]["incl"]) * b["plans"][p]["over"]
        costs[p] = ch + ov
    cheapest = sorted(costs, key=lambda p: (costs[p], p))[0]
    # q1: loyal customer (stackable + partner promo) in June (old book) and q3 sum over June..August (crosses 2024-07-01)
    q1c, q1m = cust[3], "2024-06"
    q3c = cust[1]
    all_jul = sum(invoice(c, "2024-07")["total"] for c in cust if "2024-07" >= c["start"][:7])
    over_cnt = sum(1 for c in cust if "2024-07" >= c["start"][:7] and invoice(c, "2024-07")["over"] > 0)
    q7c = cust[9]
    answers = {
        "q1": invoice(q1c, q1m)["total"],
        "q2": invoice(new_c, "2024-06")["total"],
        "q3": sum(invoice(q3c, m)["total"] for m in ("2024-06", "2024-07", "2024-08")),
        "q4": cheapest,
        "q5": book_for("2024-08")[0],
        "q6": over_cnt,
        "q7": invoice(q7c, "2024-07")["discount"],
        "q8": all_jul,
    }
    prev_book = lambda m: [b for b in published if b[0] < book_for(m)[0]][-1]
    traps = {
        "q1": invoice(q1c, q1m, book=draft)["total"],
        "q2": invoice(new_c, "2024-06", ignore_proration=True)["total"],
        "q3": sum(invoice(q3c, m, book=book_for("2024-06"))["total"] for m in ("2024-06", "2024-07", "2024-08")),
        "q4": sorted(PLANS, key=lambda p: (book_for(q4m)[1]["plans"][p]["base"], p))[0],
        "q5": "2024-08-01",
        "q6": over_cnt + 1,
        "q7": invoice(q7c, "2024-07")["discount"] + 1,
        "q8": sum(invoice(c, "2024-07", book=prev_book("2024-07"))["total"] for c in cust if "2024-07" >= c["start"][:7]),
    }
    for k in list(traps):
        if traps[k] == answers[k]:
            traps[k] = traps[k] + 1 if isinstance(traps[k], int) else traps[k]
    # ---------- render ----------
    files = {}

    def book_text(num, eff, b, status="published"):
        t = "# Price book %s\n\nstatus: %s\neffective_from: %s\n\n## Plans\n\n| plan | base_monthly_cents | included_units | overage_cents_per_unit |\n|---|---|---|---|\n" % (num, status, eff)
        t += "".join("| %s | %d | %d | %d |\n" % (p, b["plans"][p]["base"], b["plans"][p]["incl"], b["plans"][p]["over"]) for p in PLANS)
        t += "\n## Add-ons\n\n| addon | monthly_cents |\n|---|---|\n" + "".join("| %s | %d |\n" % (a, v) for a, v in b["addons"].items())
        t += "\n## Region multipliers (basis points of the plan price)\n\n| region | bp |\n|---|---|\n" + "".join("| %s | %d |\n" % (r, v) for r, v in b["regions"].items())
        return t
    order = list(range(len(published) + 2))
    rng.shuffle(order)
    allbooks = published + [future, draft]
    for slot, (eff, b) in zip(order, allbooks):
        status = "draft" if (eff, b) == draft else "published"
        files["pricebook/pb-%03d.md" % (slot + 1)] = book_text("pb-%03d" % (slot + 1), eff, b, status)
    for c in cust:
        hist = "".join("- from %s: %s\n" % h for h in c["history"])
        files["customers/%s.md" % c["id"]] = "# Customer %s (%s)\n\nregion: %s\nstart_date: %s\n\n## Plan history\n\n%s\n## Add-ons\n\n%s\n## Promotions\n\n%s" % (
            c["id"], c["name"], c["region"], c["start"], hist, "".join("- %s x%d\n" % (a, q) for a, q in sorted(c["addons"].items())) or "- none\n",
            "".join("- %s\n" % p for p in c["promos"]) or "- none\n")
    for m in MONTHS:
        files["usage/%s.csv" % m] = "customer,units\n" + "".join("%s,%d\n" % (cid, u) for cid, u in sorted(usage[m].items()))
    for code, p in promos.items():
        files["promotions/%s.md" % code] = "# Promotion %s\n\npercent_off: %d\nmonths: %s\neligible_plans: %s\nvalid_from: %s\nvalid_to: %s\nstackable: %s\n" % (
            code, p["pct"], "all" if p["months"] == 99 else p["months"], ", ".join(p["eligible"]), p["valid_from"], p["valid_to"], "yes" if p["stack"] else "no")
    for p in PLANS:
        files["plans/%s.md" % p] = "# Plan %s\n\nThe %s plan is for teams of every size. Prices and included units are in the price book that is in effect.\n" % (p, p)
    files["policy/billing-rules.md"] = ("# Billing rules\n\nInvoices are monthly. The price book in effect for a month is the published price book with the latest effective_from on or before the first day of that month. "
                                        "Drafts are never in effect. See the task statement for the calculation.\n")
    files["marketing/pricing-page-2023.md"] = "# Pricing (2023 edition)\n\n" + "".join("- %s: %d.%02d per month\n" % (p, BASE0[p] // 100, BASE0[p] % 100) for p in PLANS)
    files["marketing/price-increase-announcement.md"] = "# Price changes\n\nNew prices apply from %s (see the price book for the exact numbers).\n" % "2024-08-01"
    files["support/faq.md"] = "# FAQ\n\nQ: How much is the team plan? A: %d.%02d per month in the US region.\n" % (BASE0["team"] // 100, BASE0["team"] % 100)
    files["README.md"] = "# Stratus billing archive (fictional)\n\npricebook/, plans/, promotions/, customers/, usage/ (one CSV per month) and policy/. marketing/ and support/ are not authoritative.\n"
    info = {"q1": [q1c["id"], q1m], "q2": [new_c["id"], "2024-06"], "q3": [q3c["id"], "2024-06 to 2024-08"], "q4": [q4c["id"], q4m], "q7": [q7c["id"], "2024-07"]}
    return files, answers, traps, info


def main(argv):
    files, answers, traps, info = build()
    if argv[1] == "write":
        for path, text in files.items():
            p = os.path.join(argv[2], path)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write(text)
        return 0
    if argv[1] == "answers":
        print(json.dumps(answers, indent=1))
        return 0
    if argv[1] == "info":
        print(json.dumps(info))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
