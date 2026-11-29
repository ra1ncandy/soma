import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

TYPES = {"view", "click", "heartbeat", "purchase"}
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def ms_of(dt):
    d = dt - EPOCH
    return (d.days * 86400 + d.seconds) * 1000 + d.microseconds // 1000


def parse_ts(v, variant=""):
    if isinstance(v, bool):
        raise ValueError
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?(Z|[+-]\d\d:\d\d)", v):
            raise ValueError
        if "nooffset" in variant:
            v = re.sub(r"(Z|[+-]\d\d:\d\d)$", "Z", v)
        return ms_of(datetime.fromisoformat(v))
    raise ValueError


def iso(ms):
    dt = EPOCH + timedelta(milliseconds=ms)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (dt.microsecond // 1000)


def compute(path, variant=""):
    seen = set()
    events = []
    rep = {"malformed": 0, "duplicates": 0, "late": 0}
    for line in open(path, encoding="utf-8"):
        if not line.strip():
            continue
        try:
            o = json.loads(line)
            if not isinstance(o, dict):
                raise ValueError
            eid, user, typ = o["event_id"], o["user"], o["type"]
            if not (isinstance(eid, str) and eid and isinstance(user, str) and user and typ in TYPES):
                raise ValueError
            ts = parse_ts(o["ts"], variant)
            rv = o["received_at"]
            if not isinstance(rv, str):
                raise ValueError
            recv = parse_ts(rv)
        except (ValueError, KeyError, TypeError):
            rep["malformed"] += 1
            continue
        if eid in seen and "nodedup" not in variant:
            rep["duplicates"] += 1
            continue
        seen.add(eid)
        if recv - ts > 24 * 3600 * 1000:
            rep["late"] += 1
            continue
        events.append((user, ts, eid, typ, o))
    events.sort(key=lambda e: (e[0], e[1], e[2]))
    sessions = []
    cur = None
    for e in events:
        user, ts = e[0], e[1]
        new = cur is None or cur["user"] != user
        if not new:
            gap = ts - cur["last"]
            if (gap >= 1800000 if "gapge" in variant else gap > 1800000):
                new = True
            elif "nocap" not in variant and ts - cur["start"] > 4 * 3600 * 1000:
                new = True
        if new:
            cur = {"user": user, "start": ts, "last": ts, "evs": []}
            sessions.append(cur)
        cur["last"] = ts
        cur["evs"].append(e)
    out = []
    counters = {}
    dropped = 0
    for s in sessions:
        real = [e for e in s["evs"] if e[3] != "heartbeat"]
        if not real:
            dropped += 1
            continue
        counters[s["user"]] = counters.get(s["user"], 0) + 1
        rev = 0
        for e in real:
            if e[3] == "purchase":
                o = e[4]
                if "amount_cents" in o:
                    rev += o["amount_cents"]
                else:
                    rev += int(Decimal(o["amount"]) * 100)
        out.append({
            "user": s["user"],
            "session_id": "%s-%d" % (s["user"], counters[s["user"]]),
            "start": iso(s["start"]),
            "end": iso(s["last"]),
            "duration_ms": s["last"] - s["start"],
            "events": len(real),
            "heartbeats": len(s["evs"]) - len(real),
            "purchases": sum(1 for e in real if e[3] == "purchase"),
            "revenue_cents": rev,
            "pages": len({e[4]["page"] for e in real if e[3] == "view" and "page" in e[4]}),
        })
    rep["heartbeat_only_sessions_dropped"] = dropped
    rep["sessions"] = len(out)
    rep["users"] = len(counters)
    return out, rep
