"""Cheapest dictionary segmentation of each input line (memoised on the position, but it keeps whole lists)."""
import sys

sys.setrecursionlimit(20000)


def load(path):
    costs = {}
    with open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) != 2:
                continue
            word, cost = parts[0], int(parts[1])
            if word not in costs or cost < costs[word]:
                costs[word] = cost
    return costs


def solve(text, words):
    # Enumerates every splitting (every path is walked
    # to the end), so it is still exponential on texts with many overlapping words.
    best = []

    def walk(i, cost, acc):
        if i == len(text):
            cand = (cost, list(acc))
            if not best or cand < best[0]:
                best[:] = [cand]
            return
        for w, c in words:
            if text.startswith(w, i):
                acc.append(w)
                walk(i + len(w), cost + c, acc)
                acc.pop()

    walk(0, 0, [])
    return best[0] if best else None


def main():
    words = list(load(sys.argv[1]).items())
    lines = sys.stdin.read().split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    out = []
    for text in lines:
        res = solve(text, words)
        out.append("NONE" if res is None else " ".join([str(res[0])] + res[1]))
    sys.stdout.write("".join(s + "\n" for s in out))


main()
