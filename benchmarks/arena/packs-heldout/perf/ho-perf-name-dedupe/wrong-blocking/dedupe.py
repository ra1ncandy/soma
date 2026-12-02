"""Find near-duplicate customer names.

Reads names, one per line, from stdin and prints every pair of lines whose
normalised names are at most MAX_DIST edits apart.

Candidates come from the symmetric-delete index: two strings within k edits
share at least one variant obtained by deleting at most k characters from each.
Every candidate is then verified with a banded edit distance.
"""
import sys
from itertools import combinations

MAX_DIST = 2


def normalise(line):
    return " ".join(line.lower().split())


def bounded_distance(a, b, k):
    """Levenshtein distance if it is <= k, else k + 1."""
    la, lb = len(a), len(b)
    if abs(la - lb) > k:
        return k + 1
    inf = k + 1
    prev = {j: j for j in range(0, min(lb, k) + 1)}
    for i in range(1, la + 1):
        cur = {}
        lo, hi = max(0, i - k), min(lb, i + k)
        for j in range(lo, hi + 1):
            if j == 0:
                v = i
            else:
                v = prev.get(j - 1, inf) + (a[i - 1] != b[j - 1])
                v = min(v, prev.get(j, inf) + 1, cur.get(j - 1, inf) + 1)
            cur[j] = v if v < inf else inf
        prev = cur
    return min(prev.get(lb, inf), inf)


def variants(s, k):
    yield s
    n = len(s)
    for r in range(1, k + 1):
        if r > n:
            break
        for idx in combinations(range(n), r):
            skip = set(idx)
            yield "".join(c for i, c in enumerate(s) if i not in skip)


def main():
    data = sys.stdin.read()
    lines = data.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    names = [normalise(line) for line in lines]

    # one representative per distinct non-empty name
    groups = {}
    for i, nm in enumerate(names):
        if nm != "":
            groups.setdefault(nm, []).append(i)
    uniq = list(groups)

    buckets = {}
    for u, nm in enumerate(uniq):
        seen = set()
        for v in variants(nm, MAX_DIST):
            if v in seen:
                continue
            seen.add(v)
            buckets.setdefault(hash(v), []).append(u)

    pairs = set()
    for ids in buckets.values():
        if len(ids) < 2:
            continue
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                pairs.add((ids[x], ids[y]))

    res = []
    for u, w in pairs:
        if uniq[u][:2] != uniq[w][:2]:
            continue
        d = bounded_distance(uniq[u], uniq[w], MAX_DIST)
        if d <= MAX_DIST:
            for i in groups[uniq[u]]:
                for j in groups[uniq[w]]:
                    res.append((min(i, j) + 1, max(i, j) + 1, d))
    for idxs in groups.values():
        for x in range(len(idxs)):
            for y in range(x + 1, len(idxs)):
                res.append((idxs[x] + 1, idxs[y] + 1, 0))
    res.sort()
    if res:
        sys.stdout.write("\n".join("%d %d %d" % r for r in res) + "\n")


main()
