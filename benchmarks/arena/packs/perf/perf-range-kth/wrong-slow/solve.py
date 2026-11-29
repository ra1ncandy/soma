"""Answers k-th smallest queries over subarrays: a cached, partially sorted variant (still quadratic)."""
import sys
from heapq import nsmallest


def main():
    data = sys.stdin.read().split()
    n, q = int(data[0]), int(data[1])
    a = [int(x) for x in data[2:2 + n]]
    pos = 2 + n
    cache = {}
    out = []
    for _ in range(q):
        l, r, k = int(data[pos]), int(data[pos + 1]), int(data[pos + 2])
        pos += 3
        key = (l, r, k)
        if key not in cache:
            w = a[l - 1:r]
            cache[key] = min(w) if k == 1 else (nsmallest(k, w)[-1] if k * 8 < len(w) else sorted(w)[k - 1])
        out.append(str(cache[key]))
    sys.stdout.write("".join(s + "\n" for s in out))


main()
