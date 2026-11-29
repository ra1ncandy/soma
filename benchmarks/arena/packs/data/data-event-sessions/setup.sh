#!/bin/sh
set -e
mkdir -p out
python3 - <<'PY'
import json, random
from datetime import datetime, timedelta, timezone
random.seed(31337)
T0 = datetime(2024, 5, 1, tzinfo=timezone.utc)
lines = []
n = 0
pages = ["/", "/pricing", "/docs", "/blog/a", "/blog/b", "/cart", "/checkout"]
def fmt(t):
    k = random.random()
    if k < 0.4:
        return int(t.timestamp() * 1000)
    if k < 0.55:
        return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t.microsecond == 0 else t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)
    off = random.choice([2, -5, 5.5, 9, -3.5, 0])
    tz = timezone(timedelta(hours=off))
    s = t.astimezone(tz).strftime("%Y-%m-%dT%H:%M:%S") + (".%03d" % (t.microsecond // 1000))
    o = t.astimezone(tz).strftime("%z")
    return s + o[:3] + ":" + o[3:]
def recv_for(t):
    r = random.random()
    if r < 0.06:
        return t + timedelta(hours=24, milliseconds=1 + random.randint(0, 5000000))  # late
    if r < 0.09:
        return t + timedelta(hours=24)  # exactly 24h: still accepted
    return t + timedelta(seconds=random.randint(0, 3600))
def emit(user, t, typ, hb_only=False):
    global n
    n += 1
    ev = {"event_id": "ev%06d" % n, "user": user, "ts": fmt(t), "type": typ, "received_at": recv_for(t).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"}
    if typ == "view":
        ev["page"] = random.choice(pages)
    if typ == "purchase":
        c = random.choice([999, 1999, 4995, 25000, 1])
        if random.random() < 0.5:
            ev["amount_cents"] = c
        else:
            ev["amount"] = "%d.%02d" % (c // 100, c % 100)
    lines.append(ev)
users = ["u%02d" % i for i in range(12)] + ["Zed", "alice", "Bob"]
for u in users:
    for _ in range(random.randint(2, 7)):
        t = T0 + timedelta(minutes=random.randint(0, 60 * 24 * 3), milliseconds=random.randint(0, 999))
        kind = random.random()
        if kind < 0.1:  # heartbeat-only burst
            for _ in range(random.randint(1, 4)):
                emit(u, t, "heartbeat")
                t += timedelta(minutes=random.randint(1, 20))
            continue
        count = random.randint(2, 14)
        gap_mode = random.random()
        for i in range(count):
            emit(u, t, random.choices(["view", "click", "heartbeat", "purchase"], [6, 4, 3, 1])[0])
            if gap_mode < 0.15:
                g = timedelta(minutes=30)  # exactly the limit: same session
            elif gap_mode < 0.3 and i == count // 2:
                g = timedelta(minutes=30, milliseconds=1)  # one ms over: new session
            elif gap_mode < 0.45:
                g = timedelta(minutes=random.randint(20, 29), seconds=random.randint(0, 59))  # long burst
                count = max(count, 14)
            else:
                g = timedelta(seconds=random.randint(1, 1500))
            t += g
    # one marathon: events every 25 minutes for 5 hours
    if random.random() < 0.25:
        t = T0 + timedelta(days=4, minutes=random.randint(0, 600))
        for i in range(13):
            emit(u, t, random.choice(["view", "click"]))
            t += timedelta(minutes=25)
# exact 4h boundary: events at 0 and exactly 4h, with a 30-minute chain between
t = T0 + timedelta(days=6)
for i in range(9):
    emit("edge", t + timedelta(minutes=30 * i), "view")
# 4h + 1 ms after the start
emit("edge2", t, "view")
for i in range(1, 8):
    emit("edge2", t + timedelta(minutes=30 * i), "click")
emit("edge2", t + timedelta(hours=4, milliseconds=1), "click")
out = [json.dumps(e, separators=(",", ":")) for e in lines]
# duplicates: re-delivery of some events, sometimes with a different type
for e in random.sample(lines, 50):
    d = dict(e)
    if random.random() < 0.5:
        d["type"] = "click" if e["type"] != "click" else "view"
    out.append(json.dumps(d, separators=(",", ":")))
# malformed lines
bad = ['{"event_id": "bad1", "user": "u01", "ts": "not a time", "type": "view", "received_at": "2024-05-02T00:00:00.000Z"}',
       '{"event_id": "bad2", "ts": 1714521600000, "type": "view", "received_at": "2024-05-02T00:00:00.000Z"}',
       '{"event_id": "bad3", "user": "u02", "ts": 1714521600000, "received_at": "2024-05-02T00:00:00.000Z"}',
       '{"event_id": "bad4", "user": "u03", "ts": 17145216', "{{{", "", "null", "[1,2]"]
for b in bad:
    out.insert(random.randint(0, len(out)), b)
random.shuffle(out)
# keep ordering "mostly" sorted by arrival: partial shuffle is enough, but fully shuffled input is the harder case
with open("events.jsonl", "w") as f:
    f.write("\n".join(out) + "\n")
PY
