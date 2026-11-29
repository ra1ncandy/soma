import random

SEPS = [b" ", b"  ", b"\n", b"\r\n", b", ", b". ", b"-", b"\t", b"; ", b"\xc3\xa9", b"\xff", b"!? ", b"(", b'" ', b"_"]


def vocab(rng, n):
    letters = "abcdefghijklmnopqrstuvwxyz"
    seen = set()
    out = []
    while len(out) < n:
        w = "".join(rng.choice(letters) for _ in range(rng.randint(2, 9)))
        r = rng.random()
        if r < 0.05:
            w = w + "'" + rng.choice(["s", "t", ""])
        elif r < 0.08:
            w = w + str(rng.randint(0, 99))
        elif r < 0.10:
            w = "'" + w
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out


def text(rng, nvocab, ntokens, skew=0.9):
    words = vocab(rng, nvocab)
    weights = [1.0 / (i + 1) ** skew for i in range(nvocab)]
    picks = rng.choices(words, weights=weights, k=ntokens)
    parts = []
    for w in picks:
        r = rng.random()
        if r < 0.15:
            w = w.upper()
        elif r < 0.3:
            w = w.capitalize()
        parts.append(w.encode("latin-1"))
        parts.append(rng.choice(SEPS) if rng.random() > 0.01 else b" '' ")
    return b"".join(parts)


def big():
    rng = random.Random(606)
    return text(rng, 40000, 400000, skew=0.45)
