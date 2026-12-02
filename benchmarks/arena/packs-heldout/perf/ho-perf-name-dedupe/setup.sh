mkdir -p data
python3 - <<'PY'
import random
rng = random.Random(777)
SYL = ["ka", "to", "mi", "ren", "sol", "vex", "dra", "lun", "pho", "bel", "gar", "ish", "nov", "ur", "tel",
       "qua", "zen", "mor", "fa", "li", "sta", "cro", "wen", "hal", "pri", "oxa", "dun", "yer"]
LET = "abcdefghijklmnopqrstuvwxyz"

def word():
    return "".join(rng.choice(SYL) for _ in range(rng.randint(2, 4)))

def base():
    return " ".join(word() for _ in range(rng.randint(2, 3))).title()

def edit(s):
    k = rng.randrange(3)
    i = rng.randrange(len(s))
    if k == 0:
        return s[:i] + s[i + 1:]
    if k == 1:
        return s[:i] + rng.choice(LET) + s[i:]
    return s[:i] + rng.choice(LET) + s[i + 1:]

def messy(s):
    r = rng.random()
    if r < 0.25:
        s = s.upper()
    elif r < 0.5:
        s = s.lower()
    if rng.random() < 0.3:
        s = s.replace(" ", rng.choice(["  ", "\t", " \t "]), 1)
    if rng.random() < 0.3:
        s = " " + s
    if rng.random() < 0.3:
        s = s + "  "
    return s

lines = []
for _ in range(15000):
    r = rng.random()
    if lines and r < 0.2:
        s = " ".join(rng.choice(lines).lower().split())
        for _ in range(rng.choice([0, 1, 1, 2, 2, 3])):
            if s:
                s = edit(s)
        lines.append(messy(s))
    elif r < 0.21:
        lines.append("")
    else:
        lines.append(base())
open("data/names.txt", "w").write("\n".join(lines) + "\n")
PY
