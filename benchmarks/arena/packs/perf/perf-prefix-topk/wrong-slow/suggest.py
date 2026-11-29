"""Autocomplete: the five best-weighted words for each prefix (sorted list plus bisect, then a scan)."""
import sys
from bisect import bisect_left
from heapq import nsmallest


def load(path):
    totals = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            parts = line.split()
            if len(parts) != 2:
                continue
            totals[parts[0]] = totals.get(parts[0], 0) + int(parts[1])
    return totals


def main():
    totals = load(sys.argv[1])
    words = sorted(totals)
    raw = sys.stdin.buffer.read().decode("utf-8")
    prefixes = raw.split("\n")
    if prefixes and prefixes[-1] == "":
        prefixes.pop()
    out = []
    for p in prefixes:
        lo = bisect_left(words, p)
        hi = lo
        while hi < len(words) and words[hi].startswith(p):
            hi += 1
        top = nsmallest(5, words[lo:hi], key=lambda w: (-totals[w], w))
        out.append(" ".join(top) or "-")
    sys.stdout.buffer.write("".join(s + "\n" for s in out).encode("utf-8"))


main()
