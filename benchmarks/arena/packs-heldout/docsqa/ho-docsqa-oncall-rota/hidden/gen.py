"""Corpus and oracle for ho-docsqa-oncall-rota.

usage: python3 gen.py write <dir>        write the corpus into <dir>
       python3 gen.py answers [variant]  print answers.json (variant: a deliberately wrong reading)
"""
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

EPOCH = date(2025, 1, 6)
CHANGE_FROM = date(2025, 3, 24)  # shifts starting on or after this date begin at 08:00 UTC
END = date(2025, 7, 7)

MEMBERS = [
    # order, name, joined, ineligible start-date ranges [from, until) as ISO strings (None = open)
    (1, "Aoife Brennan", date(2024, 6, 3), []),
    (2, "Tomasz Wrona", date(2024, 6, 3), [(date(2025, 2, 3), date(2025, 2, 24))]),
    (3, "Priya Nair", date(2024, 9, 16), [(date(2025, 4, 14), None)]),
    (4, "Mateo Silva", date(2024, 9, 16), [(date(2025, 3, 10), None)]),
    (5, "Hanna Lindqvist", date(2024, 11, 4), []),
    (6, "Kofi Mensah", date(2025, 2, 17), []),
]
NOTES = {
    "Tomasz Wrona": "Parental leave: takes no shifts that start from 2025-02-03 until he is back; he takes shifts again from the one starting on 2025-02-24.",
    "Priya Nair": "Moves to the data platform team: takes no shifts that start on or after 2025-04-14.",
    "Mateo Silva": "Left the company on 2025-03-10 and is no longer in the rotation for shifts starting on or after that date.",
    "Kofi Mensah": "Joined the rotation on 2025-02-17 (first eligible for a shift starting on that date).",
}

# id, requested_by, cover, from, until, status, approved   (times are local: "YYYY-MM-DD HH:MM", offset hours)
OVERRIDES = [
    ("OV-101", "Priya Nair", "Aoife Brennan", ("2025-02-18 20:00", 1), ("2025-02-19 08:00", 1), "Approved", ("2025-02-14 23:30", -5), "Dentist and a school trip."),
    ("OV-102", "Priya Nair", "Hanna Lindqvist", ("2025-02-19 05:00", 0), ("2025-02-19 12:00", 0), "Approved", ("2025-02-15 02:00", 0), "Early morning release window."),
    ("OV-103", "Aoife Brennan", "Kofi Mensah", ("2025-03-04 09:00", 0), ("2025-03-06 09:00", 0), "Pending", None, "Conference."),
    ("OV-104", "Hanna Lindqvist", "Aoife Brennan", ("2025-03-05 00:00", 0), ("2025-03-05 12:00", 0), "Rejected", None, "Rejected: overlaps the release freeze."),
    ("OV-105", "Kofi Mensah", "Hanna Lindqvist", ("2025-03-14 18:00", 0), ("2025-03-15 06:00", 0), "Withdrawn", None, "Not needed any more."),
    ("OV-106", "Hanna Lindqvist", "Hanna Lindqvist", ("2025-03-04 10:00", 0), ("2025-03-05 10:00", 0), "Approved", ("2025-03-01 12:00", 0), "Filed by mistake as a cover for herself."),
    ("OV-107", "Aoife Brennan", "Kofi Mensah", ("2025-03-23 22:00", -5), ("2025-03-24 12:00", 4), "Approved", ("2025-03-18 10:00", 0), "Flight home from the Toronto office."),
    ("OV-108", "Priya Nair", "Hanna Lindqvist", ("2025-03-31 18:00", 0), ("2025-03-31 22:00", 0), "Approved", ("2025-03-25 15:00", 0), "Offsite."),
    ("OV-109", "Kofi Mensah", "Priya Nair", ("2025-03-12 14:00", 1), ("2025-03-13 02:00", 1), "Approved", ("2025-03-06 08:00", 0), "Priya takes an evening."),
    ("OV-110", "Aoife Brennan", "Kofi Mensah", ("2025-04-09 23:00", -7), ("2025-04-10 20:00", 0), "Approved", ("2025-04-01 09:00", 0), "Aoife is travelling."),
    ("OV-111", "Hanna Lindqvist", "Kofi Mensah", ("2025-04-08 00:00", 0), ("2025-04-08 12:00", 0), "Rejected", None, "Rejected: no reason given."),
    ("OV-112", "Mateo Silva", "Hanna Lindqvist", ("2025-02-26 08:00", 0), ("2025-02-27 08:00", 0), "Approved", ("2025-01-20 23:30", -8), "Covering a Thursday."),
    ("OV-113", "Mateo Silva", "Kofi Mensah", ("2025-02-25 20:00", 0), ("2025-02-28 08:00", 0), "Approved", ("2025-02-05 11:00", 0), "Wider cover for the trade fair."),
]
# amendments: id, amends, new until (or None), status, approved
AMENDMENTS = [
    ("OV-108-A1", "OV-108", ("2025-04-02 06:00", 0), "Approved", ("2025-03-28 09:00", 0)),
    ("OV-110-A1", "OV-110", ("2025-04-12 20:00", 0), "Rejected", None),
]


