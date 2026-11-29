import re
import sys
from datetime import date, datetime, timedelta

FIELDS = [("minute", 0, 59), ("hour", 0, 23), ("day-of-month", 1, 31), ("month", 1, 12), ("day-of-week", 0, 7)]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DOWS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
MACROS = {
    "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *", "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *",
}
USAGE = "cron: usage: cron.py next EXPR --from TS [--count N] | check EXPR | matches EXPR TS"
HORIZON_YEAR = 2200


class CronError(Exception):
    def __init__(self, msg, code=2):
        Exception.__init__(self, msg)
        self.code = code


def value(tok, idx):
    name, lo, hi = FIELDS[idx]
    if re.fullmatch(r"[0-9]+", tok):
        v = int(tok)
    elif idx == 3 and tok.lower() in MONTHS and len(tok) == 3 and tok.isascii():
        v = MONTHS.index(tok.lower()) + 1
    elif idx == 4 and tok.lower() in DOWS and len(tok) == 3 and tok.isascii():
        v = DOWS.index(tok.lower())
    else:
        return None
    return v if lo <= v <= hi else None


def parse_item(item, idx):
    name, lo, hi = FIELDS[idx]
    parts = item.split("/")
    if len(parts) > 2:
        return None
    step = 1
    if len(parts) == 2:
        if not re.fullmatch(r"[0-9]+", parts[1]) or int(parts[1]) < 1:
            return None
        step = int(parts[1])
    base = parts[0]
    if base == "*":
        a, b = lo, hi
    elif "-" in base:
        bits = base.split("-")
        if len(bits) != 2:
            return None
        a, b = value(bits[0], idx), value(bits[1], idx)
        if a is None or b is None or a > b:
            return None
    else:
        a = value(base, idx)
        if a is None:
            return None
        b = hi if len(parts) == 2 else a
    return set(range(a, b + 1, step))


def parse_field(text, idx):
    vals = set()
    for item in text.split(","):
        s = parse_item(item, idx)
        if s is None:
            raise CronError('cron: invalid %s "%s"' % (FIELDS[idx][0], item))
        vals |= s
    if idx == 4:
        vals = {v % 7 for v in vals}
    return vals


def parse_expr(expr):
    toks = [t for t in re.split(r"[ \t]+", expr) if t != ""]
    if len(toks) == 1 and toks[0].startswith("@"):
        if toks[0] not in MACROS:
            raise CronError('cron: unknown macro "%s"' % toks[0])
        toks = MACROS[toks[0]].split()
    if len(toks) != 5:
        raise CronError("cron: expected 5 fields, got %d" % len(toks))
    sets = [parse_field(t, i) for i, t in enumerate(toks)]
    return sets, toks[2].startswith("*"), toks[4].startswith("*")


def day_ok(expr, d):
    sets, dom_star, dow_star = expr
    dom_hit = d.day in sets[2]
    dow_hit = ((d.weekday() + 1) % 7) in sets[4]
    if not dom_star and not dow_star:
        return dom_hit or dow_hit
    return dom_hit and dow_hit


def parse_ts(ts):
    m = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?", ts)
    if not m:
        raise CronError('cron: invalid timestamp "%s"' % ts)
    y, mo, d, h, mi, s = [int(x) if x is not None else 0 for x in m.groups()]
    try:
        return datetime(y, mo, d, h, mi, s)
    except ValueError:
        raise CronError('cron: invalid timestamp "%s"' % ts)


def fires(expr, start, count):
    sets = expr[0]
    mins, hours, months = sorted(sets[0]), sorted(sets[1]), sets[3]
    out = []
    d = start.date()
    last = date(HORIZON_YEAR, 12, 31)
    while d <= last and len(out) < count:
        if d.month in months and day_ok(expr, d):
            for h in hours:
                for mi in mins:
                    t = datetime(d.year, d.month, d.day, h, mi)
                    if t >= start:
                        out.append(t)
                        if len(out) == count:
                            return out
        d += timedelta(days=1)
    return out


def main(argv):
    if not argv or argv[0] not in ("next", "check", "matches"):
        raise CronError(USAGE)
    cmd, rest = argv[0], argv[1:]
    if cmd == "check":
        if len(rest) != 1:
            raise CronError(USAGE)
        parse_expr(rest[0])
        print("ok")
        return 0
    if cmd == "matches":
        if len(rest) != 2:
            raise CronError(USAGE)
        ts = parse_ts(rest[1])
        expr = parse_expr(rest[0])
        sets = expr[0]
        hit = ts.minute in sets[0] and ts.hour in sets[1] and ts.month in sets[3] and day_ok(expr, ts.date())
        print("yes" if hit else "no")
        return 0
    pos, opts = [], {}
    i = 0
    while i < len(rest):
        a = rest[i]
        if a in ("--from", "--count"):
            if a in opts or i + 1 >= len(rest):
                raise CronError(USAGE)
            opts[a] = rest[i + 1]
            i += 2
        elif a.startswith("--"):
            raise CronError(USAGE)
        else:
            pos.append(a)
            i += 1
    if len(pos) != 1 or "--from" not in opts:
        raise CronError(USAGE)
    start = parse_ts(opts["--from"])
    count = 1
    if "--count" in opts:
        c = opts["--count"]
        if not re.fullmatch(r"[0-9]+", c) or not 1 <= int(c) <= 1000:
            raise CronError('cron: invalid count "%s"' % c)
        count = int(c)
    expr = parse_expr(pos[0])
    found = fires(expr, start, count)
    for t in found:
        print("%04d-%02d-%02d %02d:%02d" % (t.year, t.month, t.day, t.hour, t.minute))
    if not found:
        raise CronError("cron: expression never fires", 3)
    if len(found) < count:
        sys.stdout.flush()
        raise CronError("cron: only %d fire time(s) before 2201" % len(found), 3)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except CronError as e:
        sys.stdout.flush()
        sys.stderr.write(str(e) + "\n")
        sys.exit(e.code)
