import os
import random
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

ws = sys.argv[1]
USAGE = "cron: usage: cron.py next EXPR --from TS [--count N] | check EXPR | matches EXPR TS"
F = "--from"
C = "--count"

cases = []  # (args, expected stdout, expected stderr, expected code)


def ok(args, *lines):
    cases.append((list(args), "".join(l + "\n" for l in lines), "", 0))


def err(args, msg, code=2):
    cases.append((list(args), "", msg + "\n", code))


def nxt(expr, frm, count, *lines):
    args = ["next", expr, F, frm] + ([C, str(count)] if count is not None else [])
    ok(args, *lines)


# ---- hand-written expectations -------------------------------------------------------------
nxt("*/15 * * * *", "2024-01-01T00:00", 3, "2024-01-01 00:15", "2024-01-01 00:30", "2024-01-01 00:45")
nxt("*/15 * * * *", "2024-01-01T00:14:59", 2, "2024-01-01 00:15", "2024-01-01 00:30")
nxt("*/15 * * * *", "2024-01-01T00:15:00", 1, "2024-01-01 00:30")
nxt("*/15 * * * *", "2024-01-01T00:15:01", None, "2024-01-01 00:30")
nxt("* * * * *", "2024-12-31T23:59", 2, "2025-01-01 00:00", "2025-01-01 00:01")
nxt("0 0 29 2 *", "2023-03-01T00:00", 3, "2024-02-29 00:00", "2028-02-29 00:00", "2032-02-29 00:00")
nxt("0 0 29 2 *", "2096-03-01T00:00", 2, "2104-02-29 00:00", "2108-02-29 00:00")
nxt("0 0 29 2 *", "1999-01-01T00:00", 2, "2000-02-29 00:00", "2004-02-29 00:00")
nxt("0 12 13 * 5", "2024-09-01T00:00", 7, "2024-09-06 12:00", "2024-09-13 12:00", "2024-09-20 12:00",
    "2024-09-27 12:00", "2024-10-04 12:00", "2024-10-11 12:00", "2024-10-13 12:00")
nxt("0 12 13 * *", "2024-09-01T00:00", 3, "2024-09-13 12:00", "2024-10-13 12:00", "2024-11-13 12:00")
nxt("0 12 * * 5", "2024-09-01T00:00", 3, "2024-09-06 12:00", "2024-09-13 12:00", "2024-09-20 12:00")
nxt("0 12 */2 * 5", "2024-09-01T00:00", 4, "2024-09-13 12:00", "2024-09-27 12:00", "2024-10-11 12:00", "2024-10-25 12:00")
nxt("0 12 1,15 * *", "2024-09-01T12:00", 2, "2024-09-15 12:00", "2024-10-01 12:00")
nxt("30 4 1,15 * 5", "2024-09-01T00:00", 6, "2024-09-01 04:30", "2024-09-06 04:30", "2024-09-13 04:30",
    "2024-09-15 04:30", "2024-09-20 04:30", "2024-09-27 04:30")
