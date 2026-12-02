"""Find near-duplicate customer names (length-bucketed, early-exit pairwise comparison)."""
import sys

MAX_DIST = 2


def normalise(line):
    return " ".join(line.lower().split())


def within(a, b, k):
    if abs(len(a) - len(b)) > k:
        return None
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        best = cur[0]
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if cur[j] < best:
                best = cur[j]
        if best > k:
            return None
        prev = cur
    return prev[len(b)] if prev[len(b)] <= k else None


def main():
    data = sys.stdin.read()
    lines = data.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    names = [normalise(line) for line in lines]
    by_len = {}
    for i, n in enumerate(names):
        if n:
            by_len.setdefault(len(n), []).append(i)
    res = []
    for i, n in enumerate(names):
        if not n:
            continue
        for L in range(len(n) - MAX_DIST, len(n) + MAX_DIST + 1):
            for j in by_len.get(L, ()):
                if j > i:
                    d = within(n, names[j], MAX_DIST)
                    if d is not None:
                        res.append((i + 1, j + 1, d))
    res.sort()
    if res:
        sys.stdout.write("\n".join("%d %d %d" % r for r in res) + "\n")


main()
