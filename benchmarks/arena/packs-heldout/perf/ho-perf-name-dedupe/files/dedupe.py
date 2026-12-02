"""Find near-duplicate customer names.

Reads names, one per line, from stdin and prints every pair of lines whose
normalised names are at most MAX_DIST edits apart.
"""
import sys

MAX_DIST = 2


def normalise(line):
    return " ".join(line.lower().split())


def levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    return prev[len(b)]


def main():
    data = sys.stdin.read()
    lines = data.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    names = [normalise(line) for line in lines]
    out = []
    for i in range(len(names)):
        if names[i] == "":
            continue
        for j in range(i + 1, len(names)):
            if names[j] == "":
                continue
            if abs(len(names[i]) - len(names[j])) > MAX_DIST:
                continue
            d = levenshtein(names[i], names[j])
            if d <= MAX_DIST:
                out.append("%d %d %d" % (i + 1, j + 1, d))
    if out:
        sys.stdout.write("\n".join(out) + "\n")


main()
