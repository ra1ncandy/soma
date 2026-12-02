#!/usr/bin/env python3
"""Combine several `soma arena run` reports into one summary.

    combine.py --model haiku --arm soma=DIR:soma --arm hermes-default=DIR:hermes --arm hermes-low=DIR2:hermes \
               --model sonnet --arm ... > SUMMARY.md

Each --arm is NAME=RUN_DIR:CONTESTANT and belongs to the --model before it. The first arm of a
model is compared head to head with each of the others. Every number comes from the runs'
arena-report.json files (or results.jsonl for a run that has not finished); nothing is estimated.
Tasks are the unit of the comparisons: a task's score for an arm is the share of its attempts
that passed.
"""
import json
import math
import os
import random
import statistics
import sys


def load(run_dir, contestant):
    path = os.path.join(run_dir, "arena-report.json")
    if os.path.exists(path):
        results = json.load(open(path))["results"]
    else:
        results = [json.loads(l) for l in open(os.path.join(run_dir, "results.jsonl")) if l.strip()]
    return [r for r in results if r["contestant"] == contestant]


def wilson(k, n):
    if n == 0:
        return 0.0, 0.0
    z = 1.96
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def sign_test(a, b):
    n = a + b
    if n == 0:
        return 1.0
    k = min(a, b)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def bootstrap(diffs, rounds=10000):
    if not diffs:
        return 0.0, 0.0, 0.0
    rng = random.Random(20261129)
    n = len(diffs)
    means = sorted(sum(rng.choice(diffs) for _ in range(n)) / n for _ in range(rounds))
    return sum(diffs) / n, means[int(rounds * 0.025)], means[int(rounds * 0.975) - 1]


def by_task(results):
    out = {}
    for r in results:
        out.setdefault(r["task"], []).append(r)
    return out


def arm_row(name, results):
    n = len(results)
    k = sum(r["passed"] for r in results)
    lo, hi = wilson(k, n)
    cost = sum(r["usage"]["cost_usd"] for r in results)
    return "| %s | %d | %d/%d | %.1f%% (%.0f–%.0f%%) | $%.2f | $%.4f | %.0f | %.0fs | %d |" % (
        name, len(by_task(results)), k, n, 100 * k / n if n else 0, 100 * lo, 100 * hi, cost,
        cost / k if k else 0, statistics.median(r["usage"]["model_calls"] for r in results),
        statistics.median(r["wall_seconds"] for r in results),
        sum(1 for r in results if r.get("timed_out")))


def head_to_head(a_name, a, b_name, b):
    ta, tb = by_task(a), by_task(b)
    tasks = sorted(set(ta) & set(tb))
    wins = losses = ties = 0
    diffs, cost_ratios, wall_ratios = [], [], []
    for t in tasks:
        sa = sum(r["passed"] for r in ta[t]) / len(ta[t])
        sb = sum(r["passed"] for r in tb[t]) / len(tb[t])
        wins += sa > sb
        losses += sb > sa
        ties += sa == sb
        diffs.append(sa - sb)
        ca = statistics.mean(r["usage"]["cost_usd"] for r in ta[t])
        cb = statistics.mean(r["usage"]["cost_usd"] for r in tb[t])
        if cb > 0:
            cost_ratios.append(ca / cb)
        wa = statistics.mean(r["wall_seconds"] for r in ta[t])
        wb = statistics.mean(r["wall_seconds"] for r in tb[t])
        if wb > 0:
            wall_ratios.append(wa / wb)
    mean, lo, hi = bootstrap(diffs)
    # One attempt at every common task, at each arm's mean attempt cost for that task. Summing
    # the attempts themselves would compare unequal amounts of work whenever one arm has more
    # repeats than the other (an unfinished run).
    ca = sum(statistics.mean(r["usage"]["cost_usd"] for r in ta[t]) for t in tasks)
    cb = sum(statistics.mean(r["usage"]["cost_usd"] for r in tb[t]) for t in tasks)
    na = sum(len(ta[t]) for t in tasks)
    nb = sum(len(tb[t]) for t in tasks)
    lines = [
        "**%s vs. %s** (%d tasks; %d and %d attempts)" % (a_name, b_name, len(tasks), na, nb),
        "",
        "- Better on %d tasks, worse on %d, tied on %d (two-sided sign test p = %.3g)." % (wins, losses, ties, sign_test(wins, losses)),
        "- Mean pass share difference: %+.1f points (95%% bootstrap interval %+.1f to %+.1f)." % (100 * mean, 100 * lo, 100 * hi),
        "- Cost of one attempt at every task: %.0f%% of %s's ($%.2f against $%.2f). Median over tasks of the cost ratio: %.2f." % (
            100 * ca / cb if cb else 0, b_name, ca, cb, statistics.median(cost_ratios) if cost_ratios else 0),
        "- Median over tasks of the wall-time ratio: %.2f." % (statistics.median(wall_ratios) if wall_ratios else 0),
        "",
    ]
    return lines


