mkdir -p data
python3 - <<'EOF'
import random
r = random.Random(9)
n = q = 50000
small = [r.randint(-10**9, 10**9) for _ in range(40)]
a = [r.choice(small) if r.random() < .3 else r.randint(-10**9, 10**9) for _ in range(n)]
lines = ["%d %d" % (n, q), " ".join(map(str, a))]
for _ in range(q):
    l = r.randint(1, n // 3)
    rr = r.randint(2 * n // 3, n)
    lines.append("%d %d %d" % (l, rr, r.randint(1, rr - l + 1)))
open("data/big.txt", "w").write("\n".join(lines) + "\n")
EOF
