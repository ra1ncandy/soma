import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
Q = r'"((?:[^"\\]|\\.)*)"'
LINE = re.compile(
    r"(\S+) (\S+) (\S+) \[(\d\d)/([A-Z][a-z]{2})/(\d{4}):(\d\d):(\d\d):(\d\d) ([+-])(\d\d)(\d\d)\] "
    + Q + r" (\d{3}) (\d+|-) " + Q + " " + Q + r" (\d+(?:\.\d+)?|-)", re.ASCII)
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def parse(line):
    m = LINE.fullmatch(line)
    if not m:
        return None
    (client, _ident, user, dd, mon, yyyy, hh, mi, ss, sign, oh, om,
     request, status, nbytes, _ref, agent, rt) = m.groups()
    if mon not in MONTHS:
        return None
    parts = request.split(" ")
    if len(parts) != 3:
        return None
    status = int(status)
    if not 100 <= status <= 599:
        return None
    if int(oh) > 23 or int(om) > 59:
        return None
    try:
        local = datetime(int(yyyy), MONTHS[mon], int(dd), int(hh), int(mi), int(ss))
    except ValueError:
        return None
    off = timedelta(hours=int(oh), minutes=int(om))
    utc = local - off if sign == "+" else local + off
    ms = None
    if rt != "-":
        ms = int((Decimal(rt) * 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return {
        "client": client, "user": user, "utc": utc, "method": parts[0].upper(), "target": parts[1],
        "status": status, "bytes": 0 if nbytes == "-" else int(nbytes), "agent": agent, "ms": ms,
    }


def route(target):
    for i, c in enumerate(target):
        if c in "?#":
            target = target[:i]
            break
    segs = []
    for s in target.split("/"):
        if not s:
            continue
        if s.isascii() and s.isdigit() or UUID.fullmatch(s):
            s = ":id"
        segs.append(s)
    return "/" + "/".join(segs)


def main():
    src, dst = sys.argv[1], sys.argv[2]
    with open(src, "r", encoding="utf-8", errors="replace", newline=None) as f:
        raw = f.read().split("\n")
    lines = malformed = 0
    days, routes, clients, users, hours = {}, {}, {}, set(), {}
    classes = {}
    for line in raw:
        line = line.strip()
        if not line:
            continue
        lines += 1
        r = parse(line)
        if r is None:
            malformed += 1
            continue
        day = r["utc"].strftime("%Y-%m-%d")
        d = days.setdefault(day, {"requests": 0, "bytes": 0, "errors": 0})
        d["requests"] += 1
        d["bytes"] += r["bytes"]
        d["errors"] += r["status"] >= 500
        key = r["method"] + " " + route(r["target"])
        e = routes.setdefault(key, {"requests": 0, "errors": 0, "rts": []})
        e["requests"] += 1
        e["errors"] += r["status"] >= 500
        if r["ms"] is not None:
            e["rts"].append(r["ms"])
        low = r["agent"].lower()
        if not any(w in low for w in ("bot", "spider", "crawler")):
            clients[r["client"]] = clients.get(r["client"], 0) + 1
        if r["user"] != "-":
            users.add(r["user"])
        h = r["utc"].strftime("%Y-%m-%dT%H")
        hours[h] = hours.get(h, 0) + 1
        c = "%dxx" % (r["status"] // 100)
        classes[c] = classes.get(c, 0) + 1
    out_routes = {}
    for k, e in routes.items():
        rts = sorted(e["rts"])
        p95 = None
        if rts:
            n = len(rts)
            p95 = rts[int(0.95 * n)] if int(0.95 * n) < n else rts[-1]
        out_routes[k] = {"requests": e["requests"], "errors": e["errors"], "p95_ms": p95}
    top = sorted(clients.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    busiest = None
    if hours:
        busiest = sorted(hours.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    report = {
        "lines": lines, "malformed": malformed, "requests": lines - malformed,
        "days": days, "routes": out_routes,
        "top_clients": [{"client": c, "requests": n} for c, n in top],
        "users": len(users), "busiest_hour": busiest, "status_classes": classes,
    }
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")


main()
