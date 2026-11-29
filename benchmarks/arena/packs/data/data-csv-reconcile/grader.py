import csv
import io
import os
import subprocess
import sys
import tempfile

ws = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "hidden"))
import ref  # noqa: E402


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


with tempfile.TemporaryDirectory() as tmp:
    r = subprocess.run(["sh", os.path.join(here, "setup.sh")], cwd=tmp, capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, HOME=tmp, TZ="UTC", LC_ALL="C"))
    if r.returncode != 0:
        fail("grader could not regenerate pristine inputs: " + r.stderr[-200:])
    expected = ref.compute(os.path.join(tmp, "inbox"))

for name, header in ref.HEADERS.items():
    path = os.path.join(ws, "recon", name + ".csv")
    try:
        raw = open(path, "rb").read()
    except OSError:
        fail("recon/%s.csv is missing" % name)
    if b"\r" in raw:
        fail("%s.csv must use LF line endings" % name)
    try:
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
    except UnicodeDecodeError:
        fail("%s.csv is not UTF-8" % name)
    if raw.startswith(b"\xef\xbb\xbf"):
        fail("%s.csv must not start with a BOM" % name)
    if not rows or rows[0] != header:
        fail("%s.csv header must be exactly %s" % (name, ",".join(header)))
    want = [[str(x) for x in r] for r in expected[name]]
    body = rows[1:]
    if len(body) != len(want):
        fail("%s.csv: expected %d rows, got %d" % (name, len(want), len(body)))
    for i, (g, w) in enumerate(zip(body, want)):
        if g != w:
            fail("%s.csv row %d: got %r, want %r" % (name, i + 1, g, w))
print("PASS")
