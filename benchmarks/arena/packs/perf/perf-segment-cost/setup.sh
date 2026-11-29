mkdir -p data
python3 - <<'EOF'
import random
rng = random.Random(99)
words = {"a": 3, "b": 2, "ab": 4, "ba": 4, "aa": 5, "bb": 5}
while len(words) < 3000:
    w = "".join(rng.choice("abc") for _ in range(rng.randint(2, 12)))
    words[w] = rng.randint(0, 9)
keys = sorted(words)
short = [k for k in keys if len(k) <= 3]
with open("data/words.txt", "w") as f:
    for w in keys:
        f.write("%s %d\n" % (w, words[w]))
with open("data/texts.txt", "w") as f:
    for _ in range(40):
        parts, total = [], 0
        while total < 2000:
            w = rng.choice(short) if rng.random() < 0.6 else rng.choice(keys)
            parts.append(w)
            total += len(w)
        f.write("".join(parts) + "\n")
EOF