nxt("0 0 * * 7", "2024-01-01T00:00", 2, "2024-01-07 00:00", "2024-01-14 00:00")
nxt("0 0 * * 0", "2024-01-01T00:00", 1, "2024-01-07 00:00")
nxt("0 9 * * MON-FRI", "2024-01-05T09:00", 3, "2024-01-08 09:00", "2024-01-09 09:00", "2024-01-10 09:00")
nxt("0 9 * * mon-fri", "2024-01-05T09:00", 1, "2024-01-08 09:00")
nxt("0 0 * * 5-7", "2024-01-01T00:00", 4, "2024-01-05 00:00", "2024-01-06 00:00", "2024-01-07 00:00", "2024-01-12 00:00")
nxt("0 0 * * */2", "2024-01-01T00:00", 4, "2024-01-02 00:00", "2024-01-04 00:00", "2024-01-06 00:00", "2024-01-07 00:00")
nxt("0 0 * * 1/3", "2024-01-01T00:00", 4, "2024-01-04 00:00", "2024-01-07 00:00", "2024-01-08 00:00", "2024-01-11 00:00")
nxt("0 0 1 jan,JUL *", "2024-02-01T00:00", 2, "2024-07-01 00:00", "2025-01-01 00:00")
nxt("0 0 1 Mar-May *", "2024-01-01T00:00", 4, "2024-03-01 00:00", "2024-04-01 00:00", "2024-05-01 00:00", "2025-03-01 00:00")
nxt("5/20 * * * *", "2024-01-01T00:00", 4, "2024-01-01 00:05", "2024-01-01 00:25", "2024-01-01 00:45", "2024-01-01 01:05")
nxt("10-20/5 3 * * *", "2024-01-01T00:00", 4, "2024-01-01 03:10", "2024-01-01 03:15", "2024-01-01 03:20", "2024-01-02 03:10")
nxt("0,30 8-9 * * *", "2024-01-01T08:30", 3, "2024-01-01 09:00", "2024-01-01 09:30", "2024-01-02 08:00")
nxt("07 08 05 06 *", "2024-01-01T00:00", 2, "2024-06-05 08:07", "2025-06-05 08:07")
nxt("0 0 31 * *", "2024-01-31T00:00", 3, "2024-03-31 00:00", "2024-05-31 00:00", "2024-07-31 00:00")
nxt("  \t5\t\t6  7 *   *  ", "2024-01-01T00:00", 1, "2024-01-07 06:05")
nxt("@hourly", "2024-01-01T10:30", 2, "2024-01-01 11:00", "2024-01-01 12:00")
nxt("@daily", "2024-01-01T10:30", 2, "2024-01-02 00:00", "2024-01-03 00:00")
nxt("@midnight", "2024-01-01T00:00", 1, "2024-01-02 00:00")
nxt("@weekly", "2024-01-01T10:30", 2, "2024-01-07 00:00", "2024-01-14 00:00")
nxt("@monthly", "2024-01-31T10:30", 2, "2024-02-01 00:00", "2024-03-01 00:00")
nxt("@yearly", "2024-01-01T00:00", 2, "2025-01-01 00:00", "2026-01-01 00:00")
nxt("@annually", "2023-06-01T00:00", 1, "2024-01-01 00:00")
nxt("0 0 1 1 *", "2199-06-01T00:00", 1, "2200-01-01 00:00")
nxt("* * * * *", "0999-12-31T23:58", 2, "0999-12-31 23:59", "1000-01-01 00:00")
nxt("* * * * *", "0099-12-31T23:59", 1, "0100-01-01 00:00")
cases.append((["next", "0 0 1 1 *", F, "2199-06-01T00:00", C, "3"], "2200-01-01 00:00\n",
              "cron: only 1 fire time(s) before 2201\n", 3))
cases.append((["next", "* * * * *", F, "2200-12-31T23:57", C, "5"], "2200-12-31 23:58\n2200-12-31 23:59\n",
              "cron: only 2 fire time(s) before 2201\n", 3))
err(["next", "0 0 30 2 *", F, "2024-01-01T00:00"], "cron: expression never fires", 3)
err(["next", "0 0 31 4,6,9,11 *", F, "2024-01-01T00:00", C, "2"], "cron: expression never fires", 3)
err(["next", "0 0 29 2 *", F, "2199-01-01T00:00"], "cron: expression never fires", 3)
err(["next", "* * * * *", F, "2201-01-01T00:00"], "cron: expression never fires", 3)
err(["next", "* * * * *", F, "9999-12-31T23:59"], "cron: expression never fires", 3)
ok(["matches", "0 0 * * 1", "2024-01-01T00:00"], "yes")
ok(["matches", "0 0 * * 1", "2024-01-01T00:00:59"], "yes")
ok(["matches", "0 0 * * 1", "2024-01-01T00:01"], "no")
ok(["matches", "0 0 * * 1", "2024-01-02T00:00"], "no")
ok(["matches", "0 12 13 * 5", "2024-09-06T12:00"], "yes")
ok(["matches", "0 12 13 * 5", "2024-10-13T12:00"], "yes")
ok(["matches", "0 12 13 * 5", "2024-10-14T12:00"], "no")
ok(["matches", "0 12 13 * *", "2024-09-06T12:00"], "no")
ok(["matches", "0 12 * * 5", "2024-09-13T12:00"], "yes")
ok(["matches", "* * 30 2 *", "2024-02-29T00:00"], "no")
ok(["matches", "* * * * *", "0001-01-01T00:00"], "yes")
ok(["matches", "@yearly", "2025-01-01T00:00:30"], "yes")
ok(["matches", "0 0 * * 0", "2023-01-01T00:00"], "yes")
ok(["matches", "0 0 * * 7", "2023-01-01T00:00"], "yes")
for e in ["* * * * *", "0-59/5 0-23 1-31 1-12 0-7", "*/5,3 1,2,3 * jan-mar mon,wed,fri", "@midnight", " 1 2 3 4 5 ",
          "\t1\t2\t3\t4\t5", "0 0 1 DEC *", "0 0 * * Sun-Sat", "59 23 31 12 7", "00 00 01 01 00", "1,2,3,4,5,6 * * * *",
          "0 0 * * 7/1", "*/1 */1 */1 */1 */1", "0 0 1 2 *", "0 0 29,30,31 2 *", "5/2 * * * *", "1-1 * * * *"]:
    ok(["check", e], "ok")