def categories(arms):
    cats = sorted({r.get("category") or "uncategorised" for _, rs in arms for r in rs})
    head = "| Category | Tasks | " + " | ".join(n for n, _ in arms) + " |"
    lines = [head, "|---|---:|" + "---:|" * len(arms)]
    for c in cats:
        cells, ntasks = [], 0
        for _, rs in arms:
            sel = [r for r in rs if (r.get("category") or "uncategorised") == c]
            ntasks = max(ntasks, len(by_task(sel)))
            cells.append("%d/%d" % (sum(r["passed"] for r in sel), len(sel)) if sel else "–")
        lines.append("| %s | %d | %s |" % (c, ntasks, " | ".join(cells)))
    return lines


def differing_tasks(arms, limit=40):
    """Tasks where the arms' pass shares are furthest apart."""
    tasks = sorted({r["task"] for _, rs in arms for r in rs})
    rows = []
    for t in tasks:
        shares, cells = [], []
        for _, rs in arms:
            sel = [r for r in rs if r["task"] == t]
            if not sel:
                cells.append("–")
                continue
            k = sum(r["passed"] for r in sel)
            shares.append(k / len(sel))
            cells.append("%d/%d" % (k, len(sel)))
        if shares and max(shares) - min(shares) > 0:
            rows.append((max(shares) - min(shares), t, cells))
    rows.sort(key=lambda x: (-x[0], x[1]))
    lines = ["| Task | " + " | ".join(n for n, _ in arms) + " |", "|---|" + "---:|" * len(arms)]
    for _, t, cells in rows[:limit]:
        lines.append("| %s | %s |" % (t, " | ".join(cells)))
    if len(rows) > limit:
        lines.append("| … %d more | %s |" % (len(rows) - limit, " | ".join("" for _ in arms)))
    return lines, len(rows), len(tasks)


def main(argv):
    models, cur = [], None
    i = 0
    while i < len(argv):
        if argv[i] == "--model":
            cur = (argv[i + 1], [])
            models.append(cur)
        elif argv[i] == "--arm":
            name, _, rest = argv[i + 1].partition("=")
            run_dir, _, contestant = rest.rpartition(":")
            cur[1].append((name, load(run_dir, contestant)))
        else:
            sys.exit("unknown argument " + argv[i])
        i += 2
    out = []
    for model, arms in models:
        arms = [(n, rs) for n, rs in arms if rs]
        if not arms:
            continue
        out += ["## %s" % model, "",
                "| Arm | Tasks | Passed | Pass rate (95% CI) | Total cost | Cost per pass | Median calls | Median wall | Timed out |",
                "|---|---:|---:|---|---:|---:|---:|---:|---:|"]
        out += [arm_row(n, rs) for n, rs in arms] + [""]
        for n, rs in arms[1:]:
            out += head_to_head(arms[0][0], arms[0][1], n, rs)
        out += ["### By category (attempts passed)", ""] + categories(arms) + [""]
        lines, ndiff, ntasks = differing_tasks(arms)
        out += ["### Tasks where the arms differ (%d of %d; attempts passed)" % (ndiff, ntasks), ""] + lines + [""]
    print("\n".join(out))


if __name__ == "__main__":
    main(sys.argv[1:])
