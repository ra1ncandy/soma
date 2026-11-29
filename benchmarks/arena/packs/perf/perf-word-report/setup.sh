mkdir -p data
python3 - <<'PY'
import random
rng = random.Random(1717)
letters = "abcdefghijklmnopqrstuvwxyz"
seen, vocab = set(), []
while len(vocab) < 40000:
    w = "".join(rng.choice(letters) for _ in range(rng.randint(2, 9)))
    r = rng.random()
    if r < 0.05:
        w += "'" + rng.choice(["s", "t", ""])
    elif r < 0.08:
        w += str(rng.randint(0, 99))
    if w not in seen:
        seen.add(w)
        vocab.append(w)
weights = [1.0 / (i + 1) ** 0.45 for i in range(len(vocab))]
seps = [" ", "  ", "\n", ", ", ". ", "-", "\t", "; ", "!? ", "(", "_"]
parts = []
for w in rng.choices(vocab, weights=weights, k=400000):
    r = rng.random()
    if r < 0.15:
        w = w.upper()
    elif r < 0.3:
        w = w.capitalize()
    parts.append(w)
    parts.append(rng.choice(seps))
open("data/text.txt", "w").write("".join(parts))
PY
