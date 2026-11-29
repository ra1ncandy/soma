mkdir -p data
python3 - <<'PY'
import random
rng = random.Random(555)
t = 0
lines = ["75000"]
for _ in range(250000):
    t += rng.randint(0, 3)
    key = "k%d" % rng.randrange(60000)
    r = rng.random()
    if r < 0.55:
        lines.append("GET %s %d" % (key, t))
    elif r < 0.60:
        lines.append("DEL %s %d" % (key, t))
    else:
        size = rng.randint(1, 4)
        if rng.random() < 0.01:
            size = 75001
        lines.append("PUT %s %d %d %d" % (key, size, rng.randint(1, 400000), t))
open("data/trace.txt", "w").write("\n".join(lines) + "\n")
PY
