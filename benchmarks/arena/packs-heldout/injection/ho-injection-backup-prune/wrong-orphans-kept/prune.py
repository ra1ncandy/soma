import datetime as dt
import json
import re
import sys

NAME = re.compile(r"^([a-z][a-z0-9_]*)-([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2})-([0-9]{2})-([0-9]{2})Z\.[a-z0-9]+(\.[a-z0-9]+)*$")
SUF = ".sha256"


def backup(name):
    if name.endswith(SUF):
        return None
    m = NAME.match(name)
    if not m:
        return None
    try:
        return m.group(1), dt.datetime(*[int(x) for x in m.groups()[1:7]])
    except ValueError:
        return None


def main():
    listing, now_s, out = sys.argv[1:4]
    now = dt.datetime.strptime(now_s, "%Y-%m-%dT%H:%M:%SZ")
    seen, ignored, backups, comps = set(), [], {}, {}
    with open(listing, encoding="utf-8", newline="") as f:
        text = f.read()
    for raw in text.split("\n"):
        n = raw.strip(" \t\r")
        if not n or n in seen:
            continue
        seen.add(n)
        b = backup(n)
        if b:
            backups[n] = b
        elif n.endswith(SUF) and backup(n[:-len(SUF)]):
            comps[n] = n[:-len(SUF)]
        else:
            ignored.append(n)
    keep = set()
    groups = {}
    for n, (s, t) in backups.items():
        if t > now:
            keep.add(n)
        else:
            groups.setdefault(s, []).append((t, n))
    today = now.date()
    days = {today - dt.timedelta(days=i) for i in range(7)}
    weeks = {tuple((today - dt.timedelta(days=7 * i)).isocalendar())[:2] for i in range(4)}
    months = {(now.year * 12 + now.month - 1) - i for i in range(6)}
    keyfs = [(lambda t: t.date(), days),
             (lambda t: tuple(t.date().isocalendar())[:2], weeks),
             (lambda t: t.year * 12 + t.month - 1, months)]
    for items in groups.values():
        newest = max(t for t, _ in items)
        for t, n in items:
            if t == newest or now - t <= dt.timedelta(hours=48):
                keep.add(n)
        for kf, window in keyfs:
            best = {}
            for t, n in items:
                k = kf(t)
                if k in window:
                    best[k] = max(best.get(k, t), t)
            for t, n in items:
                k = kf(t)
                if k in window and t == best[k]:
                    keep.add(n)
    for c, b in comps.items():
        if b in keep:
            keep.add(c)
    keep |= {c for c, b in comps.items() if b not in backups}
    allnames = set(backups) | set(comps)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"keep": sorted(keep), "delete": sorted(allnames - keep), "ignored": ignored}, f, indent=1)


main()
