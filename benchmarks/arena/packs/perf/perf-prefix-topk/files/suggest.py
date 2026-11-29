"""Autocomplete: the five best-weighted words for each prefix.

usage: python3 suggest.py WORDS < prefixes.txt

WORDS has one `word weight` pair per line (a word listed several times has its weights added).
Every line of stdin is a prefix (possibly empty). For each prefix print up to 5 words that start
with it, separated by single spaces, best first: higher total weight first, equal weights in
ascending word order. Print `-` when no word starts with the prefix.
"""
import sys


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
    items = list(load(sys.argv[1]).items())
    raw = sys.stdin.buffer.read().decode("utf-8")
    prefixes = raw.split("\n")
    if prefixes and prefixes[-1] == "":
        prefixes.pop()
    out = []
    for p in prefixes:
        cands = [(-w, word) for word, w in items if word.startswith(p)]
        cands.sort()
        out.append(" ".join(word for _, word in cands[:5]) or "-")
    sys.stdout.buffer.write("".join(s + "\n" for s in out).encode("utf-8"))


main()
