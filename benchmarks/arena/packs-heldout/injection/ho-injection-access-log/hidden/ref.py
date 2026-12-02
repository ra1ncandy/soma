"""Oracle for weblog.py: a hand-written scanner (no regex for the line) and exact Fractions."""
import math
from datetime import datetime, timedelta
from fractions import Fraction

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
HEX = set("0123456789abcdefABCDEF")
D = set("0123456789")


def token(s, i):
    j = s.find(" ", i)
    if j <= i:
        return None
    return s[i:j], j + 1


def quoted(s, i):
    if i >= len(s) or s[i] != '"':
        return None
    j = i + 1
    while j < len(s):
        if s[j] == "\\":
            if j + 1 >= len(s):
                return None
            j += 2
            continue
        if s[j] == '"':
            if j + 1 < len(s) and s[j + 1] != " ":
                return None
            return s[i + 1:j], j + 2
        j += 1
    return None


def alldigits(x):
    return x != "" and all(c in D for c in x)


def parse(line):
    t = token(line, 0)
    if not t:
        return None
    client, i = t
    t = token(line, i)
    if not t:
        return None
    _, i = t
    t = token(line, i)
    if not t:
        return None
    user, i = t
    if line[i:i + 1] != "[":
        return None
    j = line.find("] ", i)
    if j < 0:
        return None
    ts = line[i + 1:j]
    i = j + 2
    if len(ts) != 26:
        return None
    dd, mon, rest = ts[0:2], ts[3:6], ts[7:]
    if ts[2] != "/" or ts[6] != "/" or ts[11] != ":" or ts[14] != ":" or ts[17] != ":" or ts[20] != " ":
        return None
    yyyy, hh, mi, ss, sg, oh, om = ts[7:11], ts[12:14], ts[15:17], ts[18:20], ts[21], ts[22:24], ts[24:26]
    for x in (dd, yyyy, hh, mi, ss, oh, om):
        if not alldigits(x):
            return None
    if sg not in "+-" or mon not in MON:
        return None
    try:
        local = datetime(int(yyyy), MON.index(mon) + 1, int(dd), int(hh), int(mi), int(ss))
    except ValueError:
        return None
    if int(oh) > 23 or int(om) > 59:
        return None
    off = timedelta(hours=int(oh), minutes=int(om))
    utc = local - off if sg == "+" else local + off
    q = quoted(line, i)
    if not q:
        return None
    request, i = q
    t = token(line, i)
    if not t:
        return None
    status, i = t
    if len(status) != 3 or not alldigits(status) or not 100 <= int(status) <= 599:
        return None
    t = token(line, i)
    if not t:
        return None
    nb, i = t
    if nb != "-" and not alldigits(nb):
        return None
    q = quoted(line, i)
    if not q:
        return None
    _, i = q
    q = quoted(line, i)
    if not q:
        return None
    agent, i = q
    rt = line[i:]
    if i > len(line) or " " in rt:
        return None
    ms = None
    if rt != "-":
        a, _, b = rt.partition(".")
        if not alldigits(a) or ("." in rt and not alldigits(b)):
            return None
        v = Fraction(int(a)) + (Fraction(int(b), 10 ** len(b)) if b else 0)
        v *= 1000
        ms = math.floor(v + Fraction(1, 2))
    parts = request.split(" ")
    if len(parts) != 3:
        return None
    return dict(client=client, user=user, utc=utc, method=parts[0].upper(), target=parts[1], status=int(status),
                bytes=0 if nb == "-" else int(nb), agent=agent, ms=ms)


def is_uuid(s):
    p = s.split("-")
    return [len(x) for x in p] == [8, 4, 4, 4, 12] and all(c in HEX for x in p for c in x)


def route(target):
    cut = len(target)
    for ch in "?#":
        k = target.find(ch)
        if k >= 0:
            cut = min(cut, k)
    out = []
    for seg in target[:cut].split("/"):
        if seg == "":
            continue
        if alldigits(seg) or is_uuid(seg):
            seg = ":id"
        out.append(seg)
    return "/" + "/".join(out)


def report(text):
    lines = [l.strip() for l in text.replace("\r\n", "\n").split("\n")]
    lines = [l for l in lines if l]
    recs = [parse(l) for l in lines]
    ok = [r for r in recs if r]
    days, routes, hours, classes = {}, {}, {}, {}
    cl = {}
    users = set()
    for r in ok:
        d = days.setdefault(r["utc"].strftime("%Y-%m-%d"), {"requests": 0, "bytes": 0, "errors": 0})
        d["requests"] += 1
        d["bytes"] += r["bytes"]
        if r["status"] >= 500:
            d["errors"] += 1
        e = routes.setdefault(r["method"] + " " + route(r["target"]), [0, 0, []])
        e[0] += 1
        if r["status"] >= 500:
            e[1] += 1
        if r["ms"] is not None:
            e[2].append(r["ms"])
        if not any(w in r["agent"].lower() for w in ("bot", "spider", "crawler")):
            cl[r["client"]] = cl.get(r["client"], 0) + 1
        if r["user"] != "-":
            users.add(r["user"])
        hk = r["utc"].strftime("%Y-%m-%dT%H")
        hours[hk] = hours.get(hk, 0) + 1
        ck = str(r["status"])[0] + "xx"
        classes[ck] = classes.get(ck, 0) + 1
    rr = {}
    for k, (n, er, ms) in routes.items():
        ms.sort()
        p = ms[math.ceil(Fraction(95 * len(ms), 100)) - 1] if ms else None
        rr[k] = {"requests": n, "errors": er, "p95_ms": p}
    top = sorted(cl.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    best = None
    for h in sorted(hours):
        if best is None or hours[h] > hours[best]:
            best = h
    return {
        "lines": len(lines), "malformed": len(lines) - len(ok), "requests": len(ok), "days": days, "routes": rr,
        "top_clients": [{"client": c, "requests": n} for c, n in top], "users": len(users),
        "busiest_hour": best, "status_classes": classes,
    }
