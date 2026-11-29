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
        fail("grader could not regenerate pristine data: " + r.stderr[-200:])
    expected = ref.compute(os.path.join(tmp, "shop.sqlite"))

path = os.path.join(ws, "out", "top_customers.csv")
try:
    raw = open(path, "rb").read()
except OSError:
    fail("out/top_customers.csv is missing")
if b"\r" in raw:
    fail("file must use LF line endings")
try:
    text = raw.decode("utf-8")
except UnicodeDecodeError:
    fail("file is not UTF-8")
rows = list(csv.reader(io.StringIO(text)))
header = ["country", "rank", "customer_id", "name", "orders", "net_eur_cents"]
if not rows or rows[0] != header:
    fail("header must be exactly %s" % ",".join(header))
body = rows[1:]
want = [[c, str(rk), str(cid), name, str(n), str(eur)] for (c, rk, cid, name, n, eur) in expected]
if len(body) != len(want):
    fail("expected %d data rows, got %d" % (len(want), len(body)))
for i, (got, w) in enumerate(zip(body, want)):
    if got != w:
        fail("row %d differs: got %r, want %r" % (i + 1, got, w))
print("PASS")
