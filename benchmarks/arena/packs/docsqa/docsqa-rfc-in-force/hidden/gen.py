"""Corpus generator for docsqa-rfc-in-force (fictional protocol: Tessellate Transfer Protocol).

build() -> (files, answers, traps, info). CLI: gen.py write DIR | answers | info
"""
import datetime
import json
import os
import random
import sys

PARAMS = [  # key, section, label, unit, choices
    ("frame_max", "3.1", "Maximum frame size", "octets", [4096, 8192, 16384, 24576, 32768, 65536]),
    ("window_default", "3.2", "Default flow-control window", "octets", [16384, 32768, 65535, 131072, 262144]),
    ("keepalive_secs", "3.3", "Keepalive interval", "seconds", [10, 15, 30, 45, 60, 90, 120]),
    ("max_streams", "3.4", "Maximum concurrent streams", "streams", [16, 32, 64, 100, 128, 250, 500]),
    ("header_table_size", "3.5", "Header table size", "entries", [64, 128, 256, 512, 1024]),
    ("retry_budget", "3.6", "Retry budget", "attempts", [2, 3, 4, 5, 8]),
    ("idle_timeout", "3.7", "Idle timeout", "seconds", [30, 60, 120, 300, 600]),
]
KEYS = [p[0] for p in PARAMS]
FIRST_SPEC_KEYS = KEYS[:5]
TOPICS = ["Multicast Extensions", "Telemetry Counters", "Address Registry", "Test Vectors", "Operational Notes", "Deployment Guide",
          "Name Resolution", "Tracing Hooks", "Compression Profiles", "Registry of Option Codes", "Congestion Experiments", "Interop Report"]
NAMES = ["A. Verhoeven", "M. Okafor", "L. Santini", "J. Whitcombe", "R. Tanaka", "S. Haldorsen", "P. Moreau", "D. Castellan"]


def vlabel(key):
    return next(p for p in PARAMS if p[0] == key)


def simulate(seed):
    rng = random.Random(seed)
    docs = []
    num, day = 3010, datetime.date(2012, 1, 10)

    def new(kind, **kw):
        nonlocal num, day
        num += rng.randint(3, 30)
        day += datetime.timedelta(days=rng.randint(25, 140))
        d = dict(num=num, date=day, kind=kind, obsoletes=[], updates=[], withdraws=[], params={}, category="Standards Track", title="")
        d.update(kw)
        docs.append(d)
        return d

    plan = ["spec", "upd", "upd", "upd", "wd", "info", "info", "spec", "upd", "upd", "upd", "wd", "info", "upd", "spec", "upd", "upd", "wd", "upd", "info", "info", "upd"]
    state = {}        # current values (for choosing changed values)
    cur_spec = None
    live_upd = []     # in-force updates of the current spec
    infos = []
    for step in plan:
        if step == "spec":
            keys = FIRST_SPEC_KEYS if cur_spec is None else KEYS
            params = {}
            for k in keys:
                choices = [c for c in vlabel(k)[4] if c != state.get(k)]
                params[k] = rng.choice(choices) if (k not in state or rng.random() < 0.5) else state[k]
            d = new("spec", params=params, title="Tessellate Transfer Protocol, Version %d" % (len([x for x in docs if x["kind"] == "spec"]) + 1))
            if cur_spec is not None:
                d["obsoletes"] = [cur_spec["num"]] + [u["num"] for u in live_upd]
            cur_spec, live_upd = d, []
            state = dict(params)
        elif step == "upd":
            ks = rng.sample(sorted(state), rng.randint(1, 2))
            params = {k: rng.choice([c for c in vlabel(k)[4] if c != state[k]]) for k in ks}
            d = new("update", params=params, updates=[cur_spec["num"]], title="Update to %s" % rng.choice(["Frame Handling", "Flow Control", "Stream Limits", "Timers", "Header Compression"]))
            state.update(params)
            live_upd.append(d)
        elif step == "wd" and live_upd:
            victim = rng.choice(live_upd)
            d = new("withdraw", withdraws=[victim["num"]], category="Informational", title="Withdrawal of RFC %d" % victim["num"])
            live_upd.remove(victim)
            # the state must be recomputed without the victim
            state = dict(cur_spec["params"])
            for u in live_upd:
                state.update(u["params"])
        elif step == "info":
            d = new("info", category=rng.choice(["Informational", "Informational", "Experimental"]), title=rng.choice(TOPICS))
            if infos and rng.random() < 0.4:
                d["obsoletes"] = [rng.choice(infos)["num"]]
            infos.append(d)
    return rng, docs


