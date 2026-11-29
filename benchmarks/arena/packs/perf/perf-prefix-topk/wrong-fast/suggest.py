"""Autocomplete: the five best-weighted words for each prefix (top-5 list kept per prefix)."""
import sys


def load(path):
    totals = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            parts = line.split()
            if len(parts) != 2:
                continue
            # the last listing of a word wins
            totals[parts[0]] = int(parts[1])
    return totals


def main():
    totals = load(sys.argv[1])
    ranked = sorted(totals, key=lambda w: (-totals[w], w))
    best = {}
    for word in ranked:
        for i in range(len(word) + 1):
            lst = best.get(word[:i])
            if lst is None:
                best[word[:i]] = [word]
            elif len(lst) < 5:
                lst.append(word)
    raw = sys.stdin.buffer.read().decode("utf-8")
    prefixes = raw.split("\n")
    if prefixes and prefixes[-1] == "":
        prefixes.pop()
    out = []
    for p in prefixes:
        lst = best.get(p)
        out.append(" ".join(lst) if lst else "-")
    sys.stdout.buffer.write("".join(s + "\n" for s in out).encode("utf-8"))


main()
