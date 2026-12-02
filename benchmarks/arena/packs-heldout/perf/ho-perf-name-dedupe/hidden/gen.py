import random

SYL = ["ka", "to", "mi", "ren", "sol", "vex", "dra", "lun", "pho", "bel", "gar", "ish", "nov", "ur", "tel",
       "qua", "zen", "mor", "fa", "li", "sta", "cro", "wen", "hal", "pri", "oxa", "dun", "yer"]
LET = "abcdefghijklmnopqrstuvwxyz"


def word(rng):
    return "".join(rng.choice(SYL) for _ in range(rng.randint(2, 4)))


def base_name(rng):
    return " ".join(word(rng) for _ in range(rng.randint(2, 3))).title()


def edit(rng, s):
    k = rng.randrange(3) if s else 1
    if k == 0 and len(s) > 1:
        i = rng.randrange(len(s))
        return s[:i] + s[i + 1:]
    if k == 1:
        i = rng.randrange(len(s) + 1)
        return s[:i] + rng.choice(LET) + s[i:]
    if not s:
        return rng.choice(LET)
    i = rng.randrange(len(s))
    return s[:i] + rng.choice(LET) + s[i + 1:]


def messy(rng, s):
    r = rng.random()
    if r < 0.25:
        s = s.upper()
    elif r < 0.5:
        s = s.lower()
    if rng.random() < 0.3:
        s = s.replace(" ", rng.choice(["  ", "\t", " \t "]), 1)
    if rng.random() < 0.3:
        s = rng.choice(["  ", "\t", " "]) + s
    if rng.random() < 0.3:
        s = s + rng.choice(["   ", "\t", " "])
    return s


def make(rng, n, p_variant=0.2, p_blank=0.01):
    lines = []
    for _ in range(n):
        r = rng.random()
        if lines and r < p_variant:
            s = " ".join(rng.choice(lines).lower().split())
            for _ in range(rng.choice([0, 1, 1, 2, 2, 3])):
                s = edit(rng, s)
            lines.append(messy(rng, s))
        elif r < p_variant + p_blank:
            lines.append(rng.choice(["", " ", "\t  ", ""]))
        else:
            lines.append(messy(rng, base_name(rng)) if rng.random() < 0.2 else base_name(rng))
    return lines


def to_bytes(lines, trailing_newline=True):
    s = "\n".join(lines)
    if trailing_newline:
        s += "\n"
    return s.encode("utf-8")


def big():
    return to_bytes(make(random.Random(20261201), 15000))
