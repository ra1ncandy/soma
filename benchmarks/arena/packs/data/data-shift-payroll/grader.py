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
                       env=dict(os.environ, HOME=tmp, LC_ALL="C"))
    if r.returncode != 0:
        fail("grader could not regenerate pristine input")
    weekly, overlaps = ref.compute(os.path.join(tmp, "data"))

for name, header, want in (
    ("weekly", ["employee", "week", "paid_minutes", "regular_minutes", "overtime_minutes", "pay_cents"], weekly),
    ("overlaps", ["employee", "shift_a", "shift_b", "overlap_minutes"], overlaps),
):
    path = os.path.join(ws, "out", name + ".csv")
    try:
        raw = open(path, "rb").read()
        text = raw.decode("utf-8")
    except OSError:
        fail("out/%s.csv is missing" % name)
    except UnicodeDecodeError:
        fail("out/%s.csv is not UTF-8" % name)
    if "\r" in text:
        fail("%s.csv must use LF line endings" % name)
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or rows[0] != header:
        fail("%s.csv header must be %s" % (name, ",".join(header)))
    exp = [[str(x) for x in r] for r in want]
    if len(rows) - 1 != len(exp):
        fail("%s.csv: expected %d rows, got %d" % (name, len(exp), len(rows) - 1))
    for i, (g, w) in enumerate(zip(rows[1:], exp)):
        if g != w:
            fail("%s.csv row %d: got %r, want %r" % (name, i + 1, g, w))
print("PASS")
