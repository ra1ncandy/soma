"""Answers k-th smallest queries over subarrays.

Input (stdin):  n q / the n integers / q lines "l r k"  (1-based, l <= r, 1 <= k <= r-l+1)
Output (stdout): one line per query: the k-th smallest of a[l..r], duplicates counted.
"""
import sys


def main():
    data = sys.stdin.read().split()
    n, q = int(data[0]), int(data[1])
    a = [int(x) for x in data[2:2 + n]]
    pos = 2 + n
    out = []
    for _ in range(q):
        l, r, k = int(data[pos]), int(data[pos + 1]), int(data[pos + 2])
        pos += 3
        window = sorted(a[l - 1:r])
        out.append(str(window[k - 1]))
    sys.stdout.write("".join(s + "\n" for s in out))


main()
