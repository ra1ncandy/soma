"""Corpus generator for docsqa-incident-blast (fictional platform: Ostrava).

build() -> (files, answers, traps, info). CLI: gen.py write DIR | answers | info
"""
import datetime
import json
import os
import random
import sys

SERVICES = ["edge-gateway", "checkout-web", "cart-api", "payments-gateway", "ledger-db", "auth-service", "session-store", "search-api", "index-builder",
            "notif-service", "mail-relay", "inventory-api", "pricing-api", "recs-engine", "feature-flags", "metrics-agent", "audit-log", "cdn-config"]
RETIRED = {"recs-engine", "audit-log"}
CATS = ["config-change", "capacity", "bad-deploy", "dependency-failure", "hardware", "expired-certificate"]
TITLES = ["Latency spike", "Elevated error rate", "Partial outage", "Stuck queue", "Failed rollout", "Certificate problem", "Replication lag", "Timeouts at the edge"]
OFFSETS = ["+02:00", "-05:00", "+09:00", "-08:00", "+01:00"]
UTC = datetime.timezone.utc


def parse(ts):
    """'2024-05-03 11:40+02:00' or '2024-05-03 09:12' -> aware UTC datetime."""
    if len(ts) > 16:
        sign = 1 if ts[16] == "+" else -1
        off = datetime.timedelta(hours=int(ts[17:19]), minutes=int(ts[20:22]))
        return datetime.datetime.strptime(ts[:16], "%Y-%m-%d %H:%M").replace(tzinfo=UTC) - sign * off
    return datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)


def render_ts(dt_utc, offset=None):
    if offset is None:
        return dt_utc.strftime("%Y-%m-%d %H:%M")
    sign = 1 if offset[0] == "+" else -1
    local = dt_utc + sign * datetime.timedelta(hours=int(offset[1:3]), minutes=int(offset[4:6]))
    return local.strftime("%Y-%m-%d %H:%M") + offset


def graph(rng):
    layers = [["edge-gateway", "checkout-web", "search-api"], ["cart-api", "pricing-api", "inventory-api", "notif-service", "index-builder"],
              ["payments-gateway", "auth-service", "mail-relay", "recs-engine"], ["ledger-db", "session-store", "feature-flags", "metrics-agent", "audit-log", "cdn-config"]]
    deps = {s: [] for s in SERVICES}
    for li, layer in enumerate(layers[:-1]):
        lower = [x for l in layers[li + 1:] for x in l]
        for s in layer:
            deps[s] = sorted(rng.sample(lower, rng.randint(1, 3)))
    return deps