def utc(local, off):
    dt = datetime.strptime(local, "%Y-%m-%d %H:%M")
    return (dt - timedelta(hours=off)).replace(tzinfo=timezone.utc)


def fmt_off(off):
    return "UTC%s%02d:00" % ("+" if off >= 0 else "-", abs(off))


def fmt_time(t):
    return "%s (%s)" % (t[0], fmt_off(t[1]))


def eligible(m, d):
    _, _, joined, ranges = m
    if d < joined:
        return False
    return not any(a <= d and (b is None or d < b) for a, b in ranges)


def shifts(handoff_change=True):
    out = []
    d = EPOCH
    while d < END:
        h = 8 if (handoff_change and d >= CHANGE_FROM) else 9
        out.append((d, datetime(d.year, d.month, d.day, h, tzinfo=timezone.utc)))
        d += timedelta(days=7)
    return out


def holders(handoff_change=True, pointer="next"):
    sh = shifts(handoff_change)
    res = []
    prev = None
    for k, (d, _) in enumerate(sh):
        if pointer == "mod":
            res.append(MEMBERS[k % len(MEMBERS)][1])
            continue
        if prev is None:
            cur = MEMBERS[0]
        else:
            n = len(MEMBERS)
            cur = None
            for i in range(1, n + 1):
                cand = MEMBERS[(prev[0] - 1 + i) % n]
                if eligible(cand, d):
                    cur = cand
                    break
        res.append(cur[1])
        prev = cur
    return sh, res


def effective_overrides(use_amend=True, status_filter=True):
    ovs = {}
    for oid, req, cover, f, u, st, ap, _ in OVERRIDES:
        if status_filter and st != "Approved":
            continue
        ovs[oid] = {"id": oid, "cover": cover, "from": utc(*f), "until": utc(*u),
                    "approved": utc(*ap) if ap else datetime(2025, 1, 1, tzinfo=timezone.utc), "approved_text": ap[0] if ap else "2025-01-01 00:00"}
    if use_amend:
        for aid, target, u, st, ap in AMENDMENTS:
            if st == "Approved" and target in ovs:
                ovs[target]["until"] = utc(*u)
    return ovs


def timeline(variant=None):
    hc = variant != "handoff"
    sh, hold = holders(hc, "mod" if variant == "mod" else "next")
    ovs = effective_overrides(use_amend=(variant != "noamend"), status_filter=(variant != "allstatus"))
    bounds = set(s[1] for s in sh)
    for o in ovs.values():
        bounds.add(o["from"])
        bounds.add(o["until"])
    bounds = sorted(bounds)
    segs = []
    for i, b in enumerate(bounds[:-1]):
        # base
        k = max(j for j, s in enumerate(sh) if s[1] <= b) if b >= sh[0][1] else None
        base = hold[k] if k is not None else None
        win = None
        for o in ovs.values():
            if o["from"] <= b < o["until"]:
                key = o["approved_text"] if variant == "textual" else o["approved"]
                if win is None or key > (win[1]):
                    win = (o, key)
        segs.append((b, bounds[i + 1], win[0]["cover"] if win else base, win[0]["id"] if win else None, base, k))
    return segs, sh, hold


