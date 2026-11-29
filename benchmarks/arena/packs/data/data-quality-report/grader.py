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
    report, cols, clean = ref.compute(os.path.join(tmp, "data"))

try:
    got = json.load(open(os.path.join(ws, "out", "quality_report.json"), encoding="utf-8"))
except OSError:
    fail("out/quality_report.json is missing")
except ValueError:
    fail("out/quality_report.json is not valid JSON")
if not isinstance(got, dict):
    fail("quality_report.json must be an object")
for k in ("rows", "clean_rows"):
    if got.get(k) != report[k]:
        fail("%s is %r, want %r" % (k, got.get(k), report[k]))
rules = got.get("rules")
if not isinstance(rules, dict) or set(rules) != set(report["rules"]):
    fail("rules must contain exactly R01..R12")
for k, w in report["rules"].items():
    g = rules[k]
    if not isinstance(g, dict) or g.get("rows") != w["rows"] or g.get("count") != w["count"]:
        gr = g.get("rows") if isinstance(g, dict) else None
        if isinstance(gr, list):
            missing = sorted(set(w["rows"]) - set(gr))[:5]
            extra = sorted(set(gr) - set(w["rows"]))[:5]
            fail("rule %s: wrong rows (missing e.g. %s, unexpected e.g. %s)" % (k, missing, extra))
        fail("rule %s: malformed entry" % k)

try:
    text = open(os.path.join(ws, "out", "clean.csv"), "rb").read().decode("utf-8")
except OSError:
    fail("out/clean.csv is missing")
if "\r" in text:
    fail("clean.csv must use LF line endings")
rows = list(csv.reader(io.StringIO(text)))
if not rows or rows[0] != cols:
    fail("clean.csv header differs from the input header")
want = [[r[c] for c in cols] for r in clean]
if rows[1:] != want:
    fail("clean.csv rows differ (got %d rows, want %d)" % (len(rows) - 1, len(want)))
print("PASS")
