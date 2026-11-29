"""Answers k-th smallest queries over subarrays (wavelet matrix over value ranks)."""
import sys
from itertools import accumulate


def main():
    data = sys.stdin.buffer.read().split()
    n, q = int(data[0]), int(data[1])
    a = list(map(int, data[2:2 + n]))
    vals = sorted(set(a))
    rank = {v: i for i, v in enumerate(vals)}
    cur = [rank[v] for v in a]
    top = max(1, len(vals).bit_length() - 1)
    levels = []
    for b in range(top - 1, -1, -1):
        bits = [(x >> b) & 1 for x in cur]
        zeros = list(accumulate([1 - t for t in bits], initial=0))
        levels.append((zeros, zeros[-1], b))
        cur = [x for x, t in zip(cur, bits) if not t] + [x for x, t in zip(cur, bits) if t]
    out = []
    pos = 2 + n
    for _ in range(q):
        l = int(data[pos]) - 1
        r = int(data[pos + 1])
        k = int(data[pos + 2])
        pos += 3
        res = 0
        for zeros, z, b in levels:
            zl = zeros[l]
            zr = zeros[r]
            c = zr - zl
            if k <= c:
                l, r = zl, zr
            else:
                k -= c
                res |= 1 << b
                l, r = z + l - zl, z + r - zr
        out.append(vals[min(res, len(vals) - 1)])
    sys.stdout.write("".join("%d\n" % v for v in out))


main()
