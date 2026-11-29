import json
import os
import shutil
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
import gen  # noqa: E402


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


if not os.path.isfile(os.path.join(ws, "etl.py")):
    fail("etl.py is missing")
spec = os.path.join(ws, "SPEC.md")
if not os.path.isfile(spec) or open(spec, "rb").read() != open(os.path.join(here, "files", "SPEC.md"), "rb").read():
    fail("SPEC.md must not be modified")

inputs = [
    ("sample", gen.gen(1, 40, bom=False).encode("utf-8")),
    ("s2", gen.gen(2, 400, bom=True).encode("utf-8")),
    ("s3", gen.gen(3, 600, bom=True).encode("utf-8")),
    ("s4", gen.gen(4, 300, bom=False).encode("utf-8")),
    ("s5", gen.gen(5, 800, bom=False).encode("utf-8")),
]
with tempfile.TemporaryDirectory() as tmp:
    work = os.path.join(tmp, "work")
    shutil.copytree(ws, work, ignore=shutil.ignore_patterns("__pycache__"))
    for name, data in inputs:
        src = os.path.join(tmp, name + ".csv")
        open(src, "wb").write(data)
        outs = {}
        for who, script in (("ref", os.path.join(here, "hidden", "ref_etl.py")), ("got", os.path.join(work, "etl.py"))):
            out = os.path.join(tmp, name + "-" + who)
            r = subprocess.run([sys.executable, script, src, out], cwd=work, capture_output=True, text=True, timeout=60,
                               env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            if r.returncode != 0:
                fail("%s: %s run failed: %s" % (name, who, r.stderr.strip()[-300:]))
            outs[who] = out
        for fn in ("clean.csv", "rejects.csv"):
            try:
                a = open(os.path.join(outs["ref"], fn), "rb").read()
                b = open(os.path.join(outs["got"], fn), "rb").read()
            except OSError:
                fail("%s: %s was not written" % (name, fn))
            if a != b:
                al, bl = a.decode().split("\n"), b.decode(errors="replace").split("\n")
                for i, (x, y) in enumerate(zip(al, bl)):
                    if x != y:
                        fail("%s: %s line %d: got %r, want %r" % (name, fn, i + 1, y, x))
                fail("%s: %s has %d lines, want %d" % (name, fn, len(bl), len(al)))
        try:
            a = json.load(open(os.path.join(outs["ref"], "summary.json")))
            b = json.load(open(os.path.join(outs["got"], "summary.json")))
        except (OSError, ValueError):
            fail("%s: summary.json missing or invalid" % name)
        if a != b:
            fail("%s: summary.json differs: got %r, want %r" % (name, b, a))
print("PASS")