def in_force(docs, D):
    docs = [d for d in docs if d["date"] <= D]
    dead = set()
    for d in docs:
        dead.update(d["obsoletes"])
        dead.update(d["withdraws"])
    return [d for d in docs if d["num"] not in dead]


def build():
    seed = 1
    while True:
        rng, docs = simulate(seed)
        # errata: verified ones correct a value, reported ones are noise
        by_num = {d["num"]: d for d in docs}
        end = docs[-1]["date"]
        inf = in_force(docs, end)
        src = {}
        for k in KEYS:
            cands = [d for d in inf if k in d["params"]]
            src[k] = cands[-1] if cands else None
        withdrawn = {x for d in docs for x in d["withdraws"]}
        ok = all(src[k] for k in KEYS)
        # some parameter whose latest definition was withdrawn after a newer in-force one existed, i.e. a withdrawn update of that parameter dated after the current source
        trap_param = [k for k in KEYS if src[k] and any(k in d["params"] and d["num"] in withdrawn and d["date"] > src[k]["date"] for d in docs)]
        # a parameter whose current source is an update
        upd_src = [k for k in KEYS if src[k] and src[k]["kind"] == "update"]
        if ok and trap_param and upd_src and len(upd_src) >= 2:
            break
        seed += 1
    specs = [d for d in docs if d["kind"] == "spec"]
    # verified errata: one on the current source of the first updated parameter, one on an obsolete document; reported ones are noise
    q1 = trap_param[0] if "frame_max" not in trap_param else "frame_max"
    q1 = upd_src[0]
    erratum_target = src[q1]
    corrected = {}  # (num, key) -> corrected value
    wrong_text_value = erratum_target["params"][q1]
    right_value = rng.choice([c for c in vlabel(q1)[4] if c not in (wrong_text_value,)])
    corrected[(erratum_target["num"], q1)] = right_value
    old = specs[0]
    k_old = rng.choice(sorted(old["params"]))
    corrected[(old["num"], k_old)] = rng.choice([c for c in vlabel(k_old)[4] if c != old["params"][k_old]])
    errata_files = []
    for (n, k), v in corrected.items():
        errata_files.append((n, k, v, "Verified", by_num[n]["params"][k]))
    for i in range(4):
        d = rng.choice([x for x in docs if x["params"]])
        k = rng.choice(sorted(d["params"]))
        errata_files.append((d["num"], k, rng.choice(vlabel(k)[4]), "Reported", d["params"][k]))

    def value_of(d, k):
        return corrected.get((d["num"], k), d["params"][k])

    def state_at(D, k):
        cands = [d for d in in_force(docs, D) if k in d["params"]]
        return value_of(cands[-1], k) if cands else None

    # ---------- render ----------
    files = {}
    for d in docs:
        hdr = "Network Working Group%s%s\nRequest for Comments: %d%sTessellate WG\nCategory: %s%s%s\n" % (
            " " * 30, rng.choice(NAMES), d["num"], " " * 26, d["category"], " " * 25, d["date"].isoformat())
        if d["obsoletes"]:
            hdr += "Obsoletes: %s\n" % ", ".join(str(x) for x in d["obsoletes"])
        if d["updates"]:
            secs = ", ".join("Section " + vlabel(k)[1] for k in sorted(d["params"]))
            hdr += "Updates: %s (%s)\n" % (", ".join(str(x) for x in d["updates"]), secs)
        if d["withdraws"]:
            hdr += "Withdraws: %s\n" % ", ".join(str(x) for x in d["withdraws"])
        body = "\n    %s\n\nAbstract\n\n   %s\n\n" % (d["title"], " ".join(rng.choice(["This", "document", "describes", "the", "behaviour", "of", "endpoints", "and", "their", "peers"]) for _ in range(20)))
        if d["kind"] == "spec":
            body += "1. Introduction\n\n   This document specifies the Tessellate Transfer Protocol.\n\n3. Parameters\n\n"
            for k in d["params"]:
                _, sec, label, unit, _c = vlabel(k)
                body += "   %s  %s: %d %s.\n" % (sec, label, d["params"][k], unit)
        elif d["kind"] == "update":
            body += "1. Introduction\n\n   This document updates the parameters named below.\n\n2. Changes\n\n"
            for k in sorted(d["params"]):
                _, sec, label, unit, _c = vlabel(k)
                body += "   Section %s of RFC %d is replaced with:\n\n      %s  %s: %d %s.\n\n" % (sec, d["updates"][0], sec, label, d["params"][k], unit)
        elif d["kind"] == "withdraw":
            body += "1. Withdrawal\n\n   RFC %d is withdrawn. It was published in error; none of its changes are part of the protocol.\n" % d["withdraws"][0]
        else:
            body += "1. Introduction\n\n   This document is not part of the protocol specification itself.\n"
            if d["obsoletes"]:
                body += "\n   It replaces RFC %d.\n" % d["obsoletes"][0]
        files["rfcs/rfc%d.txt" % d["num"]] = hdr + body
    for n, k, v, status, orig in errata_files:
        sec, label, unit = vlabel(k)[1], vlabel(k)[2], vlabel(k)[3]
        files["errata/rfc%d-%s.txt" % (n, k)] = (
            "Errata for RFC %d\nStatus: %s\nSection: %s\n\nOriginal text:\n   %s: %d %s.\n\nCorrected text:\n   %s: %d %s.\n\nNotes: %s\n"
            % (n, status, sec, label, orig, unit, label, v, unit, "Confirmed by the working group chairs." if status == "Verified" else "Not reviewed."))
    # index: maintained by hand, behind
    lines = []
    for d in docs:
        status = "Current" if rng.random() < 0.8 else rng.choice(["Obsolete", "Withdrawn"])
        lines.append("%d  %s  (%s, %s)  Status: %s" % (d["num"], d["title"], d["category"], d["date"].isoformat(), status))
    files["index.txt"] = "RFC index (maintained by hand, frequently behind; do not rely on the status column)\n\n" + "\n".join(lines) + "\n"
    for i in range(18):
        k = rng.choice(KEYS)
        d = rng.choice([x for x in docs if k in x["params"]])
        files["mail/%02d-%s.txt" % (i, k.replace("_", "-"))] = "From: %s\nSubject: Re: %s\n\nAs far as I remember %s is %d since RFC %d. Not sure it still holds.\n" % (
            rng.choice(NAMES), k.replace("_", " "), k.replace("_", " "), rng.choice(vlabel(k)[4]), rng.choice(docs)["num"])
    files["README.txt"] = "Archive of the Tessellate working group (fictional): rfcs/ the published documents, errata/ submitted errata, index.txt, mail/ list traffic.\n"

    # ---------- questions ----------
    last_spec = specs[-1]
    closure, todo = set(), list(last_spec["obsoletes"])
    while todo:
        x = todo.pop()
        if x not in closure:
            closure.add(x)
            todo.extend(by_num[x]["obsoletes"])
    q5k = next(k for k in KEYS if k != q1 and src[k]["kind"] == "update") if len([k for k in upd_src if k != q1]) else upd_src[1]
    D = docs[int(len(docs) * 0.55)]["date"] + datetime.timedelta(days=1)
    q6k = rng.choice([k for k in FIRST_SPEC_KEYS if state_at(D, k) is not None])
    first_def = {}
    for d in docs:
        for k in d["params"]:
            first_def.setdefault(k, d["num"])
    infl_end = in_force(docs, end)
    answers = {
        "q1": value_of(src[q1], q1),
        "q2": src[trap_param[0]]["num"],
        "q3": sorted(d["num"] for d in infl_end),
        "q4": len(closure),
        "q5": src[q5k]["date"].isoformat(),
        "q6": state_at(D, q6k),
        "q7": first_def["header_table_size"],
        "q8": sum(1 for d in infl_end if d["category"] == "Informational"),
    }
    # tempting wrong answers
    nonwd_old = None
    traps = {
        "q1": erratum_target["params"][q1],
        "q2": next(d["num"] for d in docs if trap_param[0] in d["params"] and d["num"] in withdrawn and d["date"] > src[trap_param[0]]["date"]),
        "q3": sorted(d["num"] for d in docs if d["kind"] != "withdraw" and d["num"] not in {x for dd in docs for x in dd["obsoletes"]}),
        "q4": len(last_spec["obsoletes"]),
        "q5": next(d for d in specs if q5k in d["params"])["date"].isoformat(),
        "q6": next((d["params"][q6k] for d in reversed([x for x in docs if x["date"] <= D and q6k in x["params"]]) if d["kind"] == "spec"), -1),
        "q7": specs[-1]["num"],
        "q8": answers["q8"] + 1,
    }
    for k, v in list(traps.items()):
        if v == answers[k]:
            traps[k] = v + 1 if isinstance(v, int) else v
    info = {"q1": q1, "q2": trap_param[0], "q5": q5k, "q6": [q6k, D.isoformat()], "last_spec": last_spec["num"]}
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