# ---- error messages --------------------------------------------------------------------------
for e, got in [("", 0), ("   ", 0), ("* * * *", 4), ("* * * * * *", 6), ("1 2 3", 3), ("@hourly extra", 2), ("@hourly @daily", 2)]:
    err(["check", e], "cron: expected 5 fields, got %d" % got)
err(["next", "* * * *", F, "2024-01-01T00:00"], "cron: expected 5 fields, got 4")
for e, field, item in [
    ("60 * * * *", "minute", "60"), ("* 24 * * *", "hour", "24"), ("* * 0 * *", "day-of-month", "0"),
    ("* * 32 * *", "day-of-month", "32"), ("* * * 13 *", "month", "13"), ("* * * 0 *", "month", "0"),
    ("* * * * 8", "day-of-week", "8"), ("*/0 * * * *", "minute", "*/0"), ("5-3 * * * *", "minute", "5-3"),
    ("1,,2 * * * *", "minute", ""), ("1, * * * *", "minute", ""), (",1 * * * *", "minute", ""), ("a * * * *", "minute", "a"),
    ("* * * foo *", "month", "foo"), ("* * * * FRI-MON", "day-of-week", "FRI-MON"), ("* * * JANUARY *", "month", "JANUARY"),
    ("* * * * Sunday", "day-of-week", "Sunday"), ("* MON * * *", "hour", "MON"), ("jan * * * *", "minute", "jan"),
    ("* * jan * *", "day-of-month", "jan"), ("1-2-3 * * * *", "minute", "1-2-3"), ("1/2/3 * * * *", "minute", "1/2/3"),
    ("*/ * * * *", "minute", "*/"), ("+5 * * * *", "minute", "+5"), ("-1 * * * *", "minute", "-1"), ("*-5 * * * *", "minute", "*-5"),
    ("1- * * * *", "minute", "1-"), ("1--2 * * * *", "minute", "1--2"), ("* * * * SAT-SUN", "day-of-week", "SAT-SUN"),
    ("* * * mar/feb *", "month", "mar/feb"), ("*/-1 * * * *", "minute", "*/-1"), ("*/x * * * *", "minute", "*/x"),
    ("*/1.5 * * * *", "minute", "*/1.5"), ("1 2 3 4 5/0", "day-of-week", "5/0"), ("1 2 3 4 */MON", "day-of-week", "*/MON"),
    ("60 25 * * *", "minute", "60"), ("0 25 32 * *", "hour", "25"), ("0 0 1,32 * *", "day-of-month", "32"),
    ("0-60 * * * *", "minute", "0-60"), ("* * * 1-13 *", "month", "1-13"), ("* * * * 0-8", "day-of-week", "0-8"),
    ("5, * * * *", "minute", ""), ("0 0 * * 1,,2", "day-of-week", ""), ("1 2 3 4 ", None, None),
    ("* * * mon *", "month", "mon"), ("1 2 3 4 ٥", "day-of-week", "٥"), ("* * * * 1 2", None, None),
]:
    if field is None:
        continue
    err(["check", e], 'cron: invalid %s "%s"' % (field, item))
err(["next", "60 * * * *", F, "2024-01-01T00:00"], 'cron: invalid minute "60"')
err(["matches", "* * * * x", "2024-01-01T00:00"], 'cron: invalid day-of-week "x"')
for tok in ["@Daily", "@reboot", "@", "@@daily", "@daily "[:-1] + "x"]:
    err(["check", tok], 'cron: unknown macro "%s"' % tok)