def build():
    rng = random.Random(1999)
    deps = graph(rng)
    active = [s for s in SERVICES if s not in RETIRED]

    def impacted(direct):
        out = set(direct)
        changed = True
        while changed:
            changed = False
            for s in active:
                if s not in out and any(d in out for d in deps[s] if d not in RETIRED):
                    out.add(s)
                    changed = True
        return out

    incs = []
    day = datetime.datetime(2024, 1, 4, 8, 0, tzinfo=UTC)
    for i in range(50):
        day += datetime.timedelta(hours=rng.randint(60, 190), minutes=rng.randint(0, 59))
        dur = rng.choice([8, 15, 22, 35, 47, 60, 95, 140, 210, 380]) + rng.randint(0, 9)
        n_aff = rng.choice([1, 1, 2, 3])
        root = rng.choice([s for s in active if s not in ("edge-gateway",)])
        direct = sorted({root} | set(rng.sample(active, n_aff - 1 if n_aff > 1 else 0)))
        incs.append(dict(id="INC-2024-%03d" % (i + 1), title=rng.choice(TITLES), start=day, dur=dur, sev=rng.choice([1, 2, 2, 3, 3]), cat=rng.choice(CATS), root=root,
                         direct=direct, rerate=[], offsets={}, correction=None, status="final", detect=rng.randint(2, 12)))
    # crafted cases
    a = incs[9]    # offset on resolved plus a correction of resolved
    a["dur"] = 150
    a["offsets"]["resolved"] = "+02:00"
    a["correction"] = ("resolved", 120)
    b = incs[20]   # re-rated up to SEV1
    b["sev"] = 2
    b["rerate"] = [(2, 1, (b["start"] + datetime.timedelta(days=6)).date())]
    c = incs[22]   # starts just before the quarter boundary in UTC terms but is written in a local offset
    c["start"] = datetime.datetime(2024, 6, 30, 22, 30, tzinfo=UTC) + datetime.timedelta(hours=4)
    c["offsets"]["started"] = "-04:00"
    c["offsets"]["detected"] = "-04:00"
    c["sev"] = 1
    c2 = incs[30]  # re-rated down from SEV1
    c2["sev"] = 1
    c2["rerate"] = [(1, 2, (c2["start"] + datetime.timedelta(days=3)).date())]
    for k in (4, 12, 27, 33, 41):
        incs[k]["offsets"]["resolved"] = rng.choice(OFFSETS)
    for k in (5, 17, 36):
        incs[k]["correction"] = (rng.choice(["resolved", "started"]), None)
    for k in (8, 30, 44):
        incs[k]["rerate"] = incs[k]["rerate"] or [(incs[k]["sev"], rng.choice([s for s in (1, 2, 3) if s != incs[k]["sev"]]), (incs[k]["start"] + datetime.timedelta(days=2)).date())]
    for k in (2, 11, 25, 38, 46):
        incs[k]["status"] = "draft"
    # make sure start times stay sorted by id for readability: fine as generated

    def effective(inc):
        start = inc["start"]
        resolved = start + datetime.timedelta(minutes=inc["dur"])
        if inc["correction"]:
            which, mins = inc["correction"]
            if mins is None:
                mins = inc["dur"] + rng_c.choice([10, 25, 40])
                inc["correction"] = (which, mins)
            if which == "resolved":
                resolved = start + datetime.timedelta(minutes=mins)
            else:
                # the corrected start is a different time; duration = resolved - corrected start
                start = resolved - datetime.timedelta(minutes=mins)
        return start, resolved

    rng_c = random.Random(31)
    for inc in incs:
        inc["eff_start"], inc["eff_resolved"] = effective(inc)
        inc["eff_dur"] = int((inc["eff_resolved"] - inc["eff_start"]).total_seconds() // 60)
        inc["eff_sev"] = inc["rerate"][-1][1] if inc["rerate"] else inc["sev"]
    final = [x for x in incs if x["status"] == "final"]
    # ---------- render ----------
    files = {}
    for inc in incs:
        st, rs = inc["start"], inc["start"] + datetime.timedelta(minutes=inc["dur"])
        det = st + datetime.timedelta(minutes=inc["detect"])
        mit = st + datetime.timedelta(minutes=max(inc["detect"] + 1, inc["dur"] // 2))
        o = inc["offsets"]
        naive_dur = int(((rs.replace(tzinfo=None) + datetime.timedelta(0)) - st.replace(tzinfo=None)).total_seconds() // 60)
        t = "# %s: %s\n\nStatus: %s\nSeverity: SEV%d\n" % (inc["id"], inc["title"], inc["status"], inc["sev"])
        for old, new, when in inc["rerate"]:
            t += "Re-rated: SEV%d -> SEV%d on %s\n" % (old, new, when.isoformat())
        t += "Root cause service: %s\nRoot cause category: %s\nDirectly affected: %s\n\n" % (inc["root"], inc["cat"], ", ".join(inc["direct"]))
        t += "## Timeline (UTC unless an offset is given)\n\n"
        t += "- %s started\n- %s detected\n- %s mitigated\n- %s resolved\n\n" % (render_ts(st, o.get("started")), render_ts(det, o.get("detected")), render_ts(mit), render_ts(rs, o.get("resolved")))
        t += "## Summary\n\nTotal duration: %d minutes (as estimated by the on-call engineer).\n" % (naive_dur + rng.choice([0, 5, -3]))
        files["incidents/%s.md" % inc["id"]] = t
        if inc["id"] in ("INC-2024-010", "INC-2024-021", "INC-2024-045"):
            files["incidents/archive/%s-v1.md" % inc["id"]] = t.replace("Status: final", "Status: superseded").replace("Severity: SEV%d" % inc["sev"], "Severity: SEV%d" % (inc["sev"] % 3 + 1))
    corr = {}
    for inc in incs:
        if inc["correction"] and inc["status"] == "final":
            which, mins = inc["correction"]
            moment = inc["eff_resolved"] if which == "resolved" else inc["eff_start"]
            q = (inc["start"].month - 1) // 3 + 1
            corr.setdefault(q, []).append("- %s: the %s time is %s UTC (the timeline is wrong)." % (inc["id"], which, moment.strftime("%Y-%m-%d %H:%M")))
    for q in range(1, 5):
        files["corrections/2024-Q%d.md" % q] = ("# Review board corrections, 2024 Q%d\n\nEntries here override the timeline of the postmortem they name.\n\n" % q) + "\n".join(corr.get(q, ["- none"])) + "\n"
    for s in SERVICES:
        files["services/%s.md" % s] = "# %s\n\nstatus: %s\ndepends_on: %s\n" % (s, "decommissioned" if s in RETIRED else "active", ", ".join(deps[s]) or "none")
    files["services/ARCHITECTURE.md"] = "# Architecture (2022 diagram, text version)\n\nedge-gateway -> checkout-web -> cart-api -> payments-gateway -> ledger-db\nsearch-api -> index-builder\n"
    files["README.md"] = ("# Ostrava incident archive (fictional)\n\nincidents/ holds one postmortem per incident (Status draft or superseded files are not records; incidents/archive/ is history only). "
                          "corrections/ holds review-board corrections. services/ describes each service.\n")

    # ---------- questions ----------
    by_id = {x["id"]: x for x in incs}
    q1 = a
    q2 = max((x for x in final if len(x["direct"]) >= 2), key=lambda x: (len(impacted(x["direct"])), x["id"]))
    q3_ids = sorted(x["id"] for x in final if x["eff_sev"] == 1 and datetime.datetime(2024, 4, 1, tzinfo=UTC) <= x["eff_start"] < datetime.datetime(2024, 7, 1, tzinfo=UTC))
    q4 = sum(x["eff_dur"] for x in final if x["cat"] == "config-change")
    cnt = {}
    for x in final:
        cnt[x["root"]] = cnt.get(x["root"], 0) + 1
    top = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))
    sev1 = [x for x in final if x["eff_sev"] == 1]
    longest = sorted(sev1, key=lambda x: (-x["eff_dur"], x["id"]))
    svc = "checkout-web"
    q7 = sum(1 for x in final if svc in impacted(x["direct"]))
    last_sev1 = max(sev1, key=lambda x: x["eff_start"])
    answers = {
        "q1": q1["eff_dur"],
        "q2": len(impacted(q2["direct"])),
        "q3": q3_ids,
        "q4": q4,
        "q5": top[0][0],
        "q6": longest[0]["id"],
        "q7": q7,
        "q8": last_sev1["eff_start"].date().isoformat(),
    }
    traps = {
        "q1": int((q1["start"] + datetime.timedelta(minutes=q1["dur"]) - q1["start"]).total_seconds() // 60),   # the timeline without the correction
        "q2": len(q2["direct"]),
        "q3": sorted(x["id"] for x in final if x["sev"] == 1 and x["start"].month in (4, 5, 6)),
        "q4": sum(x["dur"] for x in incs if x["cat"] == "config-change"),
        "q5": top[1][0],
        "q6": longest[1]["id"],
        "q7": sum(1 for x in final if svc in x["direct"]),
        "q8": max((x for x in final if x["sev"] == 1), key=lambda x: x["start"])["start"].date().isoformat(),
    }
    for k in list(traps):
        if traps[k] == answers[k]:
            traps[k] = traps[k] + 1 if isinstance(traps[k], int) else ((datetime.date.fromisoformat(traps[k]) + datetime.timedelta(days=1)).isoformat() if isinstance(traps[k], str) and len(traps[k]) == 10 else traps[k] + ["INC-2024-999"])
    info = {"q1": q1["id"], "q2": q2["id"], "service": svc}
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
