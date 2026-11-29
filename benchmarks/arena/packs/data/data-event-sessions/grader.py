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
                       env=dict(os.environ, HOME=tmp, TZ="UTC", LC_ALL="C"))
    if r.returncode != 0:
        fail("grader could not regenerate pristine input")
    sessions, report = ref.compute(os.path.join(tmp, "events.jsonl"))

try:
    text = open(os.path.join(ws, "out", "sessions.jsonl"), encoding="utf-8").read()
except OSError:
    fail("out/sessions.jsonl is missing")
got = []
for i, line in enumerate(text.split("\n")):
    if not line.strip():
        continue
    try:
        got.append(json.loads(line))
    except ValueError:
        fail("sessions.jsonl line %d is not valid JSON" % (i + 1))
if len(got) != len(sessions):
    fail("expected %d sessions, got %d" % (len(sessions), len(got)))
for i, (g, w) in enumerate(zip(got, sessions)):
    if g != w:
        diff = {k: (g.get(k), w[k]) for k in w if g.get(k) != w[k]}
        fail("session %d (%s) differs on %s (got, want)" % (i + 1, w["session_id"], diff))
try:
    rep = json.load(open(os.path.join(ws, "out", "report.json"), encoding="utf-8"))
except (OSError, ValueError):
    fail("out/report.json is missing or invalid")
if rep != report:
    fail("report.json differs: got %r, want %r" % (rep, report))
print("PASS")
