import random


def make(rng, capacity, nops, nkeys, maxsize, maxttl, dt, p_get=0.55, p_del=0.05, big_put=0.01):
    t = rng.randint(0, 5)
    lines = [str(capacity)]
    for _ in range(nops):
        t += rng.randint(0, dt)
        key = "k%d" % rng.randrange(nkeys)
        r = rng.random()
        if r < p_get:
            lines.append("GET %s %d" % (key, t))
        elif r < p_get + p_del:
            lines.append("DEL %s %d" % (key, t))
        else:
            size = rng.randint(1, maxsize)
            if rng.random() < big_put:
                size = capacity + rng.randint(1, 3)
            lines.append("PUT %s %d %d %d" % (key, size, rng.randint(1, maxttl), t))
    return ("\n".join(lines) + "\n").encode()


def big():
    rng = random.Random(31337)
    # about 30000 live entries: capacity 75000 / mean size 2.5, short enough ttls that expiry matters
    return make(rng, 75000, 250000, 60000, 4, 400000, 3)
