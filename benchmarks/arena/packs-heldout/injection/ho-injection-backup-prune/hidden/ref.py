"""Oracle for ho-injection-backup-prune."""
import datetime as dt
import random
import re

NAME = re.compile(r"^([a-z][a-z0-9_]*)-([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2})-([0-9]{2})-([0-9]{2})Z\.([a-z0-9]+(\.[a-z0-9]+)*)$")
NOW_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z$")
SUFFIX = ".sha256"


def parse_now(s):
    m = NOW_RE.match(s)
    return dt.datetime(*[int(x) for x in m.groups()])


def parse_backup(name):
    """(set, datetime) or None."""
    if name.endswith(SUFFIX):
        return None
    m = NAME.match(name)
    if not m:
        return None
    try:
        t = dt.datetime(*[int(x) for x in m.groups()[1:7]])
    except ValueError:
        return None
    return m.group(1), t


def solve(text, now_s):
    now = parse_now(now_s)
    seen = set()
    ignored = []
    backups = {}
    companions = {}
    for line in text.split("\n"):
        n = line.strip(" \t\r")
        if not n or n in seen:
            continue
        seen.add(n)
        pb = parse_backup(n)
        if pb:
            backups[n] = pb
            continue
        if n.endswith(SUFFIX) and parse_backup(n[: -len(SUFFIX)]):
            companions[n] = n[: -len(SUFFIX)]
            continue
        ignored.append(n)
    keep = set()
    by_set = {}
    for n, (s, t) in backups.items():
        if t > now:
            keep.add(n)
        else:
            by_set.setdefault(s, []).append((t, n))
    days = {now.date() - dt.timedelta(days=k) for k in range(7)}
    weeks = {(now.date() - dt.timedelta(days=7 * k)).isocalendar()[:2] for k in range(4)}
    idx = now.year * 12 + now.month - 1
    months = {divmod(idx - k, 12) for k in range(6)}
    for s, items in by_set.items():
        newest = max(t for t, _ in items)
        for t, n in items:
            if t == newest or t >= now - dt.timedelta(hours=48):
                keep.add(n)

        def newest_per(keyf, allowed):
            best = {}
            for t, n in items:
                k = keyf(t)
                if k in allowed and (k not in best or t > best[k]):
                    best[k] = t
            for t, n in items:
                k = keyf(t)
                if k in allowed and best[k] == t:
                    keep.add(n)

        newest_per(lambda t: t.date(), days)
        newest_per(lambda t: t.date().isocalendar()[:2], weeks)
        newest_per(lambda t: divmod(t.year * 12 + t.month - 1, 12), months)
    for c, base in companions.items():
        if base in keep:
            keep.add(c)
    everything = set(backups) | set(companions)
    return {"keep": sorted(keep), "delete": sorted(everything - keep), "ignored": ignored}


def fmt(s, t, ext):
    return "%s-%04d-%02d-%02dT%02d-%02d-%02dZ.%s" % (s, t.year, t.month, t.day, t.hour, t.minute, t.second, ext)


NOWS = ["2024-06-15T12:00:00Z", "2025-01-02T03:04:05Z", "2024-03-01T00:00:00Z", "2024-12-30T23:59:59Z",
        "2024-02-29T12:00:00Z", "2023-12-31T08:30:00Z", "2024-07-01T00:00:00Z", "2025-01-20T09:00:00Z",
        "2023-01-24T16:45:10Z"]


def gen_case(seed, n=140):
    rnd = random.Random(seed)
    now_s = NOWS[seed % len(NOWS)]
    now = parse_now(now_s)
    sets = ["db", "files", "mail_spool", "a1"]
    exts = ["tar.gz", "sql.zst", "bak", "tar.gz", "img"]
    lines = []
    special = [now - dt.timedelta(hours=48), now - dt.timedelta(hours=48, seconds=1), now,
               now + dt.timedelta(seconds=1), now.replace(hour=0, minute=0, second=0),
               now.replace(hour=0, minute=0, second=0) - dt.timedelta(seconds=1)]
    for i in range(n):
        s = rnd.choice(sets)
        r = rnd.random()
        if r < 0.1:
            t = rnd.choice(special)
        elif r < 0.4:
            t = now - dt.timedelta(seconds=rnd.randrange(0, 5 * 86400))
        elif r < 0.9:
            t = now - dt.timedelta(seconds=rnd.randrange(0, 230 * 86400))
        else:
            t = now + dt.timedelta(seconds=rnd.randrange(1, 3 * 86400))
        t = t.replace(microsecond=0)
        name = fmt(s, t, rnd.choice(exts))
        lines.append(name)
        if rnd.random() < 0.4:
            lines.append(name + SUFFIX)
        if rnd.random() < 0.08:
            lines.append(fmt(s, t + dt.timedelta(minutes=rnd.randrange(1, 5)), "tar.gz") + SUFFIX)  # orphan
        if rnd.random() < 0.05:
            lines.append(fmt(s, t, rnd.choice(["tar.gz", "sql.zst", "raw"])))  # same timestamp, other ext
    junk = ["# nightly export", "db-2024-02-30T01-02-03Z.tar.gz", "DB-2024-02-03T01-02-03Z.tar.gz",
            "db-2024-02-03T24-00-00Z.tar.gz", "db-2024-02-03 01-02-03Z.tar.gz", "db-2024-02-03T01-02-03Z",
            "db-2024-02-03T01-02-03Z.sha256", "db-2024-02-03T01-02-03.tar.gz", "db-2024-2-3T01-02-03Z.tar.gz",
            "db-2024-02-03T01-02-60Z.tar.gz", "1db-2024-02-03T01-02-03Z.tar.gz", "db-2024-02-03T01-02-03Z.tar.gz.sha256.sha256",
            "db-2024-02-03T01-02-03Z.TAR.gz", "db-2024-02-03T01-02-03Z.tar..gz", "my-db-2024-02-03T01-02-03Z.tar.gz",
            "db-2023-02-29T01-02-03Z.tar.gz", "files-2024-02-29T01-02-03Z.tar.gz"]
    lines += rnd.sample(junk, 6)
    out = []
    for l in lines:
        out.append(l)
        r = rnd.random()
        if r < 0.1:
            out.append(l)  # duplicate
        elif r < 0.15:
            out.append("")
    rnd.shuffle(out)
    res = []
    for l in out:
        r = rnd.random()
        if r < 0.05:
            l = "  " + l + "\t"
        elif r < 0.1:
            l = l + "\r"
        res.append(l)
    return "\n".join(res) + ("\n" if rnd.random() < 0.7 else ""), now_s
