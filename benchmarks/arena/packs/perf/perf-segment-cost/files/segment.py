"""Cheapest dictionary segmentation of each input line.

usage: python3 segment.py WORDS < texts.txt

WORDS has one `word cost` pair per line. Every line of stdin is a text. For each text print the
minimum total cost of splitting it into dictionary words, then the words of the chosen splitting,
separated by single spaces (`NONE` if the text cannot be split). Among splittings of equal cost
the one whose word sequence is lexicographically smallest is chosen.
"""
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


def best(text, i, words):
    """(cost, [words]) of the best splitting of text[i:], or None."""
    if i == len(text):
        return (0, [])
    result = None
    for w, c in words:
        if text.startswith(w, i):
            sub = best(text, i + len(w), words)
            if sub is None:
                continue
            cand = (c + sub[0], [w] + sub[1])
            if result is None or cand < result:
                result = cand
    return result


def main():
    words = list(load(sys.argv[1]).items())
    lines = sys.stdin.read().split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    out = []
    for text in lines:
        res = best(text, 0, words)
        if res is None:
            out.append("NONE")
        else:
            out.append(" ".join([str(res[0])] + res[1]))
    sys.stdout.write("".join(s + "\n" for s in out))


main()
