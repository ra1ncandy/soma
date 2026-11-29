import csv
import io
import json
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
                       env=dict(os.environ, HOME=tmp, LC_ALL="C"))
    if r.returncode != 0:
        fail("grader could not regenerate pristine input")
    invoices = ref.compute(os.path.join(tmp, "data"))
    summary = ref.by_currency(invoices)

try:
    raw = open(os.path.join(ws, "out", "invoices.json"), encoding="utf-8").read()
    got = json.loads(raw)
except OSError:
    fail("out/invoices.json is missing")
except ValueError:
    fail("out/invoices.json is not valid JSON")
if not isinstance(got, list) or len(got) != len(invoices):
    fail("invoices.json must be an array of %d invoices" % len(invoices))
for g, w in zip(got, invoices):
    if g != w:
        if not isinstance(g, dict):
            fail("invoice entries must be objects")
        for k in w:
            if g.get(k) != w[k]:
                fail("invoice %s: key %s is %r, want %r" % (w["invoice_id"], k, g.get(k), w[k]))
        fail("invoice %s has unexpected extra keys %s" % (w["invoice_id"], sorted(set(g) - set(w))))
    for key in ("subtotal_minor", "discount_minor", "tax_minor", "total_minor"):
        if type(g[key]) is not int:
            fail("invoice %s: %s must be a JSON integer" % (w["invoice_id"], key))

try:
    raw = open(os.path.join(ws, "out", "by_currency.csv"), "rb").read().decode("utf-8")
except OSError:
    fail("out/by_currency.csv is missing")
rows = list(csv.reader(io.StringIO(raw)))
header = ["currency", "invoices", "subtotal_minor", "discount_minor", "tax_minor", "total_minor"]
if not rows or rows[0] != header:
    fail("by_currency.csv header must be %s" % ",".join(header))
want = [[str(x) for x in r] for r in summary]
if rows[1:] != want:
    fail("by_currency.csv rows differ: got %r, want %r" % (rows[1:], want))
print("PASS")
