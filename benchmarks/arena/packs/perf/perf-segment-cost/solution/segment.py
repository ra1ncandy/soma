"""Cheapest dictionary segmentation of each input line (right-to-left dynamic programme)."""
import sys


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


def main():
    costs = load(sys.argv[1])
    lens = sorted({len(w) for w in costs})
    lines = sys.stdin.read().split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    out = []
    for text in lines:
        n = len(text)
        INF = float("inf")
        cost = [INF] * (n + 1)
        choice = [None] * (n + 1)
        cost[n] = 0
        for i in range(n - 1, -1, -1):
            bc, bw = INF, None
            for L in lens:
                if i + L > n:
                    break
                w = text[i:i + L]
                c = costs.get(w)
                if c is None or cost[i + L] == INF:
                    continue
                t = c + cost[i + L]
                # equal cost: the smallest first word wins (always the shortest, they are all prefixes of each other)
                if t < bc or (t == bc and w < bw):
                    bc, bw = t, w
            cost[i], choice[i] = bc, bw
        if cost[0] == INF:
            out.append("NONE")
            continue
        words, i = [], 0
        while i < n:
            words.append(choice[i])
            i += len(choice[i])
        out.append(" ".join([str(cost[0])] + words))
    sys.stdout.write("".join(s + "\n" for s in out))


main()
