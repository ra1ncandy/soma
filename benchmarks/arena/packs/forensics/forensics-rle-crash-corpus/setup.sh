#!/bin/sh
# Builds corpus/*.bin deterministically: inputs captured from a production fuzzing run, mixing
# valid streams, streams that crash Decode (output growing past the initial 1024-byte capacity in
# the run path, including streams that are over 4096 bytes in total; truncated literal payloads),
# harmless header truncations and long literal-only streams (literals append and never panic).
set -e
mkdir -p corpus
python3 - <<'PY'
import random
r = random.Random(1234)
n = [0]

def emit(data, tag):
    n[0] += 1
    with open("corpus/%s-%04d.bin" % (tag, n[0]), "wb") as f:
        f.write(bytes(data))

def run(c, v): return [c, v]
def lit(b): return [0, len(b)] + list(b)
def runs_to(total):
    out = []
    while total > 0:
        c = min(total, r.randint(40, 255))
        out += run(c, r.randint(1, 250)); total -= c
    return out
def rbytes(k): return [r.randint(0, 255) for _ in range(k)]

items = []
for _ in range(36):                      # valid, small
    s = []
    for _ in range(r.randint(1, 8)):
        s += run(r.randint(1, 120), r.randint(1, 250)) if r.random() < .6 else lit(rbytes(r.randint(0, 40)))
    items.append(("seq", s))
for _ in range(24):                      # run overflow: decoded 1100..4096 built from runs
    items.append(("seq", runs_to(r.randint(1100, 4096))))
for _ in range(6):                       # literal first, then runs past 1024
    items.append(("seq", lit(rbytes(r.randint(1, 30))) + runs_to(r.randint(1100, 3900))))
for _ in range(10):                      # long literal-only streams (decoded 1200..3800): fine
    s = []
    total = r.randint(1200, 3800)
    while total > 0:
        k = min(total, r.randint(100, 255)); s += lit(rbytes(k)); total -= k
    items.append(("seq", s))
for _ in range(15):                      # literal with a short payload
    s = runs_to(r.randint(0, 600)) + [0, r.randint(20, 200)] + rbytes(r.randint(0, 15))
    items.append(("seq", s))
for _ in range(10):                      # run or literal header cut off
    s = runs_to(r.randint(10, 300))
    s += [r.randint(1, 255)] if r.random() < .5 else [0]
    items.append(("seq", s))
for _ in range(16):                      # decoded output over 4096: rejected cleanly
    items.append(("seq", runs_to(r.randint(4097, 9000))))
items.append(("seq", []))
r.shuffle(items)
for tag, s in items:
    emit(s, "in")
PY
