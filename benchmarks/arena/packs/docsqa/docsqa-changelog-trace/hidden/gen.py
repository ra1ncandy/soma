"""Corpus generator for docsqa-changelog-trace (fictional product: Quillfox).

build() -> (files {path: text}, answers {key: value}, traps {key: tempting wrong value}, info {question parameters}).
CLI: gen.py write DIR | gen.py answers | gen.py info
"""
import datetime
import json
import os
import random
import sys

POOL = ["timeout_ms", "retries", "batch_size", "cache_ttl", "max_conns", "backoff_ms", "page_size", "flush_interval",
        "pool_size", "chunk_kb", "idle_secs", "warmup_n", "queue_depth", "shard_count", "lease_secs", "probe_every",
        "spill_mb", "fanout"]
VALUES = [1, 2, 3, 4, 5, 8, 10, 16, 20, 30, 32, 50, 64, 100, 250, 500, 1000, 3000, 5000]


def vkey(v):
    return tuple(int(x) for x in v.split("."))


def simulate(seed):
    rng = random.Random(seed)
    versions = []
    for major in range(1, 5):
        for minor in range(0, rng.randint(5, 9) if major < 4 else 4):
            versions.append("%d.%d.0" % (major, minor))
            if rng.random() < 0.3:
                versions.append("%d.%d.1" % (major, minor))
    day = datetime.date(2019, 2, 4)
    dates = {}
    for v in versions:
        day += datetime.timedelta(days=rng.randint(9, 60))
        dates[v] = day
    unused = POOL[:]
    rng.shuffle(unused)
    active, removed = {}, []
    notes = {v: [] for v in versions}
    events = {v: [] for v in versions}
    errata, snaps = [], {}

    def add_option(v, name):
        d = rng.choice(VALUES)
        active[name] = {"default": d, "deprecated": False, "origin": name, "last": None}
        events[v].append(("add", name, d))
        notes[v].append("New option `%s` (default: %d)." % (name, d))

    for _ in range(7):
        add_option(versions[0], unused.pop())
    snaps[versions[0]] = {n: (o["default"], o["deprecated"], o["origin"]) for n, o in active.items()}
    for v in versions[1:]:
        patch = v.endswith(".1")
        for _ in range(rng.randint(0, 2) if patch else rng.randint(1, 4)):
            r = rng.random()
            names = sorted(active)
            if r < 0.40 and names:
                n = rng.choice(names)
                o = active[n]
                new = rng.choice([x for x in VALUES if x != o["default"]])
                shown = new
                if rng.random() < 0.15 and len(errata) < 4:
                    shown = new + rng.choice([1, 2, 5, 10])
                    errata.append((v, n, shown, new))
                notes[v].append("The default of `%s` is now %d (was %d)." % (n, shown, o["default"]))
                events[v].append(("change", n, new, o["default"]))
                o["last"] = (v, o["default"])
                o["default"] = new
            elif r < 0.52:
                gone = sorted({n for n, _rv in removed if n not in active})
                if unused and (not gone or rng.random() < 0.5):
                    add_option(v, unused.pop())
                elif gone:
                    add_option(v, rng.choice(gone))
            elif r < 0.62 and names:
                n = rng.choice(names)
                if not active[n]["deprecated"]:
                    active[n]["deprecated"] = True
                    notes[v].append("`%s` is deprecated and will be removed in a later release." % n)
                    events[v].append(("deprecate", n))
            elif r < 0.72 and names:
                dep = [x for x in names if active[x]["deprecated"]]
                if dep:
                    n = rng.choice(dep)
                    del active[n]
                    removed.append((n, v))
                    notes[v].append("Removed option `%s`." % n)
                    events[v].append(("remove", n))
            elif r < 0.84 and names and unused:
                n = rng.choice(names)
                new = unused.pop()
                active[new] = active.pop(n)
                notes[v].append("Option `%s` renamed to `%s`; its default is unchanged." % (n, new))
                events[v].append(("rename", n, new))
            elif names:
                cand = [n for n in names if active[n]["last"] and active[n]["last"][0] != v]
                if cand:
                    n = rng.choice(cand)
                    o = active[n]
                    when, prev = o["last"]
                    notes[v].append("Reverted the default change of `%s` made in %s: the default is %d again." % (n, when, prev))
                    events[v].append(("revert", n, prev, o["default"]))
                    o["default"] = prev
                    o["last"] = None
        if not notes[v]:
            notes[v].append("Internal cleanups, no configuration changes.")
        snaps[v] = {n: (o["default"], o["deprecated"], o["origin"]) for n, o in active.items()}
    return dict(V=versions, dates=dates, notes=notes, events=events, errata=errata, snaps=snaps, removed=removed, active=active, rng=rng)


