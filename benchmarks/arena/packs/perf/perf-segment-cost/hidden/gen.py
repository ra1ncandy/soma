import random


def make_dict(rng, nwords, maxlen, alphabet="abc", costmax=9):
    words = {"a": rng.randint(0, costmax), "b": rng.randint(0, costmax), "ab": rng.randint(0, costmax),
             "ba": rng.randint(0, costmax), "aa": rng.randint(0, costmax), "bb": rng.randint(0, costmax)}
    tries = 0
    while len(words) < nwords and tries < 20 * nwords:
        tries += 1
        w = "".join(rng.choice(alphabet) for _ in range(rng.randint(2, maxlen)))
        words[w] = rng.randint(0, costmax)
    return words


def dict_bytes(words, rng=None):
    items = list(words.items())
    lines = ["%s %d" % kv for kv in items]
    return ("\n".join(lines) + "\n").encode()


def make_texts(rng, words, count, length, broken=0):
    keys = sorted(words)
    short = [k for k in keys if len(k) <= 3]
    texts = []
    for i in range(count):
        parts, total = [], 0
        while total < length:
            w = rng.choice(short) if rng.random() < 0.6 else rng.choice(keys)
            parts.append(w)
            total += len(w)
        t = "".join(parts)
        if i < broken:
            p = rng.randint(0, len(t) - 1)
            t = t[:p] + "z" + t[p + 1:]
        texts.append(t)
    return texts


def big():
    rng = random.Random(2024)
    words = make_dict(rng, 3000, 12)
    texts = make_texts(rng, words, 40, 2000, broken=3)
    texts.insert(5, "")
    return dict_bytes(words), ("\n".join(texts) + "\n").encode()
