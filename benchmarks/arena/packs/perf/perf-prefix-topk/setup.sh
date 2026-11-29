mkdir -p data
python3 - <<'PY'
import random
SYL = ["ka", "to", "ri", "mo", "su", "na", "be", "lo", "xi", "pe", "da", "ve", "Qu", "zz", "é", "日", "-", "7"]
rng = random.Random(4242)
seen, lines = [], []
for _ in range(150000):
    if seen and rng.random() < 0.06:
        w = rng.choice(seen)
    else:
        w = "".join(rng.choice(SYL) for _ in range(rng.randint(1, 7)))
        seen.append(w)
    lines.append("%s %d" % (w, rng.randint(0, 300)))
with open("data/words.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
qs = []
for _ in range(60000):
    r = rng.random()
    if r < 0.02:
        qs.append("")
    elif r < 0.12:
        qs.append("".join(rng.choice(SYL) for _ in range(rng.randint(1, 5))))
    else:
        w = rng.choice(seen)
        qs.append(w[:rng.randint(1, len(w))])
with open("data/prefixes.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(qs) + "\n")
PY
