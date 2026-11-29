#!/bin/sh
# Builds inputs/ deterministically (fixed seed) and records trace.log by running the workload.
set -e
export PYTHONDONTWRITEBYTECODE=1
python3 - <<'PY'
import json, os, random
r = random.Random(77)
os.makedirs("inputs/data", exist_ok=True)
os.makedirs("inputs/manifests", exist_ok=True)
names = []
for i in range(48):
    n = "d%02d.bin" % i
    size = 0 if i in (3, 9, 17, 22, 30, 41) else r.randint(20, 400)
    with open("inputs/data/" + n, "wb") as f:
        f.write(bytes(r.randrange(256) for _ in range(size)))
    names.append(n)
for i in range(70):
    p = "inputs/manifests/m%03d.json" % i
    kind = r.random()
    if kind < 0.17:
        text = json.dumps({"files": r.sample(names, 3)})[: r.randint(5, 20)]      # cut off: invalid JSON
    elif kind < 0.24:
        text = json.dumps(r.sample(names, 2))                                      # valid JSON, wrong shape
    else:
        text = json.dumps({"files": r.sample(names, r.randint(1, 14)), "tag": "t%d" % i})
    with open(p, "w") as f:
        f.write(text)
PY
python3 tools/run_workload.py inputs out trace.log > /dev/null
rm -rf out