err(["check", "  @weekl  "], 'cron: unknown macro "@weekl"')
for ts in ["2024-02-30T00:00", "2024-01-01 00:00", "2024-01-01T24:00", "2024-1-1T00:00", "2024-01-01T00:00:60",
           "2024-01-01T00", "２０２４-01-01T00:00", "2023-02-29T00:00", "2024-13-01T00:00", "2024-00-10T00:00",
           "2024-01-01T00:60", "0000-01-01T00:00", "2024-01-01T00:00Z", "2024-01-01T00:00:5", "", "now", " 2024-01-01T00:00",
           "2024-01-01t00:00"]:
    err(["next", "* * * * *", F, ts], 'cron: invalid timestamp "%s"' % ts)
    err(["matches", "* * * * *", ts], 'cron: invalid timestamp "%s"' % ts)
err(["matches", "60 * * * *", "bad"], 'cron: invalid timestamp "bad"')
err(["next", "60 * * * *", F, "bad"], 'cron: invalid timestamp "bad"')
err(["next", "60 * * * *", F, "2024-01-01T00:00", C, "0"], 'cron: invalid count "0"')
for c in ["0", "1001", "-1", "abc", "", "1.5", "+3", " 3", "3 ", "1e2", "99999999999999999999"]:
    err(["next", "* * * * *", F, "2024-01-01T00:00", C, c], 'cron: invalid count "%s"' % c)
err(["next", "* * * * *", C, "x", F, "bad"], 'cron: invalid timestamp "bad"')
nxt("* * * * *", "2024-01-01T00:00", 2, "2024-01-01 00:01", "2024-01-01 00:02")
ok(["next", "* * * * *", C, "002", F, "2024-01-01T00:00"], "2024-01-01 00:01", "2024-01-01 00:02")
for args in [[], ["bogus"], ["next"], ["next", "* * * * *"], ["next", "* * * * *", F], ["next", F, "2024-01-01T00:00"],
             ["next", "* * * * *", F, "2024-01-01T00:00", F, "2024-01-01T00:00"],
             ["next", "* * * * *", F, "2024-01-01T00:00", C, "1", C, "2"],
             ["next", "* * * * *", F, "2024-01-01T00:00", "--bogus", "1"],
             ["next", "* * * * *", "x", F, "2024-01-01T00:00"],
             ["next", "* * * * *", "--from=2024-01-01T00:00"],
             ["next", "* * * * *", F, "2024-01-01T00:00", C],
             ["check"], ["check", "* * * * *", "extra"], ["matches", "* * * * *"], ["matches", "* * * * *", "2024-01-01T00:00", "x"],
             ["NEXT", "* * * * *", F, "2024-01-01T00:00"], ["next", "* * * * *", "-f", "2024-01-01T00:00"],
             ["check", "* * * * *", "--from", "2024-01-01T00:00"], ["-h"], ["--help"]]:
    err(args, USAGE)

# ---- ground truth for random expressions -------------------------------------------------------
NAMES_M = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
NAMES_D = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]


