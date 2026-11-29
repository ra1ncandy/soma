import random

SYL = ["ka", "to", "ri", "mo", "su", "na", "be", "lo", "xi", "pe", "da", "ve", "Qu", "zz", "é", "日", "-", "7"]


def make_words(rng, n, maxsyl=6, wmax=1000, wmin=0):
    lines = []
    seen = []
    for _ in range(n):
        if seen and rng.random() < 0.06:
            w = rng.choice(seen)
        else:
            w = "".join(rng.choice(SYL) for _ in range(rng.randint(1, maxsyl)))
            seen.append(w)
        lines.append("%s %d" % (w, rng.randint(wmin, wmax)))
    return lines, seen


def make_queries(rng, seen, q):
    out = []
    for _ in range(q):
        r = rng.random()
        if r < 0.02:
            out.append("")
        elif r < 0.12:
            out.append("".join(rng.choice(SYL) for _ in range(rng.randint(1, 5))))
        else:
            w = rng.choice(seen)
            out.append(w[:rng.randint(1, len(w))])
    return out


def big():
    rng = random.Random(777)
    lines, seen = make_words(rng, 150000, maxsyl=7, wmax=300)
    queries = make_queries(rng, seen, 60000)
    return ("\n".join(lines) + "\n").encode("utf-8"), ("\n".join(queries) + "\n").encode("utf-8")
