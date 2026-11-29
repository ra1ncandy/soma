"""python3 driver.py PKGROOT WORKDIR : exercises ingest/ and prints a JSON record of results + open handles."""
import json
import os
import random
import sys

pkgroot, work = sys.argv[1:3]
sys.path.insert(0, pkgroot)
os.environ["INGEST_AUDIT"] = os.path.join(work, "audit.log")

from ingest import pipeline, rsrc  # noqa: E402
from ingest.checksum import file_digest  # noqa: E402
from ingest.manifest import ManifestError, load_manifest  # noqa: E402
from ingest.reports import ReportError, write_report  # noqa: E402
from ingest.spill import spill_all  # noqa: E402

r = random.Random(5)
res = []


def rec(label, fn):
    try:
        res.append([label, "ok", repr(fn()).replace(work, "<W>")])
    except Exception as e:  # noqa: BLE001
        res.append([label, type(e).__name__, str(e).replace(work, "<W>")])


indir = os.path.join(work, "in")
os.makedirs(os.path.join(indir, "data"))
os.makedirs(os.path.join(indir, "manifests"))
names = []
for i in range(30):
    n = "f%02d" % i
    size = 0 if i % 5 == 0 else r.randint(1, 300)
    with open(os.path.join(indir, "data", n), "wb") as f:
        f.write(bytes(r.randrange(256) for _ in range(size)))
    names.append(n)
for i in range(40):
    p = os.path.join(indir, "manifests", "x%03d.json" % i)
    k = i % 5
    if k == 0:
        text = '{"files": ["f01", '
    elif k == 1:
        text = json.dumps({"files": "f01"})
    elif k == 2:
        text = json.dumps([1, 2, 3])
    else:
        text = json.dumps({"files": r.sample(names, r.randint(0, 9))})
    with open(p, "w") as f:
        f.write(text)
out = os.path.join(work, "out")
rec("pipeline", lambda: pipeline.run(indir, out))
for name in sorted(os.listdir(out)):
    if name.endswith((".csv", ".spill")):
        with open(os.path.join(out, name)) as f:
            res.append(["out:" + name, "ok", f.read()])

for i in range(40):
    rec("manifest%d" % i, lambda i=i: load_manifest(os.path.join(indir, "manifests", "x%03d.json" % i)))
rec("manifest-missing", lambda: load_manifest(os.path.join(indir, "manifests", "nope.json")))
for n in names[:12]:
    rec("digest-" + n, lambda n=n: file_digest(os.path.join(indir, "data", n)))
rec("digest-missing", lambda: file_digest(os.path.join(indir, "data", "nope")))

rp = os.path.join(work, "rep.csv")
rec("report-ok", lambda: write_report(rp, [("a", 1), ["b", 2.5], ("c", None)]))
rec("report-empty", lambda: write_report(rp, []))
rec("report-bad-cell", lambda: write_report(rp, [("a", 1), ("b", {"x": 1})]))
res.append(["report-bad-cell-content", "ok", open(rp).read()])
rec("report-bad-row", lambda: write_report(rp, [("a", 1), "oops"]))
rec("report-bad-last", lambda: write_report(rp, [("a", 1)] * 5 + [("z", [1])]))


class Boom:
    def __str__(self):
        raise RuntimeError("boom")


sd = os.path.join(work, "spill")
os.makedirs(sd)
rec("spill-ok", lambda: spill_all({"a": [1, 2], "b": ["x"], "c": []}, sd))
rec("spill-boom", lambda: spill_all({"a": [1], "b": [Boom()]}, sd))
rec("spill-nodir", lambda: spill_all({"a": [1], "b": [2]}, os.path.join(work, "missing-dir")))

print(json.dumps({"results": res, "open": rsrc.open_handles()}))
