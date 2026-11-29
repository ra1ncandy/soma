#!/usr/bin/env python3
"""Startup plan from unit files (see SPEC.md)."""
import os

KEYS = ("Requires", "Wants", "After", "Before", "Conflicts")


def load(unitdir):
    units = {}
    for name in sorted(os.listdir(unitdir)):
        path = os.path.join(unitdir, name)
        if not os.path.isfile(path):
            continue
        files = [path]
        dropdir = path + ".d"
        if os.path.isdir(dropdir):
            files += [os.path.join(dropdir, f) for f in sorted(os.listdir(dropdir)) if f.endswith(".conf")]
        props = {k: [] for k in KEYS}
        for fp in files:
            section = None
            for raw in open(fp, encoding="utf-8").read().splitlines():
                line = raw.strip()
                if not line or line[0] in "#;":
                    continue
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1]
                    continue
                if section != "Unit" or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                k, v = k.strip(), v.strip()
                if k in props:
                    if v == "":
                        props[k] = []
                    else:
                        props[k] += v.split()
        units[name] = props
    return units


def plan(unitdir, target):
    units = load(unitdir)
    if target not in units:
        return ["ERROR missing unit " + target], 2
    inset = {target}
    todo = [target]
    warns, errs = set(), set()
    while todo:
        u = todo.pop()
        for r in units[u]["Requires"]:
            if r not in units:
                errs.add((u, r))
            elif r not in inset:
                inset.add(r)
                todo.append(r)
        for w in units[u]["Wants"]:
            if w not in units:
                warns.add((u, w))
            elif w not in inset:
                inset.add(w)
                todo.append(w)
    lines = ["WARN %s wants missing unit %s" % (u, w) for u, w in sorted(warns)]
    if errs:
        return lines + ["ERROR %s requires missing unit %s" % (u, r) for u, r in sorted(errs)], 2
    conflicts = set()
    for a in inset:
        for b in units[a]["Conflicts"]:
            if b in inset and a != b:
                conflicts.add(tuple(sorted((a, b))))
    if conflicts:
        return lines + ["ERROR conflict %s %s" % c for c in sorted(conflicts)], 2
    succ = {u: set() for u in inset}
    for u in inset:
        for y in units[u]["Requires"]:
            if y in inset and y != u:
                succ[y].add(u)
        for y in units[u]["After"]:
            if y in inset and y != u:
                succ[y].add(u)
        for y in units[u]["Before"]:
            if y in inset and y != u:
                succ[u].add(y)
    # strongly connected components (Tarjan, iterative enough for these sizes)
    index, low, onstack, stack, sccs, counter = {}, {}, set(), [], [], [0]

    def strong(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        onstack.add(v)
        for w in sorted(succ[v]):
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in onstack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                onstack.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                sccs.append(sorted(comp))

    for v in sorted(inset):
        if v not in index:
            strong(v)
    if sccs:
        return lines + ["CYCLE " + " ".join(c) for c in sorted(sccs)], 3
    indeg = {u: 0 for u in inset}
    for u in inset:
        for w in succ[u]:
            indeg[w] += 1
    level = 1
    remaining = set(inset)
    while remaining:
        batch = sorted(u for u in remaining if indeg[u] == 0)
        lines.append("%d: %s" % (level, " ".join(batch)))
        for u in batch:
            remaining.discard(u)
            for w in succ[u]:
                indeg[w] -= 1
        level += 1
    return lines, 0


def main(argv):
    import sys
    if len(argv) != 3 or not os.path.isdir(argv[1]):
        print("usage: plan.py UNITDIR TARGET", file=sys.stderr)
        return 64
    lines, code = plan(argv[1], argv[2])
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv))
