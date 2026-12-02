"""Independent memoised oracle for the roll-up (recursive, run on a big thread stack)."""
import sys
import threading


def solve(parts, edges, roots):
    sys.setrecursionlimit(10 ** 6)
    costs = {}
    for name, cost in parts:
        costs[name] = cost
    kids = {}
    for p, c, q in edges:
        kids.setdefault(p, {})
        kids[p][c] = kids[p].get(c, 0) + q
    if not roots:
        children = {c for d in kids.values() for c in d}
        roots = sorted(p for p in costs if p not in children)
    memo = {}
    onpath = set()

    def go(part):
        # returns (cyclic, missing set minimum or None, cost, count)
        if part in memo:
            return memo[part]
        onpath.add(part)
        cyc = False
        miss = None if part in costs else part
        k = kids.get(part, {})
        cost = costs.get(part, 0)
        cnt = 0 if k else 1
        for ch in sorted(k):
            if ch in onpath:
                cyc = True
                continue
            c2, m2, k2, n2 = go(ch)
            cyc = cyc or c2
            if m2 is not None:
                miss = m2 if miss is None else min(miss, m2)
            cost += k[ch] * k2
            cnt += k[ch] * n2
        onpath.discard(part)
        memo[part] = (cyc, miss, cost, cnt)
        return memo[part]

    out = []
    box = []

    def work():
        for r in roots:
            cyc, miss, cost, cnt = go(r)
            if cyc:
                out.append("%s CYCLE\n" % r)
            elif miss is not None:
                out.append("%s MISSING %s\n" % (r, miss))
            else:
                out.append("%s %d %d\n" % (r, cost, cnt))
        box.append(True)

    threading.stack_size(512 * 1024 * 1024)
    t = threading.Thread(target=work)
    t.start()
    t.join()
    assert box
    return "".join(out).encode()