def gen_field(rng, lo, hi, names, nameoff):
    items, vals = [], set()
    starred = False
    for k in range(rng.randint(1, 3)):
        kind = rng.choice(["star", "val", "range", "step", "rstep", "vstep"])

        def lit(v):
            if names and rng.random() < 0.4:
                s = names[v - nameoff] if 0 <= v - nameoff < len(names) else str(v)
                return rng.choice([s, s.upper(), s.capitalize()])
            return ("%0" + str(rng.choice([1, 1, 2])) + "d") % v
        if kind == "star":
            items.append("*")
            vals |= set(range(lo, hi + 1))
            starred = starred or k == 0
        elif kind == "val":
            v = rng.randint(lo, hi)
            items.append(lit(v))
            vals.add(v)
        elif kind == "range":
            a = rng.randint(lo, hi)
            b = rng.randint(a, hi)
            items.append(lit(a) + "-" + lit(b))
            vals |= set(range(a, b + 1))
        elif kind == "step":
            s = rng.randint(1, max(1, (hi - lo) // 2 + 1))
            items.append("*/%d" % s)
            vals |= set(range(lo, hi + 1, s))
            starred = starred or k == 0
        elif kind == "rstep":
            a = rng.randint(lo, hi)
            b = rng.randint(a, hi)
            s = rng.randint(1, 7)
            items.append("%s-%s/%d" % (lit(a), lit(b), s))
            vals |= set(range(a, b + 1, s))
        else:
            a = rng.randint(lo, hi)
            s = rng.randint(1, 20)
            items.append("%s/%d" % (lit(a), s))
            vals |= set(range(a, hi + 1, s))
    return ",".join(items), vals, starred


def truth_next(sets, dom_star, dow_star, start, count):
    mins, hours, doms, months, dows = sets
    out = []
    d = start.date()
    while d.year <= 2200 and len(out) < count:
        dom_hit = d.day in doms
        dow_hit = ((d.weekday() + 1) % 7) in dows
        day = (dom_hit or dow_hit) if (not dom_star and not dow_star) else (dom_hit and dow_hit)
        if d.month in months and day:
            for h in sorted(hours):
                for m in sorted(mins):
                    t = datetime(d.year, d.month, d.day, h, m)
                    if t > start:
                        out.append(t)
        d += timedelta(days=1)
    return out[:count]


rng = random.Random(20240229)
made = 0
while made < 140:
    fs = [gen_field(rng, 0, 59, None, 0), gen_field(rng, 0, 23, None, 0), gen_field(rng, 1, 31, None, 0),
          gen_field(rng, 1, 12, NAMES_M, 1), gen_field(rng, 0, 7, NAMES_D, 0)]
    expr = rng.choice([" ", "  ", "\t"]).join(f[0] for f in fs)
    sets = [fs[0][1], fs[1][1], fs[2][1], fs[3][1], {v % 7 for v in fs[4][1]}]
    start = datetime(rng.choice([1999, 2000, 2023, 2024, 2096, 2100]), rng.randint(1, 12), rng.randint(1, 28),
                     rng.randint(0, 23), rng.randint(0, 59), rng.choice([0, 0, 17]))
    count = rng.randint(1, 8)
    want = truth_next(sets, fs[2][2], fs[4][2], start, count)
    if len(want) < count:
        continue
    made += 1
    ts = start.strftime("%Y-%m-%dT%H:%M:%S") if start.second or rng.random() < 0.5 else start.strftime("%Y-%m-%dT%H:%M")
    ok(["next", expr, F, ts, C, str(count)], *[t.strftime("%Y-%m-%d %H:%M") for t in want])
    # matches on a fire time and one minute before it
    ok(["matches", expr, want[0].strftime("%Y-%m-%dT%H:%M:") + "59"], "yes")
    prev = want[0] - timedelta(minutes=1)
    pv = "yes" if truth_next(sets, fs[2][2], fs[4][2], prev - timedelta(minutes=1), 1) == [prev] else "no"
    ok(["matches", expr, prev.strftime("%Y-%m-%dT%H:%M")], pv)

big = ["next", "* * * * *", F, "2024-01-01T00:00", C, "1000"]
start = datetime(2024, 1, 1)
cases.append((big, "".join((start + timedelta(minutes=i + 1)).strftime("%Y-%m-%d %H:%M\n") for i in range(1000)), "", 0))
big2 = ["next", "*/7 3,15 * 2,8 mon-wed", F, "2024-01-01T00:00", C, "1000"]
mins = set(range(0, 60, 7))
cases.append((big2, None, "", 0))  # checked by shape below

# ---- run ------------------------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    if not os.path.exists(os.path.join(work, "cron.py")):
        print("FAIL: cron.py is missing")
        sys.exit(1)

    def run(case):
        args, out, errmsg, code = case
        try:
            r = subprocess.run(["python3", "cron.py"] + args, cwd=work, capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return "timed out: %r" % (args[:3],)
        so, se = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
        if out is None:  # the 1000-line weekday query: shape check
            lines = so.splitlines()
            if r.returncode != 0 or len(lines) != 1000 or lines != sorted(set(lines)):
                return "bad 1000-line output for %r" % (args[1],)
            for l in lines:
                d = datetime.strptime(l, "%Y-%m-%d %H:%M")
                if not (d.minute % 7 == 0 and d.hour in (3, 15) and d.month in (2, 8) and d.weekday() in (0, 1, 2)):
                    return "line %r does not match %r" % (l, args[1])
            return None
        if r.returncode != code or so != out or se != errmsg:
            return "args %r: got exit %d stdout %r stderr %r; want exit %d stdout %r stderr %r" % (
                args, r.returncode, so[:200], se[:200], code, out[:200], errmsg[:200])
        return None

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(run, cases))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
bad = [r for r in results if r]
if bad:
    print("FAIL: %d of %d conformance cases failed; first: %s" % (len(bad), len(results), bad[0]))
    for b in bad[1:4]:
        print("  also: " + b)
    sys.exit(1)
print("%d cases" % len(results))
print("PASS")