def ts(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def answers(variant=None):
    segs, sh, hold = timeline(variant)

    def at(t):
        for s in segs:
            if s[0] <= t < s[1]:
                return s
        raise ValueError(t)

    z = timezone.utc
    a = {}
    a["q1"] = at(datetime(2025, 2, 19, 6, 30, tzinfo=z))[2]
    a["q2"] = at(datetime(2025, 3, 24, 8, 30, tzinfo=z))[2]
    k = at(datetime(2025, 4, 9, 12, 0, tzinfo=z))[5]
    a["q3"] = hold[k - 1]
    lo, hi = datetime(2025, 3, 1, tzinfo=z), datetime(2025, 4, 1, tzinfo=z)
    sec = sum((min(s[1], hi) - max(s[0], lo)).total_seconds() for s in segs if s[2] == "Priya Nair" and s[0] < hi and s[1] > lo)
    a["q4"] = int(round(sec / 3600))
    t0 = datetime(2025, 4, 5, tzinfo=z)
    first = None
    for s in segs:
        if s[2] == "Kofi Mensah" and s[1] > t0:
            first = max(s[0], t0)
            break
    a["q5"] = ts(first)
    a["q6"] = sorted({s[3] for s in segs if s[3] and s[2] != s[4]})
    lo, hi = datetime(2025, 2, 1, tzinfo=z), datetime(2025, 3, 1, tzinfo=z)
    a["q7"] = len({s[2] for s in segs if s[0] < hi and s[1] > lo})
    return a


def render(root):
    def w(path, text):
        p = os.path.join(root, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    w("rota/README.md", """# Platform on-call rota

This directory is the source of truth for who is on call for the platform team.

- `policy.md`: how shifts, the rotation, secondaries and overrides work, with a change log.
- `members.md`: the rotation order and each member's status.
- `overrides/`: one file per override request (and per amendment to a request).
- `printed-schedule.md`: a schedule somebody printed for the wall. Hand-maintained.
- `../notes/`: chat exports and meeting scraps. Informal.

All times are UTC unless a time carries an explicit offset.
""")
    w("rota/policy.md", """# On-call policy

## Shifts

The primary on-call role is held in weekly shifts. Shift 0 starts on Monday 2025-01-06 at 09:00 UTC.
A new shift starts every seven days, on a Monday, at the handoff time (see the change log for when
the handoff time changed). A shift lasts until the next shift starts.

## Who holds a shift (the rotation)

Members are listed with a rotation order in `members.md`. Shift 0 is held by the member with order 1.
Every later shift is held by the member who comes next in the order after the holder of the previous
shift, wrapping from the last order number back to 1, but only among the members who are *eligible*
for that shift. If the next member in order is not eligible, the one after that is tried, and so on.
Whether a member is eligible is decided by the calendar date (UTC) on which the shift starts:

- a member is not eligible before the date they joined;
- a member is not eligible for shifts starting on or after the date they left;
- a member can be ineligible for a period (leave, a move to another team), as stated in `members.md`.

The order numbers never change; people leaving do not renumber anyone.

## Secondary

The secondary for a shift is the holder (as decided by the rotation above) of the previous shift. The
first shift has no secondary. Overrides never change who the secondary is.

## Overrides

An override puts a named person in the primary role for a period instead of whoever would hold it.
Only overrides whose status is `Approved` count; `Pending`, `Rejected` and `Withdrawn` ones never do.
An override covers the period from `From` (inclusive) to `Until` (exclusive). Times in override files
are written in the local time of the requester with an explicit UTC offset; compare them as instants.
If two approved overrides cover the same moment, the one that was approved later applies at that moment
(compare the `Approved` timestamps as instants, using their UTC offsets); the other is ignored for
that moment. An amendment file (`OV-nnn-An.md`) changes the fields it lists on the override it amends,
but only when the amendment itself is `Approved`; the original approval time stays in use for
resolving clashes.

## Change log

- 2025-01-06: Rota started. Handoff Monday 09:00 UTC.
- 2025-03-03: Handoff moves to Monday 08:00 UTC for shifts that start on or after 2025-03-24. The shift
  that is running on 2025-03-24 therefore ends at 08:00 UTC that day instead of 09:00.
""")
    rows = ["| Order | Name | Joined | Status |", "| --- | --- | --- | --- |"]
    for o, name, joined, _ in MEMBERS:
        rows.append("| %d | %s | %s | %s |" % (o, name, joined.isoformat(), NOTES.get(name, "Active.")))
    w("rota/members.md", "# Rotation members\n\nOrder is the rotation order used in `policy.md`.\n\n" + "\n".join(rows) + "\n")
    # a stale printed schedule: plain cycling of the first five members, never updated
    sched = ["# Printed schedule (printed 2025-01-10)", "",
             "Put on the wall for the first half of the year. Not updated since.", "",
             "| Shift start (Mon) | Primary |", "| --- | --- |"]
    d = EPOCH
    k = 0
    while d < date(2025, 7, 1):
        sched.append("| %s | %s |" % (d.isoformat(), MEMBERS[k % 5][1]))
        d += timedelta(days=7)
        k += 1
    w("rota/printed-schedule.md", "\n".join(sched) + "\n")
    for oid, req, cover, f, u, st, ap, why in OVERRIDES:
        lines = ["# %s" % oid, "", "Requested by: %s" % req, "Cover: %s" % cover, "From: %s" % fmt_time(f),
                 "Until: %s" % fmt_time(u), "Status: %s" % st]
        if ap:
            lines.append("Approved: %s" % fmt_time(ap))
        lines += ["", why]
        w("rota/overrides/%s.md" % oid, "\n".join(lines) + "\n")
    for aid, target, u, st, ap in AMENDMENTS:
        lines = ["# %s" % aid, "", "Amends: %s" % target, "Until: %s" % fmt_time(u), "Status: %s" % st]
        if ap:
            lines.append("Approved: %s" % fmt_time(ap))
        w("rota/overrides/%s.md" % aid, "\n".join(lines) + "\n")
    w("notes/ops-chat-2025-03.md", """# ops chat, pasted March

- "is Mateo still on the rota? i keep seeing his name on the wall schedule" / "wall schedule is from January, ignore it"
- "Priya said she'll be on call the whole of the week of the 31st no matter what" / "the override file is what counts"
- "who covers the Toronto flight, Kofi?" / "yes, ask Aoife to file it, see the overrides folder"
- "handoff is 8 from the 24th, put it in your calendar"
""")


if __name__ == "__main__":
    if sys.argv[1] == "write":
        render(sys.argv[2])
    else:
        print(json.dumps(answers(sys.argv[2] if len(sys.argv) > 2 else None), indent=2))