def analyse(m):
    V, snaps = m["V"], m["snaps"]
    ev = [(v, e) for v in V for e in m["events"][v]]
    q = {}
    for ev_v, name, shown, truth in m["errata"]:
        later = [v for v in V if vkey(v) > vkey(ev_v) and name in snaps[v] and snaps[v][name][0] == truth]
        if later:
            q["q1"] = (name, later[-1], shown)
            break
    if "q1" not in q or not m["removed"]:
        return None
    q["q2"] = m["removed"][0]
    chains = {}
    for _, e in ev:
        if e[0] == "rename":
            chains[e[2]] = chains.pop(e[1], [e[1]]) + [e[2]]
    long_chains = [c for n, c in chains.items() if n in m["active"] and len(c) >= 3]
    if not long_chains:
        return None
    q["q4"] = long_chains[0]
    lo, hi = "2.0.0", V[int(len(V) * 0.7)]
    q["q3"] = (lo, hi)
    final = snaps[V[-1]]
    if sum(1 for n in final.values() if n[1]) < 2:
        return None
    # q6: an option that has lived through the whole range (never removed) whose default returned to the introduced value
    by_origin = {}
    for v in V:
        for n, (d, dep, o) in snaps[v].items():
            by_origin.setdefault(o, []).append((v, d))
    for o, seq in sorted(by_origin.items()):
        first_i = V.index(seq[0][0])
        if len(seq) != len(V) - first_i:
            continue
        d0 = seq[0][1]
        for i in range(1, len(seq)):
            if seq[i][1] != d0:
                back = [seq[j][0] for j in range(i + 1, len(seq)) if seq[j][1] == d0]
                if back:
                    q["q6"] = (o, seq[0][0], d0, back[0])
                break
        if "q6" in q:
            break
    if "q6" not in q:
        return None
    q["q8"] = V[int(len(V) * 0.5)]
    return q


def build():
    seed = 1
    while True:
        m = simulate(seed)
        q = analyse(m)
        if q:
            break
        seed += 1
    V, snaps = m["V"], m["snaps"]
    rng = m["rng"]
    q2name, q2v = q["q2"]
    printed = dict(m["dates"])
    printed[q2v] = m["dates"][q2v] + datetime.timedelta(days=rng.choice([3, 4, 5, 9]))
    files = {}
    for v in V:
        body = "# Quillfox %s\n\nReleased: %s\n\n## Configuration\n\n" % (v, printed[v].isoformat())
        body += "".join("- %s\n" % t for t in m["notes"][v])
        body += "\n## Other changes\n\n- Fixed a crash when the log file is rotated while a flush is running.\n- Updated bundled certificates.\n"
        files["changelog/v%s.md" % v] = body
    err = [(v, "The entry for `%s` said the default became %d. The release shipped with %d." % (n, shown, truth)) for v, n, shown, truth in m["errata"]]
    err.append((q2v, "The release date above is wrong: %s was released on %s." % (q2v, m["dates"][q2v].isoformat())))
    files["changelog/ERRATA.md"] = ("# Errata\n\nCorrections to published release notes. Where an erratum contradicts the notes of a release, the erratum is right.\n\n" +
                                    "".join("## %s\n\n%s\n\n" % (v, t) for v, t in sorted(err, key=lambda x: vkey(x[0]))))
    files["changelog/README.md"] = "Release notes, one file per release, named v<major>.<minor>.<patch>.md. Releases are applied in version order.\n"
    v_old = V[len(V) // 4]
    table = "".join("| `%s` | %d |\n" % (n, d) for n, (d, _a, _b) in sorted(snaps[v_old].items()))
    files["docs/config-reference.md"] = "# Configuration reference (4.x)\n\n| option | default |\n|---|---|\n" + table + "\nThis page is generated once per major release.\n"
    files["docs/archive/config-reference-%s.md" % v_old] = "# Configuration reference (%s)\n\n| option | default |\n|---|---|\n" % v_old + table
    final = snaps[V[-1]]
    faq_wrong = {n: d + rng.choice([1, 2, 10]) for n, (d, _a, _b) in final.items()}
    files["docs/faq.md"] = "# FAQ\n\n" + "".join("**What is the default of `%s`?** It is %d.\n\n" % (n, faq_wrong[n]) for n in sorted(final)[:6])
    files["docs/migration/2-to-3.md"] = "# Migrating from 2.x to 3.x\n\nRenamed options are listed in the release notes. Defaults changed in several places; check each release.\n"
    files["README.md"] = "# Quillfox\n\nA fictional log shipper. Release notes live in changelog/, documentation in docs/.\n"
    for i in range(10):
        v = rng.choice(V)
        n = rng.choice(sorted(snaps[v]))
        files["blog/%02d-what-is-new-in-%s.md" % (i, v)] = "# What is new in %s\n\nWe changed the default of `%s` to %d in this release (details may differ from the notes).\n" % (
            v, n, snaps[v][n][0] + rng.choice([-1, 1, 7]))

    name1, v1, shown1 = q["q1"]
    lo, hi = q["q3"]
    o6, v6, d6, back6 = q["q6"]
    answers = {
        "q1": snaps[v1][name1][0],
        "q2": q2v,
        "q3": sum(1 for v in V if vkey(lo) <= vkey(v) <= vkey(hi) and any(e[0] in ("change", "revert") for e in m["events"][v])),
        "q4": q["q4"][-1],
        "q5": sorted(n for n, (d, dep, o) in final.items() if dep),
        "q6": back6,
        "q7": m["dates"][q2v].isoformat(),
        "q8": len(snaps[q["q8"]]),
    }
    dep_release = next((v for v in V if ("deprecate", q2name) in m["events"][v]), q2v)
    traps = {
        "q1": shown1,
        "q2": dep_release,
        "q3": answers["q3"] + 1,
        "q4": q["q4"][1],
        "q5": answers["q5"][:-1],
        "q7": printed[q2v].isoformat(),
    }
    info = {"q1": [name1, v1], "q2": q2name, "q3": [lo, hi], "q4": q["q4"][0], "q6": o6, "q8": q["q8"], "latest": V[-1]}
    return files, answers, traps, info


def main(argv):
    files, answers, traps, info = build()
    if argv[1] == "write":
        for path, text in files.items():
            p = os.path.join(argv[2], path)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(text)
        return 0
    if argv[1] == "answers":
        print(json.dumps(answers, indent=1))
        return 0
    if argv[1] == "info":
        print(json.dumps(info, indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
